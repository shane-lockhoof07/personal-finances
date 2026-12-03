"""Model providers: one structured-output call, synchronously.

- Anthropic, through the official SDK, with a tool the model fills in.
- Anything speaking the OpenAI chat-completions dialect (Ollama, vLLM,
  llama.cpp, LM Studio), with `response_format: json_schema`.

Errors are mapped to short, log-safe categories; provider messages are not
passed through, since they can echo request details.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import httpx

ANTHROPIC_TIMEOUT = 90.0
# Thinking is on by default on current models and counts against max_tokens,
# so this leaves real room; only tokens actually generated are billed.
ANTHROPIC_MAX_TOKENS = 16000
# Models that reject `output_config.effort`.
NO_EFFORT = {"claude-haiku-4-5"}
# Local models on consumer GPUs are slow; a cold load alone can take a minute.
LOCAL_TIMEOUT = httpx.Timeout(300.0, connect=10.0)


@dataclass
class Request:
    system: str
    prompt: str
    tool_name: str
    tool_description: str
    schema: dict[str, Any]
    effort: str | None = None
    max_tokens: int = 4096


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Result:
    data: dict[str, Any] | None
    usage: Usage = field(default_factory=Usage)
    model: str = ""


class ProviderError(RuntimeError):
    def __init__(self, error_class: str, message: str = ""):
        super().__init__(message or error_class)
        self.error_class = error_class


class AnthropicProvider:
    kind = "anthropic"

    def __init__(self, api_key: str, base_url: str | None = None, *, http_client=None):
        import anthropic

        self._anthropic = anthropic
        self._client = anthropic.Anthropic(
            api_key=api_key,
            base_url=base_url or None,
            timeout=ANTHROPIC_TIMEOUT,
            max_retries=2,
            **({"http_client": http_client} if http_client is not None else {}),
        )

    def _error(self, exc: Exception) -> ProviderError:
        a = self._anthropic
        for cls, name in [
            (a.AuthenticationError, "auth"),
            (a.PermissionDeniedError, "permission"),
            (a.NotFoundError, "model_not_found"),
            (a.RateLimitError, "rate_limited"),
            (a.BadRequestError, "bad_request"),
            (a.APITimeoutError, "timeout"),
            (a.APIConnectionError, "network"),
        ]:
            if isinstance(exc, cls):
                return ProviderError(name)
        if isinstance(exc, a.APIStatusError):
            return ProviderError("server_error" if exc.status_code >= 500 else f"http_{exc.status_code}")
        return ProviderError("unexpected")

    def call(self, model: str, request: Request) -> Result:
        params: dict[str, Any] = dict(
            model=model,
            max_tokens=max(request.max_tokens, ANTHROPIC_MAX_TOKENS),
            system=request.system,
            tools=[{"name": request.tool_name, "description": request.tool_description, "input_schema": request.schema}],
            # `auto`, not a forced tool: forced tool_choice is rejected on
            # current models. The prompt says to call the tool.
            tool_choice={"type": "auto"},
            messages=[{"role": "user", "content": request.prompt}],
        )
        if request.effort and model not in NO_EFFORT:
            params["output_config"] = {"effort": request.effort}
        try:
            response = self._client.messages.create(**params)
        except self._anthropic.APIError as exc:
            raise self._error(exc) from exc
        if response.stop_reason == "refusal":
            raise ProviderError("refused")
        if response.stop_reason == "max_tokens":
            raise ProviderError("truncated")
        usage = Usage(
            input_tokens=(response.usage.input_tokens or 0)
            + (getattr(response.usage, "cache_read_input_tokens", 0) or 0)
            + (getattr(response.usage, "cache_creation_input_tokens", 0) or 0),
            output_tokens=response.usage.output_tokens or 0,
        )
        for block in response.content:
            if block.type == "tool_use" and block.name == request.tool_name:
                return Result(data=dict(block.input), usage=usage, model=response.model)
        return Result(data=None, usage=usage, model=response.model)

    def test(self, model: str) -> None:
        """Checks the key and that the model exists, without spending tokens."""
        try:
            self._client.models.retrieve(model)
        except self._anthropic.APIError as exc:
            raise self._error(exc) from exc


class OpenAICompatibleProvider:
    kind = "openai_compatible"

    def __init__(self, base_url: str, api_key: str | None = None, *, http_client: httpx.Client | None = None):
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._http = http_client

    def _post(self, path: str, body: dict) -> dict:
        client = self._http or httpx.Client(timeout=LOCAL_TIMEOUT, follow_redirects=False)
        try:
            response = client.post(f"{self._base}{path}", json=body, headers=self._headers)
        except httpx.TimeoutException as exc:
            raise ProviderError("timeout") from exc
        except httpx.HTTPError as exc:
            raise ProviderError("network") from exc
        finally:
            if self._http is None:
                client.close()
        if response.status_code in (401, 403):
            raise ProviderError("auth")
        if response.status_code == 404:
            raise ProviderError("model_not_found")
        if response.status_code >= 400:
            raise ProviderError("server_error" if response.status_code >= 500 else f"http_{response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            raise ProviderError("malformed_response") from exc

    def call(self, model: str, request: Request) -> Result:
        body = {
            "model": model,
            "max_tokens": request.max_tokens,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.prompt},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": request.tool_name, "schema": request.schema},
            },
        }
        payload = self._post("/chat/completions", body)
        try:
            choice = payload["choices"][0]
            content = choice["message"]["content"]
            data = json.loads(content) if isinstance(content, str) else content
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ProviderError("malformed_response") from exc
        if choice.get("finish_reason") == "length":
            raise ProviderError("truncated")
        usage = payload.get("usage") or {}
        return Result(
            data=data if isinstance(data, dict) else None,
            usage=Usage(
                input_tokens=int(usage.get("prompt_tokens") or 0),
                output_tokens=int(usage.get("completion_tokens") or 0),
            ),
            model=payload.get("model") or model,
        )

    def test(self, model: str) -> None:
        self._post("/chat/completions", {"model": model, "max_tokens": 1, "messages": [{"role": "user", "content": "ping"}]})

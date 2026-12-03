"""Which model runs a task, whether it may spend, and the record of each call.

Configuration lives in the database, set under Admin > AI: providers (keys
encrypted, see security/crypto.py) and one row per task in `ai_routes`.
Nothing runs until an admin has added a provider and enabled the task.

Every call is recorded in `ai_calls` with its estimated cost, whether it
worked or not; spend limits are checked against that table before a call.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from psycopg2.extras import RealDictCursor

from ai import pricing
from ai.providers import AnthropicProvider, OpenAICompatibleProvider, ProviderError, Request, Result
from security import crypto, netguard

ROUTES = {
    "categorize": {
        "description": "Suggest a category for each new uncategorized transaction.",
        "fast_model": "claude-haiku-5-5",
        "fast_effort": "low",
        "strong_model": "claude-sonnet-5-5",
        "strong_effort": "medium",
    }
}
POLICIES = ("fast_then_refine", "fast_only", "strong_only")
EFFORTS = ("low", "medium", "high")
KINDS = ("anthropic", "openai_compatible")


class OverLimit(RuntimeError):
    pass


class NotConfigured(RuntimeError):
    pass


@dataclass
class Tier:
    tier: str  # "fast" | "strong"
    provider_id: int
    provider_kind: str
    base_url: str | None
    api_key: str | None
    model: str
    effort: str | None

    def __repr__(self) -> str:  # never print the key
        return f"Tier({self.tier}, {self.provider_kind}, {self.model})"


def key_context(provider_id: int) -> str:
    return f"ai_provider:{provider_id}:api_key"


def route_row(cur, route: str) -> dict:
    cur.execute("SELECT * FROM ai_routes WHERE route = %s", (route,))
    row = cur.fetchone()
    if row is None:
        d = ROUTES[route]
        row = {
            "route": route, "enabled": False, "policy": "fast_then_refine",
            "fast_provider_id": None, "fast_model": d["fast_model"], "fast_effort": d["fast_effort"],
            "strong_provider_id": None, "strong_model": d["strong_model"], "strong_effort": d["strong_effort"],
            "refine_window": "01:00-05:00", "default_user_monthly_usd": Decimal("5"),
            "overnight_monthly_usd": Decimal("5"),
        }
    return dict(row)


def resolve(cur, route: str, tier: str) -> Tier | None:
    """The provider and model for one tier, or None if it is not set up."""
    row = route_row(cur, route)
    provider_id = row[f"{tier}_provider_id"]
    if not row["enabled"] or provider_id is None:
        return None
    cur.execute("SELECT id, kind, base_url, api_key_ciphertext FROM ai_providers WHERE id = %s", (provider_id,))
    p = cur.fetchone()
    if p is None:
        return None
    api_key = None
    if p["api_key_ciphertext"]:
        try:
            api_key = crypto.decrypt(p["api_key_ciphertext"], context=key_context(p["id"]))
        except (crypto.DecryptionFailed, crypto.CryptoUnavailable):
            return None
    return Tier(
        tier=tier,
        provider_id=p["id"],
        provider_kind=p["kind"],
        base_url=p["base_url"],
        api_key=api_key,
        model=row[f"{tier}_model"] or ROUTES[route][f"{tier}_model"],
        effort=row[f"{tier}_effort"],
    )


def provider_for(kind: str, base_url: str | None, api_key: str | None):
    if base_url:
        netguard.check(base_url)  # again at use time: DNS may have changed
    if kind == "anthropic":
        if not api_key:
            raise ProviderError("auth")
        return AnthropicProvider(api_key, base_url)
    if not base_url:
        raise ProviderError("bad_request", "an OpenAI-compatible provider needs a base URL")
    return OpenAICompatibleProvider(base_url, api_key)


def month_start() -> datetime:
    now = datetime.now(timezone.utc)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def spent_usd(cur, user_id: int | None) -> float:
    if user_id is None:
        cur.execute("SELECT coalesce(sum(est_cost_usd), 0) AS s FROM ai_calls WHERE user_id IS NULL AND at >= %s",
                    (month_start(),))
    else:
        cur.execute("SELECT coalesce(sum(est_cost_usd), 0) AS s FROM ai_calls WHERE user_id = %s AND at >= %s",
                    (user_id, month_start()))
    row = cur.fetchone()
    return float(row["s"] if isinstance(row, dict) else row[0])


def limit_usd(cur, route: str, user_id: int | None) -> float:
    row = route_row(cur, route)
    if user_id is None:
        return float(row["overnight_monthly_usd"])
    cur.execute("SELECT monthly_usd FROM user_ai_limits WHERE user_id = %s", (user_id,))
    own = cur.fetchone()
    return float(own["monthly_usd"] if own else row["default_user_monthly_usd"])


def call(conn, route: str, tier: Tier, request: Request, *, user_id: int | None) -> Result:
    """Check the limit, call the model, record the call. No transaction is
    held open across the model call."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        if spent_usd(cur, user_id) >= limit_usd(cur, route, user_id):
            conn.rollback()
            raise OverLimit("monthly AI spend limit reached")
    conn.rollback()
    started = time.monotonic()
    result: Result | None = None
    error: ProviderError | None = None
    try:
        provider = provider_for(tier.provider_kind, tier.base_url, tier.api_key)
        result = provider.call(tier.model, request)
    except netguard.BlockedURL:
        error = ProviderError("blocked_url")
    except ProviderError as exc:
        error = exc
    latency = int((time.monotonic() - started) * 1000)
    usage = result.usage if result else None
    cost = pricing.estimate(tier.provider_kind, tier.model, usage.input_tokens, usage.output_tokens) if usage else 0.0
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ai_calls (user_id, route, tier, provider_kind, model, ok, error_class,
                                  input_tokens, output_tokens, est_cost_usd, latency_ms)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (user_id, route, tier.tier, tier.provider_kind, tier.model, error is None,
             error.error_class if error else None, usage.input_tokens if usage else 0,
             usage.output_tokens if usage else 0, cost, latency),
        )
    conn.commit()
    if error:
        raise error
    return result

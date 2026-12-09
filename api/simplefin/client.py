"""A small client for the SimpleFIN protocol, version 2
(https://www.simplefin.org/protocol.html).

Linking:
- The person creates a *setup token* on the SimpleFIN Bridge: base64 of a
  one-time claim URL.
- POSTing to the claim URL returns the *Access URL* as plain text:
  https://user:password@host/path. It is the only credential, so it is
  stored encrypted and never logged or sent to the browser.

Reading: GET <access url>/accounts?version=2 with the URL's credentials as
HTTP Basic auth, optionally start-date/end-date (Unix seconds, end
exclusive), account=<id> (repeatable) and balances-only=1. One request
returns every account; the server's warnings and per-bank-login problems
come back in `errlist`.

Both URLs come from outside (the token is pasted in), so both go through
netguard: https to public addresses only, checked before every request.
"""

from __future__ import annotations

import base64
import binascii
from datetime import date, datetime, time
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo

import httpx

import config
from security import netguard

TIMEOUT = httpx.Timeout(60.0, connect=10.0)
USER_AGENT = "finances-app/2 (self-hosted)"
# SimpleFIN Bridge warns past 45 days per request and may cap it later.
MAX_RANGE_DAYS = 45


class SimpleFinError(RuntimeError):
    def __init__(self, status: int, code: str, message: str = ""):
        self.status = status
        self.code = code
        super().__init__(f"SimpleFIN {status} {code}: {message}".strip())

    @property
    def revoked(self) -> bool:
        return self.status == 403

    @property
    def payment_required(self) -> bool:
        return self.status == 402


class InvalidToken(ValueError):
    pass


def check_url(url: str) -> str:
    """netguard.check; a module attribute so tests can stub out DNS."""
    return netguard.check(url)


def _local_midnight_epoch(d: date) -> int:
    tz = ZoneInfo(config.settings.timezone)
    return int(datetime.combine(d, time.min, tzinfo=tz).timestamp())


def decode_setup_token(token: str) -> str:
    """The claim URL inside a setup token, or InvalidToken."""
    raw = "".join(token.split())
    try:
        url = base64.b64decode(raw + "=" * (-len(raw) % 4), validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        raise InvalidToken("not a SimpleFIN setup token (expected base64)") from None
    if not url.startswith("https://"):
        raise InvalidToken("a SimpleFIN setup token holds an https URL")
    try:
        return check_url(url)
    except netguard.BlockedURL as exc:
        raise InvalidToken(f"the token's URL is not allowed: {exc}") from None


def split_access_url(access_url: str) -> tuple[str, str, str]:
    """(base URL without credentials, username, password)."""
    parts = urlsplit(access_url.strip())
    if parts.scheme != "https" or not parts.hostname or parts.username is None or parts.password is None:
        raise InvalidToken("the server did not return an https Access URL with credentials")
    if parts.query or parts.fragment:
        raise InvalidToken("unexpected Access URL")
    host = parts.hostname + (f":{parts.port}" if parts.port else "")
    base = f"https://{host}{parts.path}".rstrip("/")
    return base, unquote(parts.username), unquote(parts.password)


def claim(setup_token: str, *, transport: httpx.BaseTransport | None = None) -> str:
    """Exchange a setup token for an Access URL. A token works once."""
    claim_url = decode_setup_token(setup_token)
    kwargs = {"transport": transport} if transport else {}
    try:
        with httpx.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT}, **kwargs) as http:
            resp = http.post(claim_url, content=b"")
    except httpx.HTTPError as exc:
        raise SimpleFinError(0, "network", type(exc).__name__) from None
    if resp.status_code == 403:
        raise SimpleFinError(403, "claim_refused", "the setup token was already used or does not exist")
    if resp.status_code >= 400:
        raise SimpleFinError(resp.status_code, f"http_{resp.status_code}")
    access_url = resp.text.strip()
    base, _, _ = split_access_url(access_url)
    try:
        check_url(base)
    except netguard.BlockedURL as exc:
        raise InvalidToken(f"the Access URL is not allowed: {exc}") from None
    return access_url


class SimpleFinClient:
    def __init__(self, access_url: str, *, transport: httpx.BaseTransport | None = None):
        base, user, password = split_access_url(access_url)
        self.base = base
        kwargs = {"transport": transport} if transport else {}
        self._http = httpx.Client(
            auth=(user, password),
            timeout=TIMEOUT,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            **kwargs,
        )

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        self._http.close()

    def accounts(
        self,
        *,
        start: date | None = None,
        end: date | None = None,
        account_ids: list[str] | None = None,
        balances_only: bool = False,
    ) -> dict:
        """GET /accounts. `end` is exclusive, like the protocol's end-date.
        Pending transactions are not requested: they are never imported."""
        try:
            check_url(self.base)
        except netguard.BlockedURL as exc:
            raise SimpleFinError(0, "blocked_url", str(exc)) from None
        params: list[tuple[str, str]] = [("version", "2")]
        if start:
            params.append(("start-date", str(_local_midnight_epoch(start))))
        if end:
            params.append(("end-date", str(_local_midnight_epoch(end))))
        for aid in account_ids or []:
            params.append(("account", aid))
        if balances_only:
            params.append(("balances-only", "1"))
        try:
            resp = self._http.get(f"{self.base}/accounts", params=params)
        except httpx.HTTPError as exc:
            # The exception text can include the URL but never the credentials.
            raise SimpleFinError(0, "network", type(exc).__name__) from None
        if resp.status_code == 403:
            raise SimpleFinError(403, "auth_failed", "access was revoked or the credentials are wrong")
        if resp.status_code == 402:
            raise SimpleFinError(402, "payment_required", "the SimpleFIN subscription needs renewing")
        if resp.status_code >= 400:
            raise SimpleFinError(resp.status_code, f"http_{resp.status_code}")
        try:
            body = resp.json()
        except ValueError:
            raise SimpleFinError(resp.status_code, "bad_response", "not JSON") from None
        if not isinstance(body, dict) or not isinstance(body.get("accounts"), list):
            raise SimpleFinError(resp.status_code, "bad_response", "no accounts list")
        return body

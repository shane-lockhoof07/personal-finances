"""Server-side sessions behind an opaque cookie.

The cookie holds a random token; the database holds only its SHA-256. A copy
of the database therefore cannot be replayed as a session, and signing out (or
an admin disabling a user) takes effect on the next request.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Request, Response

import config

COOKIE_NAME = "fin_session"
# last_seen_at is refreshed at most this often, so reads stay reads.
TOUCH_INTERVAL = timedelta(hours=1)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def client_ip(request: Request | None) -> str | None:
    """The client address, trusting exactly FORWARDED_HOPS proxies."""
    if request is None:
        return None
    hops = config.settings.forwarded_hops
    if hops > 0:
        chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if len(chain) >= hops:
            return chain[-hops][:64]
    return request.client.host if request.client else None


def create(cur, user_id: int, request: Request) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    cur.execute(
        """
        INSERT INTO sessions (token_hash, user_id, created_at, last_seen_at, expires_at, user_agent, ip)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """,
        (
            hash_token(token),
            user_id,
            now,
            now,
            now + timedelta(days=config.settings.session_ttl_days),
            (request.headers.get("user-agent") or "")[:256] or None,
            client_ip(request),
        ),
    )
    return token


def is_live(expires_at: datetime, last_seen_at: datetime, now: datetime) -> bool:
    return expires_at > now and now - last_seen_at < timedelta(days=config.settings.session_idle_days)


def revoke(cur, token_hash: str) -> None:
    cur.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash,))


def revoke_all(cur, user_id: int, *, keep: str | None = None) -> None:
    if keep:
        cur.execute("DELETE FROM sessions WHERE user_id = %s AND token_hash <> %s", (user_id, keep))
    else:
        cur.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,))


def prune(cur) -> None:
    cur.execute(
        "DELETE FROM sessions WHERE expires_at < now() OR last_seen_at < now() - make_interval(days => %s)",
        (config.settings.session_idle_days,),
    )


def set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=config.settings.session_ttl_days * 86400,
        httponly=True,
        secure=config.settings.cookie_secure,
        samesite="lax",
        path=config.settings.cookie_path,
    )


def clear_cookie(response: Response) -> None:
    response.delete_cookie(
        COOKIE_NAME, path=config.settings.cookie_path, httponly=True, secure=config.settings.cookie_secure, samesite="lax"
    )

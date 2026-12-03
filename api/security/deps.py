"""Who is calling, and what their role lets them do.

The ledger is one household's: everyone signed in sees the same data. Roles
decide what they may change:

- viewer: read everything
- member: also record and edit (categorize, budget, schedule, net worth, uploads)
- admin:  also users, AI settings, backups and restore, email reports

Every route declares exactly one policy in its decorator, e.g.
`@router.get("/budget", dependencies=[VIEWER])`. A route without one fails
the access-matrix test (tests/test_access_matrix.py), which is generated from
the route table, so a new route cannot ship unguarded by accident.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request, status
from psycopg2.extras import RealDictCursor

from scripts.db import get_db_connection
from security import sessions

ROLES = ("viewer", "member", "admin")
RANK = {role: i for i, role in enumerate(ROLES)}


def _unauthenticated() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Not signed in")


def current_user(request: Request, conn=Depends(get_db_connection)) -> dict:
    cached = getattr(request.state, "user", None)
    if cached is not None:
        return cached
    token = request.cookies.get(sessions.COOKIE_NAME)
    if not token:
        raise _unauthenticated()
    token_hash = sessions.hash_token(token)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT s.expires_at, s.last_seen_at, u.id, u.username, u.display_name, u.role, u.is_active
            FROM sessions s JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = %s
            """,
            (token_hash,),
        )
        row = cur.fetchone()
        now = datetime.now(timezone.utc)
        # Checked on every request, so disabling a user takes effect at once.
        if row is None or not row["is_active"] or not sessions.is_live(row["expires_at"], row["last_seen_at"], now):
            raise _unauthenticated()
        if now - row["last_seen_at"] > sessions.TOUCH_INTERVAL:
            cur.execute("UPDATE sessions SET last_seen_at = %s WHERE token_hash = %s", (now, token_hash))
            conn.commit()
    user = {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "role": row["role"],
    }
    request.state.user = user
    request.state.session_hash = token_hash
    return user


def _policy(minimum: str):
    def dependency(user: dict = Depends(current_user)) -> dict:
        if RANK.get(user["role"], -1) < RANK[minimum]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Your role cannot do this")
        return user

    dependency.policy = minimum
    dependency.__name__ = f"require_{minimum}"
    return dependency


def public() -> None:
    """Reachable without signing in (health, sign-in itself)."""


public.policy = "public"

require_viewer = _policy("viewer")
require_member = _policy("member")
require_admin = _policy("admin")

PUBLIC = Depends(public)
VIEWER = Depends(require_viewer)
MEMBER = Depends(require_member)
ADMIN = Depends(require_admin)


def has_role(user: dict, minimum: str) -> bool:
    return RANK.get(user.get("role"), -1) >= RANK[minimum]

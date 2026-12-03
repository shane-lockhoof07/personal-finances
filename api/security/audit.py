"""Append-only audit log, written in the caller's transaction.

An event commits with the change it describes, or not at all. The table has
no update or delete path in the app.
"""

from __future__ import annotations

from fastapi import Request
from psycopg2.extras import Json

from security.sessions import client_ip


def record(
    cur,
    action: str,
    *,
    request: Request | None = None,
    actor_id: int | None = None,
    target_type: str | None = None,
    target_id: object | None = None,
    detail: dict | None = None,
    success: bool = True,
) -> None:
    cur.execute(
        """
        INSERT INTO audit_events (action, actor_id, target_type, target_id, ip, detail, success)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """,
        (
            action,
            actor_id,
            target_type,
            str(target_id) if target_id is not None else None,
            client_ip(request),
            Json(detail) if detail is not None else None,
            success,
        ),
    )

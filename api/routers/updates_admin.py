"""The running version, and updating to a newer one (admin)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import config
from scripts.db import get_db_connection
from security import audit
from security.deps import ADMIN, current_user
from updates import UpdateError, Updates

router = APIRouter()


class UpdateTo(BaseModel):
    to: str = Field(max_length=32)  # the version the person saw


def updates() -> Updates:
    s = config.settings
    # The demo never talks to an updater.
    url, token = ("", "") if s.demo else (s.updater_url, s.updater_token)
    return Updates(s.version, "shane-lockhoof07/personal-finances", url, token, s.update_command)


@router.get("/admin/update", dependencies=[ADMIN])
def update_status():
    """This version, the newest one, and how an update is going."""
    return updates().view()


@router.post("/admin/update", dependencies=[ADMIN], status_code=202)
def start_update(
    body: UpdateTo, request: Request, user: dict = Depends(current_user), conn=Depends(get_db_connection)
):
    try:
        updates().start(body.to)
    except UpdateError as exc:
        raise HTTPException(exc.status, detail=exc.message) from exc
    with conn.cursor() as cur:
        audit.record(
            cur, "app.update_started", request=request, actor_id=user["id"],
            target_type="version", target_id=body.to,
        )
    conn.commit()
    return {"to": body.to}

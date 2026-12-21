"""Your own phone notifications (ntfy), as Settings > Account drives them.

Members and admins only: viewers can't categorize, so there is nothing to
tell them. Each person has their own topic; see notify.py.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field

import config
import notify
from scripts.db import get_db_connection
from security import audit, crypto
from security.deps import MEMBER, current_user

router = APIRouter()


class SubscribeIn(BaseModel):
    hour: int = Field(default=notify.DEFAULT_HOUR, ge=0, le=23)


class HourIn(BaseModel):
    hour: int = Field(ge=0, le=23)


def _no_demo() -> None:
    if config.settings.demo:
        raise HTTPException(403, detail="Notifications are disabled in the demo")


def _state(sub: dict | None) -> dict:
    return {
        "enabled": sub is not None,
        "hour": sub["hour"] if sub else notify.DEFAULT_HOUR,
        "last_sent_at": sub["last_sent_at"].isoformat() if sub and sub["last_sent_at"] else None,
        "server": notify.server(),
        "timezone": config.settings.timezone,
        "available": crypto.available() and not config.settings.demo,
    }


@router.get("/notifications", dependencies=[MEMBER])
def get_notifications(user: dict = Depends(current_user), conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        return _state(notify.subscription(cur, user["id"]))


@router.post("/notifications/ntfy", dependencies=[MEMBER])
def turn_on(data: SubscribeIn, request: Request, user: dict = Depends(current_user),
            conn=Depends(get_db_connection)):
    """A new private topic, returned this once. Replaces any earlier one."""
    _no_demo()
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        try:
            topic = notify.subscribe(cur, user["id"], data.hour)
        except crypto.CryptoUnavailable:
            raise HTTPException(409, detail="FIN_MASTER_KEYS is not set, so a topic can't be stored")
        audit.record(cur, "notifications.topic_created", request=request, actor_id=user["id"],
                     detail={"hour": data.hour})
        conn.commit()
        return {**_state(notify.subscription(cur, user["id"])), "topic": topic}


@router.patch("/notifications", dependencies=[MEMBER])
def set_hour(data: HourIn, user: dict = Depends(current_user), conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("UPDATE notification_subscriptions SET hour = %s WHERE user_id = %s", (data.hour, user["id"]))
        if cur.rowcount == 0:
            raise HTTPException(409, detail="Notifications are off")
        conn.commit()
        return _state(notify.subscription(cur, user["id"]))


@router.delete("/notifications", dependencies=[MEMBER])
def turn_off(request: Request, user: dict = Depends(current_user), conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        if notify.unsubscribe(cur, user["id"]):
            audit.record(cur, "notifications.off", request=request, actor_id=user["id"])
        conn.commit()
        return _state(None)


@router.post("/notifications/test", dependencies=[MEMBER])
def test(user: dict = Depends(current_user), conn=Depends(get_db_connection)):
    _no_demo()
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        sub = notify.subscription(cur, user["id"])
        if sub is None:
            raise HTTPException(409, detail="Notifications are off")
        try:
            notify.send_test(cur, sub)
        except notify.NotifyError as exc:
            raise HTTPException(502, detail=str(exc))
        except (crypto.CryptoUnavailable, crypto.DecryptionFailed):
            raise HTTPException(409, detail="The topic can't be read with the current master keys: make a new one")
    return {"ok": True}

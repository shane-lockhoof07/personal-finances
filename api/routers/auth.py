"""Sign-in, the caller's own account, and user administration."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field

import config
from scripts.db import get_db_connection
from security import audit, passwords, ratelimit, sessions
from security.deps import ADMIN, PUBLIC, RANK, ROLES, VIEWER, current_user

router = APIRouter()

USERNAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")


class LoginRequest(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=passwords.MAX_LENGTH + 1)


class AccountUpdate(BaseModel):
    current_password: str = Field(max_length=passwords.MAX_LENGTH + 1)
    display_name: str | None = Field(default=None, max_length=80)
    new_password: str | None = Field(default=None, max_length=passwords.MAX_LENGTH + 1)


class NewUser(BaseModel):
    username: str = Field(max_length=64)
    display_name: str | None = Field(default=None, max_length=80)
    role: str = "viewer"
    password: str = Field(max_length=passwords.MAX_LENGTH + 1)


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=80)
    role: str | None = None
    is_active: bool | None = None


class PasswordReset(BaseModel):
    password: str = Field(max_length=passwords.MAX_LENGTH + 1)


def _me(user: dict) -> dict:
    return {
        "id": user["id"],
        "username": user["username"],
        "display_name": user.get("display_name") or user["username"],
        "role": user["role"],
    }


# --- Sign-in -----------------------------------------------------------------


@router.get("/auth/status", dependencies=[PUBLIC])
def auth_status():
    """What the sign-in page needs to know before anyone signs in."""
    body = {"demo": config.settings.demo}
    if config.settings.demo:
        from demo import DEMO_ACCOUNTS

        body["demo_accounts"] = [
            {"username": u, "role": r, "password": config.settings.demo_password} for u, _, r in DEMO_ACCOUNTS
        ]
    return body


@router.post("/auth/login", dependencies=[PUBLIC])
def login(data: LoginRequest, request: Request, response: Response, conn=Depends(get_db_connection)):
    username = data.username.strip().lower()
    ip = sessions.client_ip(request) or "unknown"
    wait = max(ratelimit.attempts_by_ip.retry_after(ip), ratelimit.failed_by_username.retry_after(username))
    if wait:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many attempts. Try again later.",
            headers={"Retry-After": str(wait)},
        )
    ratelimit.attempts_by_ip.hit(ip)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT id, username, display_name, role, password_hash, is_active FROM users WHERE lower(username) = %s",
            (username,),
        )
        user = cur.fetchone()
        # Verified even for unknown users, so timing does not reveal who exists.
        ok = passwords.verify_password(user["password_hash"] if user else None, data.password)
        if not ok or not user["is_active"]:
            ratelimit.failed_by_username.hit(username)
            audit.record(cur, "auth.login_failed", request=request, detail={"username": username[:64]}, success=False)
            conn.commit()
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Wrong username or password")

        ratelimit.failed_by_username.reset(username)
        if passwords.needs_rehash(user["password_hash"]):
            cur.execute("UPDATE users SET password_hash = %s WHERE id = %s", (passwords.hash_password(data.password), user["id"]))
        token = sessions.create(cur, user["id"], request)
        cur.execute("UPDATE users SET last_login_at = now() WHERE id = %s", (user["id"],))
        sessions.prune(cur)
        audit.record(cur, "auth.login", request=request, actor_id=user["id"])
        conn.commit()
    sessions.set_cookie(response, token)
    return _me(user)


@router.post("/auth/logout", dependencies=[VIEWER])
def logout(request: Request, response: Response, conn=Depends(get_db_connection)):
    with conn.cursor() as cur:
        sessions.revoke(cur, request.state.session_hash)
        audit.record(cur, "auth.logout", request=request, actor_id=request.state.user["id"])
        conn.commit()
    sessions.clear_cookie(response)
    return {"ok": True}


@router.get("/auth/me", dependencies=[VIEWER])
def me(user: dict = Depends(current_user)):
    return _me(user)


@router.patch("/auth/account", dependencies=[VIEWER])
def update_account(
    data: AccountUpdate, request: Request, user: dict = Depends(current_user), conn=Depends(get_db_connection)
):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT password_hash FROM users WHERE id = %s", (user["id"],))
        row = cur.fetchone()
        if not passwords.verify_password(row["password_hash"] if row else None, data.current_password):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
        if config.settings.demo and data.new_password:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Passwords cannot be changed in the demo")
        if data.display_name is not None and data.display_name.strip():
            cur.execute("UPDATE users SET display_name = %s WHERE id = %s", (data.display_name.strip(), user["id"]))
        if data.new_password:
            try:
                new_hash = passwords.hash_password(data.new_password)
            except passwords.WeakPassword as exc:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc))
            cur.execute(
                "UPDATE users SET password_hash = %s, password_changed_at = now() WHERE id = %s",
                (new_hash, user["id"]),
            )
            # Every other session of this account ends; this one stays.
            sessions.revoke_all(cur, user["id"], keep=request.state.session_hash)
            audit.record(cur, "auth.password_changed", request=request, actor_id=user["id"])
        conn.commit()
        cur.execute("SELECT id, username, display_name, role FROM users WHERE id = %s", (user["id"],))
        return _me(cur.fetchone())


# --- User administration -----------------------------------------------------------


def _admins(cur) -> int:
    cur.execute("SELECT count(*) AS n FROM users WHERE role = 'admin' AND is_active")
    return cur.fetchone()["n"]


def _user_row(cur, user_id: int) -> dict:
    cur.execute(
        "SELECT id, username, display_name, role, is_active, created_at, last_login_at, password_hash <> '' AS has_password "
        "FROM users WHERE id = %s",
        (user_id,),
    )
    row = cur.fetchone()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="User not found")
    return row


def _public_user(row: dict) -> dict:
    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"] or row["username"],
        "role": row["role"],
        "is_active": row["is_active"],
        "has_password": row["has_password"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "last_login_at": row["last_login_at"].isoformat() if row["last_login_at"] else None,
    }


def _check_role(role: str) -> str:
    role = (role or "").strip().lower()
    if role not in ROLES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"Role must be one of {', '.join(ROLES)}")
    return role


@router.get("/admin/users", dependencies=[ADMIN])
def list_users(conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT id, username, display_name, role, is_active, created_at, last_login_at, password_hash <> '' AS has_password "
            "FROM users ORDER BY created_at, id"
        )
        return {"users": [_public_user(r) for r in cur.fetchall()]}


@router.post("/admin/users", dependencies=[ADMIN], status_code=201)
def create_user(data: NewUser, request: Request, admin: dict = Depends(current_user), conn=Depends(get_db_connection)):
    username = data.username.strip().lower()
    if not USERNAME.match(username):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Username: 2-64 letters, digits, dots, dashes or underscores")
    role = _check_role(data.role)
    try:
        password_hash = passwords.hash_password(data.password)
    except passwords.WeakPassword as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc))
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT 1 FROM users WHERE lower(username) = %s", (username,))
        if cur.fetchone():
            raise HTTPException(status.HTTP_409_CONFLICT, detail="That username is taken")
        cur.execute(
            "INSERT INTO users (username, display_name, role, password_hash, password_changed_at) "
            "VALUES (%s, %s, %s, %s, now()) RETURNING id",
            (username, (data.display_name or "").strip() or username, role, password_hash),
        )
        new_id = cur.fetchone()["id"]
        audit.record(cur, "user.created", request=request, actor_id=admin["id"], target_type="user", target_id=new_id, detail={"role": role})
        conn.commit()
        return _public_user(_user_row(cur, new_id))


@router.patch("/admin/users/{user_id}", dependencies=[ADMIN])
def update_user(
    user_id: int, data: UserUpdate, request: Request, admin: dict = Depends(current_user), conn=Depends(get_db_connection)
):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        target = _user_row(cur, user_id)
        changes: dict = {}
        if data.role is not None and data.role != target["role"]:
            changes["role"] = _check_role(data.role)
        if data.is_active is not None and data.is_active != target["is_active"]:
            changes["is_active"] = data.is_active
        if data.display_name is not None and data.display_name.strip():
            changes["display_name"] = data.display_name.strip()
        losing_admin = target["role"] == "admin" and target["is_active"] and (
            changes.get("role", "admin") != "admin" or changes.get("is_active", True) is False
        )
        if losing_admin and _admins(cur) <= 1:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="There must be at least one active admin")
        if user_id == admin["id"] and changes.get("is_active") is False:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="You cannot disable your own account")
        for column, value in changes.items():
            cur.execute(f"UPDATE users SET {column} = %s WHERE id = %s", (value, user_id))  # column from a fixed set
        if changes.get("is_active") is False or (
            "role" in changes and RANK[changes["role"]] < RANK[target["role"]]
        ):
            sessions.revoke_all(cur, user_id)
        if changes:
            audit.record(cur, "user.updated", request=request, actor_id=admin["id"], target_type="user", target_id=user_id,
                         detail={k: v for k, v in changes.items() if k != "display_name"})
        conn.commit()
        return _public_user(_user_row(cur, user_id))


@router.post("/admin/users/{user_id}/password", dependencies=[ADMIN])
def reset_password(
    user_id: int, data: PasswordReset, request: Request, admin: dict = Depends(current_user), conn=Depends(get_db_connection)
):
    if config.settings.demo:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Passwords cannot be changed in the demo")
    try:
        new_hash = passwords.hash_password(data.password)
    except passwords.WeakPassword as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc))
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        _user_row(cur, user_id)
        cur.execute(
            "UPDATE users SET password_hash = %s, password_changed_at = now() WHERE id = %s", (new_hash, user_id)
        )
        sessions.revoke_all(cur, user_id, keep=request.state.session_hash if user_id == admin["id"] else None)
        audit.record(cur, "user.password_reset", request=request, actor_id=admin["id"], target_type="user", target_id=user_id)
        conn.commit()
    return {"ok": True}


@router.delete("/admin/users/{user_id}", dependencies=[ADMIN])
def delete_user(user_id: int, request: Request, admin: dict = Depends(current_user), conn=Depends(get_db_connection)):
    if user_id == admin["id"]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="You cannot remove your own account")
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        target = _user_row(cur, user_id)
        if target["role"] == "admin" and target["is_active"] and _admins(cur) <= 1:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="There must be at least one active admin")
        cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
        audit.record(cur, "user.deleted", request=request, actor_id=admin["id"], target_type="user", target_id=user_id,
                     detail={"username": target["username"]})
        conn.commit()
    return {"ok": True}


@router.get("/admin/audit", dependencies=[ADMIN])
def audit_log(limit: int = 100, conn=Depends(get_db_connection)):
    limit = max(1, min(limit, 500))
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            SELECT a.id, a.at, a.action, a.target_type, a.target_id, a.ip, a.detail, a.success, u.username AS actor
            FROM audit_events a LEFT JOIN users u ON u.id = a.actor_id
            ORDER BY a.id DESC LIMIT %s
            """,
            (limit,),
        )
        rows = cur.fetchall()
    for r in rows:
        r["at"] = r["at"].astimezone(timezone.utc).isoformat()
    return {"events": rows, "as_of": datetime.now(timezone.utc).isoformat()}

"""AI settings (admin), the caller's own AI spend, and on-demand suggestions."""

from __future__ import annotations

import logging
import re
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field

import config
from ai import config as ai_config
from ai import pricing, suggestions
from ai.providers import ProviderError
from scripts.db import get_db_connection
from security import audit, crypto, netguard
from security.deps import ADMIN, MEMBER, VIEWER, current_user

log = logging.getLogger("finances.ai_admin")
router = APIRouter()

WINDOW = re.compile(r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")
MODEL = re.compile(r"^[A-Za-z0-9._:/-]{1,128}$")


class ProviderIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    kind: str
    base_url: str | None = Field(default=None, max_length=300)
    api_key: str | None = Field(default=None, max_length=400)


class ProviderPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    base_url: str | None = Field(default=None, max_length=300)
    api_key: str | None = Field(default=None, max_length=400)
    clear_key: bool = False


class TestIn(BaseModel):
    model: str = Field(min_length=1, max_length=128)


class RouteIn(BaseModel):
    enabled: bool
    policy: str
    fast_provider_id: int | None = None
    fast_model: str | None = None
    fast_effort: str | None = None
    strong_provider_id: int | None = None
    strong_model: str | None = None
    strong_effort: str | None = None
    refine_window: str = "01:00-05:00"
    default_user_monthly_usd: Decimal = Field(ge=0, le=1000)
    overnight_monthly_usd: Decimal = Field(ge=0, le=1000)


class LimitIn(BaseModel):
    monthly_usd: Decimal | None = Field(default=None, ge=0, le=1000)


def _provider_out(row: dict) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "kind": row["kind"],
        "base_url": row["base_url"],
        "has_key": bool(row["api_key_ciphertext"]),
        "key_last4": row["key_last4"],
    }


def _check_base_url(kind: str, base_url: str | None) -> str | None:
    if not base_url:
        if kind == "openai_compatible":
            raise HTTPException(400, detail="An OpenAI-compatible provider needs a base URL")
        return None
    try:
        return netguard.check(base_url)
    except netguard.BlockedURL as exc:
        raise HTTPException(400, detail=f"Base URL not allowed: {exc}")


def _seal(cur, provider_id: int, api_key: str | None) -> None:
    if not api_key:
        cur.execute("UPDATE ai_providers SET api_key_ciphertext = NULL, key_last4 = NULL WHERE id = %s", (provider_id,))
        return
    try:
        sealed = crypto.encrypt(api_key.strip(), context=ai_config.key_context(provider_id))
    except crypto.CryptoUnavailable:
        raise HTTPException(503, detail="FIN_MASTER_KEYS is not set, so keys cannot be stored")
    cur.execute(
        "UPDATE ai_providers SET api_key_ciphertext = %s, key_last4 = %s, updated_at = now() WHERE id = %s",
        (sealed, crypto.last4(api_key.strip()) or None, provider_id),
    )


@router.get("/admin/ai", dependencies=[ADMIN])
def ai_settings(conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM ai_providers ORDER BY name")
        providers = [_provider_out(r) for r in cur.fetchall()]
        routes = {}
        for name, meta in ai_config.ROUTES.items():
            row = ai_config.route_row(cur, name)
            routes[name] = {
                "description": meta["description"],
                **{k: row[k] for k in (
                    "enabled", "policy", "fast_provider_id", "fast_model", "fast_effort",
                    "strong_provider_id", "strong_model", "strong_effort", "refine_window",
                )},
                "default_user_monthly_usd": float(row["default_user_monthly_usd"]),
                "overnight_monthly_usd": float(row["overnight_monthly_usd"]),
            }
        cur.execute(
            """
            SELECT u.id, u.username, u.display_name, l.monthly_usd,
                   coalesce((SELECT sum(c.est_cost_usd) FROM ai_calls c WHERE c.user_id = u.id AND c.at >= %s), 0) AS spent
            FROM users u LEFT JOIN user_ai_limits l ON l.user_id = u.id ORDER BY u.id
            """,
            (ai_config.month_start(),),
        )
        users = [
            {"id": r["id"], "username": r["username"], "display_name": r["display_name"],
             "monthly_usd": float(r["monthly_usd"]) if r["monthly_usd"] is not None else None,
             "spent_usd": float(r["spent"])}
            for r in cur.fetchall()
        ]
        overnight = ai_config.spent_usd(cur, None)
    return {
        "providers": providers,
        "routes": routes,
        "users": users,
        "overnight_spent_usd": overnight,
        "keys_storable": crypto.available(),
        "prices_as_of": pricing.PRICES_AS_OF,
        "kinds": list(ai_config.KINDS),
        "policies": list(ai_config.POLICIES),
        "efforts": list(ai_config.EFFORTS),
    }


@router.post("/admin/ai/providers", dependencies=[ADMIN], status_code=201)
def create_provider(data: ProviderIn, request: Request, user: dict = Depends(current_user), conn=Depends(get_db_connection)):
    if config.settings.demo:
        raise HTTPException(403, detail="AI providers cannot be added in the demo")
    if data.kind not in ai_config.KINDS:
        raise HTTPException(400, detail="Unknown provider kind")
    base_url = _check_base_url(data.kind, data.base_url)
    if data.kind == "anthropic" and not data.api_key:
        raise HTTPException(400, detail="An Anthropic provider needs an API key")
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT 1 FROM ai_providers WHERE lower(name) = lower(%s)", (data.name.strip(),))
        if cur.fetchone():
            raise HTTPException(409, detail="A provider with that name exists")
        cur.execute(
            "INSERT INTO ai_providers (name, kind, base_url) VALUES (%s, %s, %s) RETURNING id",
            (data.name.strip(), data.kind, base_url),
        )
        pid = cur.fetchone()["id"]
        _seal(cur, pid, data.api_key)
        audit.record(cur, "ai.provider_created", request=request, actor_id=user["id"], target_type="ai_provider",
                     target_id=pid, detail={"kind": data.kind})
        conn.commit()
        cur.execute("SELECT * FROM ai_providers WHERE id = %s", (pid,))
        return _provider_out(cur.fetchone())


@router.patch("/admin/ai/providers/{provider_id}", dependencies=[ADMIN])
def update_provider(provider_id: int, data: ProviderPatch, request: Request, user: dict = Depends(current_user),
                    conn=Depends(get_db_connection)):
    if config.settings.demo:
        raise HTTPException(403, detail="AI providers cannot be changed in the demo")
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM ai_providers WHERE id = %s", (provider_id,))
        row = cur.fetchone()
        if row is None:
            raise HTTPException(404, detail="Provider not found")
        if data.name is not None:
            cur.execute("UPDATE ai_providers SET name = %s, updated_at = now() WHERE id = %s", (data.name.strip(), provider_id))
        if data.base_url is not None:
            cur.execute("UPDATE ai_providers SET base_url = %s, updated_at = now() WHERE id = %s",
                        (_check_base_url(row["kind"], data.base_url.strip() or None), provider_id))
        if data.api_key:
            _seal(cur, provider_id, data.api_key)
        elif data.clear_key:
            _seal(cur, provider_id, None)
        audit.record(cur, "ai.provider_updated", request=request, actor_id=user["id"], target_type="ai_provider",
                     target_id=provider_id, detail={"key_changed": bool(data.api_key or data.clear_key)})
        conn.commit()
        cur.execute("SELECT * FROM ai_providers WHERE id = %s", (provider_id,))
        return _provider_out(cur.fetchone())


@router.delete("/admin/ai/providers/{provider_id}", dependencies=[ADMIN])
def delete_provider(provider_id: int, request: Request, user: dict = Depends(current_user), conn=Depends(get_db_connection)):
    with conn.cursor() as cur:
        cur.execute("DELETE FROM ai_providers WHERE id = %s", (provider_id,))
        if cur.rowcount == 0:
            raise HTTPException(404, detail="Provider not found")
        audit.record(cur, "ai.provider_deleted", request=request, actor_id=user["id"], target_type="ai_provider",
                     target_id=provider_id)
        conn.commit()
    return {"ok": True}


@router.post("/admin/ai/providers/{provider_id}/test", dependencies=[ADMIN])
def test_provider(provider_id: int, data: TestIn, conn=Depends(get_db_connection)):
    if not MODEL.match(data.model):
        raise HTTPException(400, detail="Invalid model name")
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM ai_providers WHERE id = %s", (provider_id,))
        row = cur.fetchone()
    conn.rollback()
    if row is None:
        raise HTTPException(404, detail="Provider not found")
    try:
        key = crypto.decrypt(row["api_key_ciphertext"], context=ai_config.key_context(row["id"])) if row["api_key_ciphertext"] else None
        ai_config.provider_for(row["kind"], row["base_url"], key).test(data.model)
    except (crypto.DecryptionFailed, crypto.CryptoUnavailable):
        return {"ok": False, "error": "key_unreadable"}
    except netguard.BlockedURL:
        return {"ok": False, "error": "blocked_url"}
    except ProviderError as exc:
        return {"ok": False, "error": exc.error_class}
    return {"ok": True}


@router.put("/admin/ai/routes/{route}", dependencies=[ADMIN])
def save_route(route: str, data: RouteIn, request: Request, user: dict = Depends(current_user), conn=Depends(get_db_connection)):
    if route not in ai_config.ROUTES:
        raise HTTPException(404, detail="Unknown AI task")
    if data.policy not in ai_config.POLICIES:
        raise HTTPException(400, detail="Unknown policy")
    if not WINDOW.match(data.refine_window):
        raise HTTPException(400, detail="Window must look like 01:00-05:00")
    for tier in ("fast", "strong"):
        model, effort = getattr(data, f"{tier}_model"), getattr(data, f"{tier}_effort")
        if model and not MODEL.match(model):
            raise HTTPException(400, detail=f"Invalid {tier} model name")
        if effort and effort not in ai_config.EFFORTS:
            raise HTTPException(400, detail=f"Invalid {tier} effort")
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        for tier in ("fast", "strong"):
            pid = getattr(data, f"{tier}_provider_id")
            if pid is not None:
                cur.execute("SELECT 1 FROM ai_providers WHERE id = %s", (pid,))
                if not cur.fetchone():
                    raise HTTPException(400, detail=f"Unknown {tier} provider")
        cur.execute(
            """
            INSERT INTO ai_routes (route, enabled, policy, fast_provider_id, fast_model, fast_effort,
                strong_provider_id, strong_model, strong_effort, refine_window,
                default_user_monthly_usd, overnight_monthly_usd, updated_by, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
            ON CONFLICT (route) DO UPDATE SET enabled = EXCLUDED.enabled, policy = EXCLUDED.policy,
                fast_provider_id = EXCLUDED.fast_provider_id, fast_model = EXCLUDED.fast_model,
                fast_effort = EXCLUDED.fast_effort, strong_provider_id = EXCLUDED.strong_provider_id,
                strong_model = EXCLUDED.strong_model, strong_effort = EXCLUDED.strong_effort,
                refine_window = EXCLUDED.refine_window,
                default_user_monthly_usd = EXCLUDED.default_user_monthly_usd,
                overnight_monthly_usd = EXCLUDED.overnight_monthly_usd,
                updated_by = EXCLUDED.updated_by, updated_at = now()
            """,
            (route, data.enabled, data.policy, data.fast_provider_id, data.fast_model or None, data.fast_effort or None,
             data.strong_provider_id, data.strong_model or None, data.strong_effort or None, data.refine_window,
             data.default_user_monthly_usd, data.overnight_monthly_usd, user["id"]),
        )
        audit.record(cur, "ai.route_saved", request=request, actor_id=user["id"], target_type="ai_route", target_id=route,
                     detail={"enabled": data.enabled, "policy": data.policy})
        conn.commit()
    return {"ok": True}


@router.put("/admin/ai/limits/{user_id}", dependencies=[ADMIN])
def set_limit(user_id: int, data: LimitIn, request: Request, user: dict = Depends(current_user), conn=Depends(get_db_connection)):
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM users WHERE id = %s", (user_id,))
        if not cur.fetchone():
            raise HTTPException(404, detail="User not found")
        if data.monthly_usd is None:
            cur.execute("DELETE FROM user_ai_limits WHERE user_id = %s", (user_id,))
        else:
            cur.execute(
                "INSERT INTO user_ai_limits (user_id, monthly_usd) VALUES (%s, %s) "
                "ON CONFLICT (user_id) DO UPDATE SET monthly_usd = EXCLUDED.monthly_usd",
                (user_id, data.monthly_usd),
            )
        audit.record(cur, "ai.limit_set", request=request, actor_id=user["id"], target_type="user", target_id=user_id,
                     detail={"monthly_usd": float(data.monthly_usd) if data.monthly_usd is not None else None})
        conn.commit()
    return {"ok": True}


@router.post("/admin/ai/refine-now", dependencies=[ADMIN])
def refine_now(conn=Depends(get_db_connection)):
    """Run the overnight pass now, outside its window."""
    return suggestions.refine(conn, force=True)


@router.get("/ai/usage", dependencies=[VIEWER])
def my_usage(user: dict = Depends(current_user), conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        row = ai_config.route_row(cur, "categorize")
        return {
            "enabled": bool(row["enabled"]),
            "spent_usd": ai_config.spent_usd(cur, user["id"]),
            "limit_usd": ai_config.limit_usd(cur, "categorize", user["id"]),
        }


@router.post("/transactions/suggest", dependencies=[MEMBER])
def suggest(user: dict = Depends(current_user), conn=Depends(get_db_connection)):
    """Suggest categories for every uncategorized transaction now."""
    return suggestions.suggest_new(conn, user["id"])

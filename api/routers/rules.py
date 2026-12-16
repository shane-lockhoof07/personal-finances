"""Category rules: list, create, change, delete, preview, run; and the rules
the app suggests from how people categorize (see category_rules.py)."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

import psycopg2
from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field, model_validator

import category_rules as rules_mod
from routers.categories import category_names
from scripts.db import get_db_connection
from security import audit
from security.deps import MEMBER, VIEWER, current_user

router = APIRouter()

RULE_COLUMNS = (
    "r.id, r.match_type, r.pattern, r.category, r.min_amount, r.max_amount, r.card_family, r.enabled, "
    "r.origin, r.times_applied, r.times_corrected, r.last_applied_at, r.created_at, u.display_name AS created_by"
)


class RuleIn(BaseModel):
    match_type: Literal["contains", "starts_with", "equals"] = "starts_with"
    pattern: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=80)
    min_amount: Decimal | None = Field(default=None, ge=-10_000_000, le=10_000_000)
    max_amount: Decimal | None = Field(default=None, ge=-10_000_000, le=10_000_000)
    card_family: str | None = Field(default=None, max_length=60)

    model_config = {"extra": "ignore"}

    @model_validator(mode="after")
    def _check(self):
        self.pattern = rules_mod.normalize(self.pattern)
        if len(self.pattern) < 2:
            raise ValueError("pattern needs at least two letters or digits")
        self.category = self.category.strip()
        self.card_family = (self.card_family or "").strip() or None
        if self.min_amount is not None and self.max_amount is not None and self.min_amount > self.max_amount:
            raise ValueError("min_amount is more than max_amount")
        return self

    def rule(self, rule_id: int | None = None) -> rules_mod.Rule:
        return rules_mod.Rule(rule_id, self.match_type, self.pattern, self.category,
                              self.min_amount, self.max_amount, self.card_family)


class RuleCreate(RuleIn):
    origin: Literal["user", "suggested"] = "user"
    # Also categorize what is waiting now; and, if asked, give the rule's
    # category to matching transactions that already have another one.
    apply_uncategorized: bool = True
    recategorize: bool = False


class RuleUpdate(RuleIn):
    enabled: bool = True
    apply_uncategorized: bool = True
    recategorize: bool = False


class Dismissal(BaseModel):
    match_type: Literal["contains", "starts_with", "equals"] = "starts_with"
    pattern: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=80)

    model_config = {"extra": "ignore"}


def _check_category(cur, category: str) -> None:
    if category not in category_names(cur):
        raise HTTPException(422, detail="Unknown category")


def _fetch(cur, rule_id: int) -> dict:
    cur.execute(f"SELECT {RULE_COLUMNS} FROM category_rules r LEFT JOIN users u ON u.id = r.created_by WHERE r.id = %s",
                (rule_id,))
    row = cur.fetchone()
    if row is None:
        raise HTTPException(404, detail="Rule not found")
    return row


def _duplicate() -> HTTPException:
    return HTTPException(409, detail="The same rule already exists")


@router.get("/rules", dependencies=[VIEWER])
def list_rules(conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(f"SELECT {RULE_COLUMNS} FROM category_rules r LEFT JOIN users u ON u.id = r.created_by")
        rows = {r["id"]: r for r in cur.fetchall()}
        # In the order they are tried.
        order = [r.id for r in rules_mod.load_rules(cur, enabled_only=False)]
    return {"rules": [rows[i] for i in order if i in rows]}


@router.post("/rules/preview", dependencies=[MEMBER])
def preview_rule(data: RuleIn, conn=Depends(get_db_connection)):
    """What a rule would match, before it is saved."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        return rules_mod.preview(cur, data.rule())


@router.post("/rules", dependencies=[MEMBER])
def create_rule(data: RuleCreate, request: Request, user: dict = Depends(current_user),
                conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        _check_category(cur, data.category)
        try:
            cur.execute(
                """
                INSERT INTO category_rules (match_type, pattern, category, min_amount, max_amount, card_family,
                                            origin, created_by)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
                """,
                (data.match_type, data.pattern, data.category, data.min_amount, data.max_amount,
                 data.card_family, data.origin, user["id"]),
            )
        except psycopg2.errors.UniqueViolation:
            conn.rollback()
            raise _duplicate()
        rule_id = cur.fetchone()["id"]
        recategorized = rules_mod.recategorize_matching(cur, data.rule(rule_id)) if data.recategorize else 0
        audit.record(cur, "rules.created", request=request, actor_id=user["id"], target_type="category_rule",
                     target_id=rule_id, detail={"match_type": data.match_type, "category": data.category,
                                                "origin": data.origin, "recategorized": recategorized})
        conn.commit()
    applied = rules_mod.apply_to_uncategorized(conn, only_rule=rule_id) if data.apply_uncategorized else 0
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        return {"rule": _fetch(cur, rule_id), "applied": applied, "recategorized": recategorized}


@router.put("/rules/{rule_id}", dependencies=[MEMBER])
def update_rule(rule_id: int, data: RuleUpdate, request: Request, user: dict = Depends(current_user),
                conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        _fetch(cur, rule_id)
        _check_category(cur, data.category)
        try:
            cur.execute(
                """
                UPDATE category_rules SET match_type = %s, pattern = %s, category = %s, min_amount = %s,
                    max_amount = %s, card_family = %s, enabled = %s, updated_at = now()
                WHERE id = %s
                """,
                (data.match_type, data.pattern, data.category, data.min_amount, data.max_amount,
                 data.card_family, data.enabled, rule_id),
            )
        except psycopg2.errors.UniqueViolation:
            conn.rollback()
            raise _duplicate()
        recategorized = (
            rules_mod.recategorize_matching(cur, data.rule(rule_id)) if data.recategorize and data.enabled else 0
        )
        audit.record(cur, "rules.updated", request=request, actor_id=user["id"], target_type="category_rule",
                     target_id=rule_id, detail={"enabled": data.enabled, "category": data.category,
                                                "recategorized": recategorized})
        conn.commit()
    applied = (
        rules_mod.apply_to_uncategorized(conn, only_rule=rule_id)
        if data.apply_uncategorized and data.enabled else 0
    )
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        return {"rule": _fetch(cur, rule_id), "applied": applied, "recategorized": recategorized}


@router.delete("/rules/{rule_id}", dependencies=[MEMBER])
def delete_rule(rule_id: int, request: Request, user: dict = Depends(current_user),
                conn=Depends(get_db_connection)):
    """Transactions the rule categorized keep their category."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("DELETE FROM category_rules WHERE id = %s", (rule_id,))
        if cur.rowcount == 0:
            raise HTTPException(404, detail="Rule not found")
        audit.record(cur, "rules.deleted", request=request, actor_id=user["id"], target_type="category_rule",
                     target_id=rule_id)
        conn.commit()
    return {"deleted": True}


@router.post("/rules/apply", dependencies=[MEMBER])
def apply_rules(conn=Depends(get_db_connection)):
    """Run every enabled rule on the uncategorized transactions now."""
    return {"applied": rules_mod.apply_to_uncategorized(conn)}


@router.get("/rules/suggestions", dependencies=[VIEWER])
def rule_suggestions(conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        return {"suggestions": rules_mod.suggest_rules(cur)}


@router.post("/rules/suggestions/dismiss", dependencies=[MEMBER])
def dismiss_suggestion(data: Dismissal, user: dict = Depends(current_user), conn=Depends(get_db_connection)):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO category_rule_dismissals (match_type, pattern, category, dismissed_by) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
            (data.match_type, rules_mod.normalize(data.pattern), data.category.strip(), user["id"]),
        )
        conn.commit()
    return {"dismissed": True}

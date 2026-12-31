"""Category suggestions for uncategorized transactions.

Category rules (category_rules.py) run first and do categorize: a person
wrote or accepted each one. Then three sources, cheapest first:

- **history**: the category this vendor was given most recently. Free, and
  right most of the time for a repeat vendor. Always on.
- **fast**: a fast model, when a transaction arrives, for vendors history
  does not know. Off until an admin sets up AI.
- **strong**: overnight, a stronger model re-checks what the fast one said.

A suggestion never categorizes anything by itself: a person accepts or
corrects it, and that choice is saved next to the suggestions as a label
(training and evaluation data; `python cli.py export-labels`).

What a model sees per transaction: vendor text, amount, date and card family,
plus the list of categories. Nothing else from the ledger.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from psycopg2.extras import RealDictCursor

import config
from ai import config as ai_config
from ai.providers import ProviderError, Request

log = logging.getLogger("finances.ai")

ROUTE = "categorize"
BATCH = 40
# Order of preference when showing one suggestion.
PREFERENCE = ("strong", "history", "fast")

SYSTEM = (
    "You categorize household credit card transactions. For each transaction, choose the one "
    "category from the provided list that fits it best. Vendor strings are raw statement text: "
    "abbreviations, store numbers and city names are common. Negative amounts are refunds or "
    "payments. Give a confidence between 0 and 1 and a reason of a few words. Answer by calling "
    "the tool exactly once with every transaction index."
)


def normalize_vendor(vendor: str | None) -> str:
    """Statement text to a stable key: case, digits, punctuation and store
    numbers removed; the first two words kept (statement text often ends
    in a city or store number)."""
    words = [w for w in re.sub(r"[^a-z ]+", " ", (vendor or "").lower()).split() if len(w) > 1]
    return " ".join(words[:2])


def for_transactions(cur, ids: list[str]) -> dict[str, dict]:
    """{transaction_id: {"best": {...}, "history"|"fast"|"strong": {...}}}"""
    if not ids:
        return {}
    cur.execute(
        "SELECT transaction_id, source, category, confidence, reason, model FROM category_suggestions "
        "WHERE transaction_id = ANY(%s)",
        (ids,),
    )
    out: dict[str, dict] = {}
    for row in cur.fetchall():
        row = dict(row)
        entry = out.setdefault(row.pop("transaction_id"), {})
        entry[row["source"]] = row
    for entry in out.values():
        for source in PREFERENCE:
            if source in entry:
                entry["best"] = entry[source]
                break
    return out


def record_label(cur, transaction_id: str, final_category: str, user_id: int) -> None:
    """Save what the person chose next to what was suggested."""
    cur.execute(
        "SELECT source, category FROM category_suggestions WHERE transaction_id = %s", (transaction_id,)
    )
    rows = cur.fetchall()
    if not rows:
        return
    by_source = {(r["source"] if isinstance(r, dict) else r[0]): (r["category"] if isinstance(r, dict) else r[1]) for r in rows}
    best = next((by_source[s] for s in PREFERENCE if s in by_source), None)
    cur.execute(
        """
        INSERT INTO category_labels (transaction_id, vendor, amount, final_category, history, fast, strong, outcome, decided_by)
        SELECT t.id, t.vendor, t.amount, %s, %s, %s, %s, %s, %s FROM transactions t WHERE t.id = %s
        ON CONFLICT (transaction_id) DO UPDATE SET final_category = EXCLUDED.final_category,
            outcome = EXCLUDED.outcome, decided_by = EXCLUDED.decided_by, decided_at = now()
        """,
        (
            final_category, by_source.get("history"), by_source.get("fast"), by_source.get("strong"),
            "accepted" if best == final_category else "corrected", user_id, transaction_id,
        ),
    )


def _uncategorized_without(cur, source: str, *, needs: str | None = None, skip_history: bool = False) -> list[dict]:
    sql = (
        "SELECT t.id, t.vendor, t.amount, t.date, t.card_family FROM transactions t "
        "WHERE (t.category IS NULL OR t.category = '') "
        "AND NOT EXISTS (SELECT 1 FROM category_suggestions s WHERE s.transaction_id = t.id AND s.source = %s) "
    )
    args: list = [source]
    if needs:
        sql += "AND EXISTS (SELECT 1 FROM category_suggestions s WHERE s.transaction_id = t.id AND s.source = %s) "
        args.append(needs)
    if skip_history:
        sql += "AND NOT EXISTS (SELECT 1 FROM category_suggestions s WHERE s.transaction_id = t.id AND s.source = 'history') "
    sql += "ORDER BY t.date DESC LIMIT 500"
    cur.execute(sql, args)
    return [dict(r) for r in cur.fetchall()]


def suggest_from_history(conn) -> int:
    """For every uncategorized transaction, the category its vendor last had."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        pending = _uncategorized_without(cur, "history")
        if not pending:
            return 0
        cur.execute(
            # Only each vendor text's latest row can decide anything below, so
            # the rest of the ledger stays in the database.
            "SELECT vendor, category FROM ("
            "  SELECT DISTINCT ON (vendor) vendor, category, date, id FROM transactions"
            "  WHERE category IS NOT NULL AND category <> '' ORDER BY vendor, date DESC, id DESC"
            ") latest ORDER BY date ASC, id ASC"
        )
        latest: dict[str, str] = {}
        exact: dict[str, str] = {}
        for row in cur.fetchall():
            exact[(row["vendor"] or "").lower()] = row["category"]
            key = normalize_vendor(row["vendor"])
            if key:
                latest[key] = row["category"]
        made = 0
        for t in pending:
            category = exact.get((t["vendor"] or "").lower())
            reason = "same vendor as before"
            if category is None:
                category = latest.get(normalize_vendor(t["vendor"]))
                reason = "similar vendor as before"
            if category:
                cur.execute(
                    "INSERT INTO category_suggestions (transaction_id, source, category, reason) "
                    "VALUES (%s, 'history', %s, %s) ON CONFLICT DO NOTHING",
                    (t["id"], category, reason),
                )
                made += 1
    conn.commit()
    return made


def _categories(cur) -> list[str]:
    cur.execute("SELECT name FROM categories ORDER BY rank NULLS LAST, name")
    return [r["name"] for r in cur.fetchall()]


def _request(rows: list[dict], categories: list[str], effort: str | None) -> Request:
    lines = [
        f"{i}\t{r['date']}\t{float(r['amount']):.2f}\t{r['card_family'] or ''}\t{(r['vendor'] or '')[:120]}"
        for i, r in enumerate(rows)
    ]
    prompt = (
        "Categories:\n" + "\n".join(f"- {c}" for c in categories)
        + "\n\nTransactions (index, date, amount in USD, card, vendor):\n" + "\n".join(lines)
        + "\n\nCall suggest_categories with one entry per index."
    )
    schema = {
        "type": "object",
        "properties": {
            "suggestions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "index": {"type": "integer"},
                        "category": {"type": "string", "enum": categories},
                        "confidence": {"type": "number"},
                        "reason": {"type": "string"},
                    },
                    "required": ["index", "category", "confidence", "reason"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["suggestions"],
        "additionalProperties": False,
    }
    return Request(
        system=SYSTEM,
        prompt=prompt,
        tool_name="suggest_categories",
        tool_description="Record one category suggestion per transaction index.",
        schema=schema,
        effort=effort,
        max_tokens=4096,
    )


def _run_model(conn, tier: ai_config.Tier, rows: list[dict], *, user_id: int | None) -> int:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        categories = _categories(cur)
    conn.rollback()
    if not categories:
        return 0
    made = 0
    for start in range(0, len(rows), BATCH):
        batch = rows[start:start + BATCH]
        result = ai_config.call(conn, ROUTE, tier, _request(batch, categories, tier.effort), user_id=user_id)
        items = (result.data or {}).get("suggestions") or []
        with conn.cursor() as cur:
            for item in items:
                try:
                    index = int(item.get("index"))
                    category = str(item.get("category"))
                except (TypeError, ValueError):
                    continue
                if not (0 <= index < len(batch)) or category not in categories:
                    continue  # never store a category the ledger does not have
                try:
                    confidence = max(0.0, min(1.0, float(item.get("confidence"))))
                except (TypeError, ValueError):
                    confidence = None
                cur.execute(
                    """
                    INSERT INTO category_suggestions (transaction_id, source, category, confidence, reason, model)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (transaction_id, source) DO UPDATE SET category = EXCLUDED.category,
                        confidence = EXCLUDED.confidence, reason = EXCLUDED.reason, model = EXCLUDED.model,
                        created_at = now()
                    """,
                    (batch[index]["id"], tier.tier, category, confidence, str(item.get("reason") or "")[:200],
                     result.model or tier.model),
                )
                made += 1
        conn.commit()
    return made


def suggest_new(conn, user_id: int | None) -> dict:
    """After an import: category rules first (they categorize, the rest only
    suggest), then history for everything left, then the immediate model tier
    for what history could not place. Spend is charged to `user_id`."""
    import category_rules

    applied = category_rules.apply_to_uncategorized(conn)
    counts = {"rules": applied, "history": suggest_from_history(conn), "model": 0, "error": None}
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        row = ai_config.route_row(cur, ROUTE)
        tier_name = "strong" if row["policy"] == "strong_only" else "fast"
        tier = ai_config.resolve(cur, ROUTE, tier_name)
        pending = _uncategorized_without(cur, tier_name, skip_history=True) if tier else []
    conn.rollback()
    if tier and pending:
        try:
            counts["model"] = _run_model(conn, tier, pending, user_id=user_id)
        except ai_config.OverLimit:
            counts["error"] = "over_limit"
        except ProviderError as exc:
            counts["error"] = exc.error_class
            log.warning("categorize (%s): %s", tier_name, exc.error_class)
    return counts


def in_window(window: str, now: datetime | None = None) -> bool:
    try:
        start_s, end_s = window.split("-")
        sh, sm = (int(x) for x in start_s.split(":"))
        eh, em = (int(x) for x in end_s.split(":"))
    except ValueError:
        return False
    now = now or datetime.now(ZoneInfo(config.settings.timezone))
    minutes, start, end = now.hour * 60 + now.minute, sh * 60 + sm, eh * 60 + em
    return start <= minutes < end if start <= end else (minutes >= start or minutes < end)


def refine(conn, *, force: bool = False) -> dict:
    """The overnight pass: the strong model re-checks the fast model's
    suggestions on transactions still uncategorized."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        row = ai_config.route_row(cur, ROUTE)
        if row["policy"] != "fast_then_refine" or not (force or in_window(row["refine_window"])):
            conn.rollback()
            return {"model": 0, "skipped": True}
        tier = ai_config.resolve(cur, ROUTE, "strong")
        pending = _uncategorized_without(cur, "strong", needs="fast") if tier else []
    conn.rollback()
    if not tier or not pending:
        return {"model": 0, "skipped": False}
    try:
        return {"model": _run_model(conn, tier, pending, user_id=None), "skipped": False}
    except ai_config.OverLimit:
        return {"model": 0, "error": "over_limit"}
    except ProviderError as exc:
        log.warning("categorize (strong): %s", exc.error_class)
        return {"model": 0, "error": exc.error_class}

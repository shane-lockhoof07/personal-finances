from fastapi import APIRouter, Depends
from psycopg2.extras import RealDictCursor
from scripts.db import get_db_connection

from security.deps import MEMBER, VIEWER

router = APIRouter()

# Allowed budget item types. "Ignore" excludes a category from every spending
# aggregation and chart (see IGNORED_CATEGORY_SUBQUERY in scripts/db.py).
ITEM_TYPES = {"Needs", "Wants", "Savings/Investments", "Ignore"}

# Categories that are managed internally and cannot be added/updated/deleted.
PROTECTED_CATEGORIES = {"work", "payments"}


def _normalize_item_type(value):
    """Return a valid item_type or None if the value is not recognized."""
    if value in ITEM_TYPES:
        return value
    return None


def _fetch_budget(cur):
    """Fetch all budget items, title-casing the category for display."""
    cur.execute("SELECT category as key, amount as value, item_type FROM budget")
    budget_items = cur.fetchall()

    for item in budget_items:
        if 'key' in item and item['key']:
            item['key'] = item['key'].title()

    return budget_items


def _sync_category(cur, category):
    """Ensure a category exists in the categories table so it shows up on the
    categorize-transactions page. New categories get the next available rank."""
    cur.execute("SELECT 1 FROM categories WHERE name = %s", (category,))
    if cur.fetchone() is None:
        cur.execute("SELECT COALESCE(MAX(rank), 0) + 1 AS next_rank FROM categories")
        next_rank = cur.fetchone()["next_rank"]
        cur.execute(
            "INSERT INTO categories (name, rank) VALUES (%s, %s)",
            (category, next_rank)
        )


@router.get("/budget", dependencies=[VIEWER])
def get_budget(conn = Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        return _fetch_budget(cur)


@router.post("/budget/add", dependencies=[MEMBER])
def add_budget(data: dict, conn = Depends(get_db_connection)):
    key_to_add = data.get("key", "").lower()
    new_value = float(data.get("value", 0))
    item_type = _normalize_item_type(data.get("item_type"))

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM budget WHERE category = %s", (key_to_add,))
        if cur.fetchone() is None and key_to_add not in PROTECTED_CATEGORIES:
            cur.execute(
                "INSERT INTO budget (category, amount, item_type) VALUES (%s, %s, %s)",
                (key_to_add, new_value, item_type)
            )
            # Keep the categorize-transactions list in sync with budget categories.
            _sync_category(cur, key_to_add)
            conn.commit()

        return _fetch_budget(cur)


@router.patch("/budget/update", dependencies=[MEMBER])
def update_budget(data: dict, conn = Depends(get_db_connection)):
    key_to_update = data.get("key", "").lower()
    new_value = float(data.get("value", 0))
    item_type = _normalize_item_type(data.get("item_type"))

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        if item_type is not None:
            cur.execute(
                """UPDATE budget SET amount = %s, item_type = %s
                   WHERE category = %s AND category != 'work' AND category != 'payments'""",
                (new_value, item_type, key_to_update)
            )
        else:
            cur.execute(
                """UPDATE budget SET amount = %s
                   WHERE category = %s AND category != 'work' AND category != 'payments'""",
                (new_value, key_to_update)
            )
        conn.commit()

        return _fetch_budget(cur)


@router.post("/budget/delete", dependencies=[MEMBER])
def delete_budget(data: dict, conn = Depends(get_db_connection)):
    key_to_delete = data.get("key", "").lower()

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "DELETE FROM budget WHERE category = %s AND category != 'work' AND category != 'payments'",
            (key_to_delete,)
        )
        # Keep the categorize-transactions list in sync. Protected categories are
        # never deleted from budget, so they stay in categories as well.
        if cur.rowcount > 0:
            cur.execute("DELETE FROM categories WHERE name = %s", (key_to_delete,))
        conn.commit()

        return _fetch_budget(cur)

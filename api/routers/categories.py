from fastapi import APIRouter, Depends
import psycopg2
from psycopg2.extras import RealDictCursor
from scripts.db import get_db_connection

from security.deps import VIEWER

router = APIRouter()

# Categories that should always appear as an option on the categorize-transactions
# page, even if they have no matching budget entry.
ALWAYS_INCLUDE_CATEGORIES = ["payments"]


def category_names(cur) -> list[str]:
    """The categories a transaction can be given, in rank order: those with a
    budget entry, plus ALWAYS_INCLUDE_CATEGORIES."""
    # Budget categories are the source of truth for the categorize-transactions
    # options.
    cur.execute("""
        SELECT c.name
        FROM categories c
        JOIN budget b ON b.category = c.name
        ORDER BY c.rank
    """)
    names = [row['name'] if isinstance(row, dict) else row[0] for row in cur.fetchall()]

    # Always offer these categories regardless of budget/category state.
    for name in ALWAYS_INCLUDE_CATEGORIES:
        if name not in names:
            names.append(name)
    return names


@router.get("/categories", dependencies=[VIEWER])
async def get_categories(conn = Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        names = category_names(cur)
        # Re-number ranks 1..N so the UI ordering has no gaps.
        categories = {name: idx + 1 for idx, name in enumerate(names)}
        return categories

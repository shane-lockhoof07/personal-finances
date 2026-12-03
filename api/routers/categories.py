from fastapi import APIRouter, Depends
import psycopg2
from psycopg2.extras import RealDictCursor
from scripts.db import get_db_connection

from security.deps import VIEWER

router = APIRouter()

# Categories that should always appear as an option on the categorize-transactions
# page, even if they have no matching budget entry.
ALWAYS_INCLUDE_CATEGORIES = ["payments"]


@router.get("/categories", dependencies=[VIEWER])
async def get_categories(conn = Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        # Budget categories are the source of truth for the categorize-transactions
        # options. Return categories that have a matching budget entry, ordered by
        # their rank.
        cur.execute("""
            SELECT c.name, c.rank
            FROM categories c
            JOIN budget b ON b.category = c.name
            ORDER BY c.rank
        """)
        names = [row['name'] for row in cur.fetchall()]

        # Always offer these categories regardless of budget/category state.
        for name in ALWAYS_INCLUDE_CATEGORIES:
            if name not in names:
                names.append(name)

        # Re-number ranks 1..N so the UI ordering has no gaps.
        categories = {name: idx + 1 for idx, name in enumerate(names)}
        return categories

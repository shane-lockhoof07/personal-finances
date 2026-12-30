from fastapi import APIRouter, Depends
from psycopg2.extras import RealDictCursor

from scripts.db import get_db_connection

from security.deps import MEMBER, VIEWER

router = APIRouter()

# Fallback amount for months earlier than the first recorded change.
DEFAULT_INVESTMENTS = 0


def _fetch_history(cur):
    """Load the investment history, ordered chronologically."""
    cur.execute(
        """
        SELECT id, start_year, start_month, amount
        FROM investment_history
        ORDER BY start_year, start_month
        """
    )
    return [
        {
            "id": r["id"],
            "start_year": int(r["start_year"]),
            "start_month": int(r["start_month"]),
            "amount": float(r["amount"]),
        }
        for r in cur.fetchall()
    ]


def get_investments_for_month(cur, year: int, month: int) -> float:
    """Monthly investment amount in effect for a given (year, month).

    Returns the amount from the most recent history record whose effective start
    (start_year, start_month) is on or before the requested month. Months before
    the earliest record fall back to DEFAULT_INVESTMENTS.
    """
    cur.execute(
        """
        SELECT amount FROM investment_history
        WHERE (start_year, start_month) <= (%s, %s)
        ORDER BY start_year DESC, start_month DESC
        LIMIT 1
        """,
        (year, month),
    )
    row = cur.fetchone()
    if row is None:
        return float(DEFAULT_INVESTMENTS)
    # Support both dict-style and tuple cursors.
    return float(row["amount"] if isinstance(row, dict) else row[0])


def monthly_investments(cur):
    """get_investments_for_month for callers that need many months: reads the
    history once and returns lookup(year, month) -> float."""
    history = _fetch_history(cur)

    def lookup(year: int, month: int) -> float:
        amount = float(DEFAULT_INVESTMENTS)
        for change in history:  # oldest first
            if (change["start_year"], change["start_month"]) > (year, month):
                break
            amount = change["amount"]
        return amount

    return lookup


def _validate(data):
    """Coerce and bounds-check an incoming history payload."""
    start_year = int(data["start_year"])
    start_month = int(data["start_month"])
    amount = float(data["amount"])
    if start_month < 1 or start_month > 12:
        raise ValueError("start_month must be 1-12")
    return start_year, start_month, amount


@router.get("/investments", dependencies=[VIEWER])
def list_investments(conn=Depends(get_db_connection)):
    """Return the full investment history (id/start_year/start_month/amount)."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        return _fetch_history(cur)


@router.post("/investments", dependencies=[MEMBER])
def add_investment(data: dict, conn=Depends(get_db_connection)):
    """Add a new investment change. Upserts on (start_year, start_month) so
    re-saving an existing effective month updates its amount instead of erroring.
    """
    start_year, start_month, amount = _validate(data)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            INSERT INTO investment_history (start_year, start_month, amount)
            VALUES (%s, %s, %s)
            ON CONFLICT (start_year, start_month) DO UPDATE SET amount = EXCLUDED.amount
            """,
            (start_year, start_month, amount),
        )
        conn.commit()
        return _fetch_history(cur)


@router.post("/investments/update", dependencies=[MEMBER])
def update_investment(data: dict, conn=Depends(get_db_connection)):
    """Update an existing investment change by id (effective month + amount)."""
    item_id = int(data["id"])
    start_year, start_month, amount = _validate(data)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            """
            UPDATE investment_history
            SET start_year = %s, start_month = %s, amount = %s
            WHERE id = %s
            """,
            (start_year, start_month, amount, item_id),
        )
        conn.commit()
        return _fetch_history(cur)


@router.delete("/investments/{item_id}", dependencies=[MEMBER])
def delete_investment(item_id: int, conn=Depends(get_db_connection)):
    """Remove an investment change by id."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("DELETE FROM investment_history WHERE id = %s", (item_id,))
        conn.commit()
        return _fetch_history(cur)

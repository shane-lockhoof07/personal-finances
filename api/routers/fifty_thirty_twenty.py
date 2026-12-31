from datetime import datetime

from fastapi import APIRouter, Depends
from psycopg2.extras import RealDictCursor
from routers.investments import monthly_investments
from scripts.db import IGNORED_CATEGORY_SUBQUERY, get_db_connection

from security.deps import VIEWER

router = APIRouter()


def _ytd_investments(investments_for, year: int) -> float:
    """Sum the planned monthly investment amounts for a year, through the current
    month if it's the current year (else all 12). Mirrors the per-month values
    the related-to-income chart uses (investments.monthly_investments)."""
    now = datetime.now()
    last_month = now.month if year == now.year else 12
    return float(sum(investments_for(year, m) for m in range(1, last_month + 1)))


@router.get("/spending/yeartodate/fiftythirtytwenty", dependencies=[VIEWER])
def get_fifty_thirty_twenty(conn=Depends(get_db_connection)):
    """Break year-to-date money flow into 50/30/20 budgeting buckets per year.

    - Needs / Wants are summed from transactions joined to the budget's
      item_type (mirrors the spending filters in get_spending_year_to_date).
      Rent is also a Need but lives in its own table, so it is added to needs.
    - Savings/Investments is derived: total income - total spending. The raw
      value is returned (it may be negative); the frontend floors the pie
      slice at 0 but surfaces the true value in the tooltip.
    """
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        # Needs/Wants spending grouped by year and item_type. Ignored
        # categories are excluded here; because savings is derived as
        # income - needs - wants, dropping them means ignored spending has no
        # effect on the 50/30/20 split (it is neither bucketed nor subtracted).
        # Group by category (and its item_type) so the tooltip can show the
        # categories that make up each bucket, not just the bucket totals.
        cur.execute(f"""
            SELECT t.year, b.item_type, t.category, SUM(t.amount) AS total
            FROM transactions t
            JOIN budget b ON t.category = b.category
            WHERE t.category NOT IN ('payments', 'work')
              AND t.category != '' AND t.category IS NOT NULL
              AND t.{IGNORED_CATEGORY_SUBQUERY}
            GROUP BY t.year, b.item_type, t.category
        """)
        spending_rows = cur.fetchall()

        # Rent counts as a Need but lives in its own table (not in transactions),
        # so sum it per year and fold it into needs below.
        cur.execute("""
            SELECT year, SUM(amount) AS total
            FROM rent
            GROUP BY year
        """)
        rent_rows = cur.fetchall()

        # Total income per year.
        cur.execute("""
            SELECT year, SUM(amount) AS total
            FROM income
            GROUP BY year
        """)
        income_rows = cur.fetchall()

        output = {}
        # Per-year, per-bucket {category: amount} maps for the tooltip breakdown.
        needs_cats = {}
        wants_cats = {}

        def ensure_year(year):
            if year not in output:
                output[year] = {"needs": 0, "wants": 0, "savings": 0, "income": 0}
                needs_cats[year] = {}
                wants_cats[year] = {}

        for row in spending_rows:
            year = str(row["year"])
            ensure_year(year)
            total = float(row["total"] or 0)
            category = row["category"]
            if row["item_type"] == "Needs":
                output[year]["needs"] += total
                needs_cats[year][category] = needs_cats[year].get(category, 0) + total
            elif row["item_type"] == "Wants":
                output[year]["wants"] += total
                wants_cats[year][category] = wants_cats[year].get(category, 0) + total

        for row in rent_rows:
            year = str(row["year"])
            ensure_year(year)
            rent_total = float(row["total"] or 0)
            output[year]["needs"] += rent_total
            # Rent is a Need but lives in its own table; surface it as a line item.
            needs_cats[year]["Rent"] = needs_cats[year].get("Rent", 0) + rent_total

        for row in income_rows:
            year = str(row["year"])
            ensure_year(year)
            output[year]["income"] = float(row["total"] or 0)

        def breakdown(cat_map):
            """[{name, amount}] sorted by amount desc, rounded."""
            return [
                {"name": name, "amount": round(amt, 2)}
                for name, amt in sorted(cat_map.items(), key=lambda kv: kv[1], reverse=True)
            ]

        investments_for = monthly_investments(cur)
        for year, data in output.items():
            total_spending = data["needs"] + data["wants"]
            savings_total = data["income"] - total_spending  # the slice value
            # Split the savings slice into planned investments (YTD, same values
            # as the related-to-income chart) and the leftover true savings.
            investments = _ytd_investments(investments_for, int(year))
            data["savings"] = round(savings_total, 2)
            data["needs"] = round(data["needs"], 2)
            data["wants"] = round(data["wants"], 2)
            data["income"] = round(data["income"], 2)
            data["breakdown"] = {
                "needs": breakdown(needs_cats[year]),
                "wants": breakdown(wants_cats[year]),
                "savings": [
                    {"name": "Investments", "amount": round(investments, 2)},
                    {"name": "Savings", "amount": round(savings_total - investments, 2)},
                ],
            }

        return output

import logging
import calendar
import base64
from datetime import datetime

from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from psycopg2.extras import RealDictCursor
from scripts.db import (
    IGNORED_CATEGORY_SUBQUERY,
    IGNORED_CATEGORY_SUBQUERY_NAME,
    get_db_connection,
)
from email_service import email_service
from routers.investments import get_investments_for_month
from routers.retirement import defaults_from_settings, retirement_coast, retirement_forecast

from security.deps import ADMIN, VIEWER

from routers.settings import get_setting
log = logging.getLogger("finances.reports")
router = APIRouter()


# Pydantic model for email request
class EmailReportRequest(BaseModel):
    month: str
    year: str
    sankey_image: str = None
    pie_current_image: str = None
    pie_12mo_image: str = None
    net_worth_bar_image: str = None


def calculate_coast_fire_v2(current_investments: float, monthly_contribution: float, d: dict) -> dict:
    """
    Calculate Coast Fire using the same logic as the retirement calculator.
    Finds the first year where pmt <= monthly_contribution for 4% mortgage scenario.
    This uses the exact same endpoints and green border logic as the Net Worth retirement calculator.

    Args:
        current_investments: Current investment balance for the selected month
        monthly_contribution: Monthly investment contribution amount

    Returns:
        Dict with coast_fire_year, annual_spending, and nest_egg_needed
    """
    # Build assumptions array matching RetirementCalculator.vue format
    assumptions = [
        {"assumption": "Current Investments", "value": float(current_investments)},
        {"assumption": "Monthly Contribution", "value": float(monthly_contribution)},
        {"assumption": "Rate of Return (%)", "value": d["rate_of_return"]},
        {"assumption": "Inflation Rate (%)", "value": d["inflation_rate"]},
        {"assumption": "Withdrawal Rate (%)", "value": d["withdrawal_rate"]},
        {"assumption": "Mortgage", "value": d["mortgage"]},
        {"assumption": "Food (Monthly)", "value": d["food_monthly"]},
        {"assumption": "Travel (International)", "value": d["travel_international"]},
        {"assumption": "Travel (Domestic)", "value": d["travel_domestic"]},
        {"assumption": "Hobbies", "value": d["hobbies"]},
        {"assumption": "Other Spending", "value": d["other_spending"]},
        {"assumption": "Buffer (%)", "value": d["buffer"]},
    ]

    # Call the existing retirement endpoints (same as Net Worth page uses)
    coast_data = retirement_coast(assumptions, d)
    forecast_data = retirement_forecast(assumptions, d)

    # Find the 4% Mortgage row in coast data
    mortgage_4_row = next(
        (row for row in coast_data["data"] if row["row"] == "4% Mortgage"),
        None
    )

    # Find the 4% Mortgage row in forecast data
    mortgage_4_forecast = next(
        (row for row in forecast_data["data"] if row["row"] == "4% Mortgage"),
        None
    )

    if not mortgage_4_row or not mortgage_4_forecast:
        return {
            "coast_fire_year": None,
            "annual_spending": None,
            "nest_egg_needed": None
        }

    # Find the first year where pmt <= monthly_contribution (green border logic!)
    # This is the exact same logic used in RetirementCalculator.vue for showing green borders
    coast_fire_year = None
    year_keys = sorted([k for k in mortgage_4_row.keys() if isinstance(k, int)])

    for year_key in year_keys:
        year_data = mortgage_4_row[year_key]
        # Green border appears when: pmt <= monthlyContribution
        if year_data["pmt"] <= monthly_contribution:
            coast_fire_year = year_key
            break

    # Get annual spending and nest egg from forecast data
    annual_spending = mortgage_4_forecast.get("current_value")
    nest_egg_needed = mortgage_4_forecast.get("nest_egg")

    return {
        "coast_fire_year": coast_fire_year,
        "annual_spending": round(annual_spending, 0) if annual_spending else None,
        "nest_egg_needed": round(nest_egg_needed, 0) if nest_egg_needed else None
    }


@router.get("/reports/monthly/{month}/{year}", dependencies=[VIEWER])
def get_monthly_report(month: str, year: str, conn=Depends(get_db_connection)):
    """Get comprehensive monthly report data including cash flow summary."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        # Convert month name to month number
        month_name = month.strip()
        month_num = list(calendar.month_name).index(month_name)
        year_str = str(year)
        year_int = int(year)

        # Get income
        cur.execute(
            """
            SELECT amount FROM income
            WHERE year = %s AND month = %s
        """,
            (year_str, month_name),
        )
        income_row = cur.fetchone()
        income = float(income_row["amount"]) if income_row else 0

        # Get discretionary spending (transactions only, excluding payments and housing)
        cur.execute(
            """
            SELECT COALESCE(SUM(amount), 0) as total
            FROM transactions
            WHERE month = %s AND year = %s
            AND category NOT IN ('payments', 'housing')
            AND category != '' AND category IS NOT NULL
            AND """ + IGNORED_CATEGORY_SUBQUERY + """
        """,
            (month_num, year_str),
        )
        transactions_spending = float(cur.fetchone()["total"])

        # Get money transfers
        cur.execute(
            """
            SELECT COALESCE(SUM(amount), 0) as total
            FROM money_transfers
            WHERE extract(month from date) = %s AND year = %s
        """,
            (month_num, year_str),
        )
        money_transfers = float(cur.fetchone()["total"])

        # Calculate discretionary spending
        discretionary_spending = transactions_spending + money_transfers

        # Get rent
        cur.execute(
            """
            SELECT amount FROM rent
            WHERE year = %s AND month = %s
        """,
            (year_str, month_name),
        )
        rent_row = cur.fetchone()
        rent = float(rent_row["amount"]) if rent_row else 0

        # Get investments for this month
        investments = get_investments_for_month(cur, year_int, month_num)

        # Calculate total spent (discretionary + rent + investments)
        total_spent = discretionary_spending + rent + investments

        # Get all categories with budgets (excluding payments and housing)
        cur.execute(f"""
            SELECT c.name, b.amount as budget_amount, c.rank
            FROM categories c
            LEFT JOIN budget b ON c.name = b.category
            WHERE c.name NOT IN ('payments', 'housing')
              AND {IGNORED_CATEGORY_SUBQUERY_NAME}
            ORDER BY b.amount DESC NULLS LAST, c.rank
        """)
        categories = cur.fetchall()

        # Get spending for this month by category
        cur.execute(
            """
            SELECT category, SUM(amount) as total
            FROM transactions
            WHERE month = %s AND year = %s
            AND category NOT IN ('payments', 'housing')
            AND category != '' AND category IS NOT NULL
            AND """ + IGNORED_CATEGORY_SUBQUERY + """
            GROUP BY category
        """,
            (month_num, year_str),
        )
        month_spending = {row["category"]: float(row["total"]) for row in cur.fetchall()}

        # Get year-to-date spending by category
        cur.execute(
            """
            SELECT category, SUM(amount) as total
            FROM transactions
            WHERE year = %s
            AND category NOT IN ('payments', 'housing')
            AND category != '' AND category IS NOT NULL
            AND """ + IGNORED_CATEGORY_SUBQUERY + """
            GROUP BY category
        """,
            (year_str,),
        )
        ytd_spending = {row["category"]: float(row["total"]) for row in cur.fetchall()}

        # Prepare Sankey diagram data
        # Essential categories for discretionary spending
        essential_categories = ['housing', 'gas', 'automotive', 'groceries', 'pet']

        # Calculate totals for Sankey
        sankey_investments = investments
        sankey_rent = rent
        sankey_discretionary_transactions = transactions_spending

        # Calculate savings (what's left after all spending)
        sankey_savings = income - sankey_investments - sankey_discretionary_transactions - sankey_rent - money_transfers

        # Split discretionary into essential and non-essential
        essential_total = 0
        non_essential_total = 0

        for category_name, amount in month_spending.items():
            if category_name.lower() in essential_categories:
                essential_total += amount
            else:
                non_essential_total += amount

        # Build Sankey nodes (simplified - no individual categories)
        # Set explicit depth to ensure flows span full width
        # All final destination nodes should be at depth 3 (rightmost)
        # Desired order on right side (top to bottom): Savings, Investments, Non-Essential, Essential, Rent
        sankey_nodes = [
            {"name": "Income", "depth": 0},                    # Leftmost
            {"name": "Investments & Savings", "depth": 1},     # Column 2
            {"name": "Spending", "depth": 1},                  # Column 2
            {"name": "Non-Discretionary", "depth": 2},         # Column 3
            {"name": "Discretionary", "depth": 2},             # Column 3
            {"name": "Savings", "depth": 3},                   # Rightmost - top
            {"name": "Investments", "depth": 3},               # Rightmost - below Savings
            {"name": "Non-Essential", "depth": 3},             # Rightmost - middle
            {"name": "Essential", "depth": 3},                 # Rightmost - below Non-Essential
            {"name": "Rent", "depth": 3},                      # Rightmost - bottom
        ]

        # Build Sankey links
        sankey_links = []

        # Income splits into "Investments & Savings" and Spending
        total_investments_savings = sankey_investments + sankey_savings
        if total_investments_savings > 0:
            sankey_links.append({"source": "Income", "target": "Investments & Savings", "value": round(total_investments_savings, 0)})

        # "Investments & Savings" splits into Investments and Savings
        if sankey_investments > 0:
            sankey_links.append({"source": "Investments & Savings", "target": "Investments", "value": round(sankey_investments, 0)})
        if sankey_savings > 0:
            sankey_links.append({"source": "Investments & Savings", "target": "Savings", "value": round(sankey_savings, 0)})

        total_spending_flow = sankey_discretionary_transactions + sankey_rent
        if total_spending_flow > 0:
            sankey_links.append({"source": "Income", "target": "Spending", "value": round(total_spending_flow, 0)})

        # Spending splits into Non-Discretionary and Discretionary
        if sankey_rent > 0:
            sankey_links.append({"source": "Spending", "target": "Non-Discretionary", "value": round(sankey_rent, 0)})
            sankey_links.append({"source": "Non-Discretionary", "target": "Rent", "value": round(sankey_rent, 0)})

        if sankey_discretionary_transactions > 0:
            sankey_links.append({"source": "Spending", "target": "Discretionary", "value": round(sankey_discretionary_transactions, 0)})

        # Discretionary splits into Essential and Non-Essential (final nodes - no further breakdown)
        if essential_total > 0:
            sankey_links.append({"source": "Discretionary", "target": "Essential", "value": round(essential_total, 0)})

        if non_essential_total > 0:
            sankey_links.append({"source": "Discretionary", "target": "Non-Essential", "value": round(non_essential_total, 0)})

        sankey_data = {
            "nodes": sankey_nodes,
            "links": sankey_links
        }

        # Calculate months remaining in the year
        months_remaining = 12 - month_num

        # Build category spending data
        category_data = []
        for cat in categories:
            category_name = cat["name"]
            budget = float(cat["budget_amount"]) if cat["budget_amount"] else 0
            spent_this_month = month_spending.get(category_name, 0)
            spent_ytd = ytd_spending.get(category_name, 0)

            annual_budget = budget * 12
            remaining_annual = annual_budget - spent_ytd

            # Calculate monthly amount to stay on budget (avoid division by zero)
            if months_remaining > 0:
                monthly_to_budget = remaining_annual / months_remaining
            else:
                monthly_to_budget = 0

            category_data.append({
                "category": category_name,
                "spent": round(spent_this_month, 0),
                "budget": round(budget, 0),
                "monthly_to_budget": round(monthly_to_budget, 0),
                "annual_remaining": round(remaining_annual, 0)
            })

        # Get top 5 transactions per category for this month
        cur.execute("""
            SELECT c.name as category
            FROM categories c
            WHERE c.name NOT IN ('payments', 'housing')
            ORDER BY c.rank
        """)
        all_categories = [row["category"] for row in cur.fetchall()]

        cur.execute(
            """
            SELECT category, vendor, amount, date
            FROM (
                SELECT category, vendor, amount, date,
                       row_number() OVER (
                           PARTITION BY category ORDER BY ABS(amount) DESC, date DESC, id
                       ) AS place
                FROM transactions
                WHERE month = %s AND year = %s
            ) ranked
            WHERE place <= 5
            ORDER BY category, place
        """,
            (month_num, year_str),
        )
        largest = {}
        for row in cur.fetchall():
            largest.setdefault(row["category"], []).append(row)

        top_transactions = {}
        for category_name in all_categories:
            transactions = largest.get(category_name)
            if transactions:
                top_transactions[category_name] = [
                    {
                        "vendor": t["vendor"],
                        "amount": round(float(t["amount"]), 0),
                        "date": t["date"].strftime("%Y-%m-%d") if t["date"] else ""
                    }
                    for t in transactions
                ]

        # Calculate 12-month average spending by category (excluding current month)
        # Get the previous 12 months (not including the selected month)
        selected_date = datetime(year_int, month_num, 1)
        end_of_previous_month = selected_date - relativedelta(days=1)
        start_of_12_months_ago = end_of_previous_month - relativedelta(months=11)
        start_of_12_months_ago = start_of_12_months_ago.replace(day=1)

        # Query spending for the past 12 months (excluding current month)
        cur.execute(
            """
            SELECT category, SUM(amount) as total, COUNT(DISTINCT (year, month)) as month_count
            FROM transactions
            WHERE date >= %s AND date <= %s
            AND category NOT IN ('payments', 'housing')
            AND category != '' AND category IS NOT NULL
            GROUP BY category
        """,
            (start_of_12_months_ago, end_of_previous_month),
        )
        twelve_month_spending = cur.fetchall()

        # Build 12-month average category data
        avg_category_data = []
        for cat in categories:
            category_name = cat["name"]
            budget = float(cat["budget_amount"]) if cat["budget_amount"] else 0

            # Find this category's spending data
            cat_spending = next(
                (row for row in twelve_month_spending if row["category"] == category_name),
                None
            )

            if cat_spending:
                total_spent = float(cat_spending["total"])
                # Average over 12 months (even if no spending in some months)
                avg_spent = total_spent / 12
            else:
                avg_spent = 0

            avg_category_data.append({
                "category": category_name,
                "spent": round(avg_spent, 0),
                "budget": round(budget, 0)
            })

        # Get last 12 months of net worth data (including selected month)
        # Create datetime object for the selected month
        selected_date = datetime(year_int, month_num, 1)

        # Calculate the start date (11 months before selected month)
        start_date = selected_date - relativedelta(months=11)

        # Build list of months to query
        months_to_query = []
        current_date = start_date
        for _ in range(12):
            months_to_query.append({
                "year": str(current_date.year),
                "month": calendar.month_name[current_date.month],
                "month_num": current_date.month,
                "display": calendar.month_abbr[current_date.month]  # 3-letter abbreviation
            })
            current_date = current_date + relativedelta(months=1)

        # Get net worth data for these months
        cur.execute(
            """
            SELECT year, month, SUM(savings) AS savings, SUM(investments) AS investments
            FROM net_worth
            WHERE year = ANY(%s)
            GROUP BY year, month
        """,
            (sorted({m["year"] for m in months_to_query}),),
        )
        net_worth_by_month = {(row["year"], row["month"]): row for row in cur.fetchall()}
        net_worth_data = []
        for month_info in months_to_query:
            nw_row = net_worth_by_month.get((month_info["year"], month_info["month"]))

            if nw_row and nw_row["savings"] is not None:
                net_worth_data.append({
                    "month": month_info["display"],
                    "year": month_info["year"],
                    "savings": round(float(nw_row["savings"] or 0), 0),
                    "investments": round(float(nw_row["investments"] or 0), 0)
                })
            else:
                net_worth_data.append({
                    "month": month_info["display"],
                    "year": month_info["year"],
                    "savings": 0,
                    "investments": 0
                })

        # Get investment value for the selected month/year for Coast Fire calculation
        cur.execute("""
            SELECT SUM(investments) AS investments
            FROM net_worth
            WHERE year = %s AND month = %s
        """, (year_str, month_name))
        investment_row = cur.fetchone()

        # If no data for selected month, fall back to most recent value
        if not investment_row or not investment_row["investments"]:
            # Group first: the most recent month's total, not one account's row.
            cur.execute("""
                SELECT SUM(investments) AS investments
                FROM net_worth
                GROUP BY year, month
                HAVING SUM(investments) > 0
                ORDER BY year DESC,
                    CASE month
                        WHEN 'January' THEN 1
                        WHEN 'February' THEN 2
                        WHEN 'March' THEN 3
                        WHEN 'April' THEN 4
                        WHEN 'May' THEN 5
                        WHEN 'June' THEN 6
                        WHEN 'July' THEN 7
                        WHEN 'August' THEN 8
                        WHEN 'September' THEN 9
                        WHEN 'October' THEN 10
                        WHEN 'November' THEN 11
                        WHEN 'December' THEN 12
                    END DESC
                LIMIT 1
            """)
            investment_row = cur.fetchone()

        assumptions = defaults_from_settings(cur)
        monthly_contribution = float(get_setting(cur, "retirement.monthlyContribution"))

        current_investments = (
            float(investment_row["investments"]) if investment_row else assumptions["current_investments"]
        )

        # Coast FIRE with the same logic and assumptions as the retirement calculator.
        coast_fire_data = calculate_coast_fire_v2(current_investments, monthly_contribution, assumptions)

        return {
            "month": month_name,
            "year": year_str,
            "cash_flow": {
                "income": round(income, 0),
                "total_spent": round(total_spent, 0),
                "discretionary_spending": round(discretionary_spending, 0),
                "rent": round(rent, 0),
                "investments": round(investments, 0)
            },
            "category_spending": category_data,
            "category_spending_12mo_avg": avg_category_data,
            "sankey_data": sankey_data,
            "coast_fire": coast_fire_data,
            "top_transactions": top_transactions,
            "net_worth_history": net_worth_data
        }


@router.post("/reports/email", dependencies=[ADMIN])
async def send_report_email(request: EmailReportRequest, conn=Depends(get_db_connection)):
    """
    Send monthly report via email with embedded chart images.

    Request body should include:
    - month: Month name (e.g., "January")
    - year: Year as string (e.g., "2025")
    - sankey_image: Base64 encoded image data (optional)
    - pie_current_image: Base64 encoded image data (optional)
    - pie_12mo_image: Base64 encoded image data (optional)
    - net_worth_bar_image: Base64 encoded image data (optional)
    """
    try:
        # Get report data using the existing endpoint logic
        month = request.month
        year = request.year

        report_response = get_monthly_report(month, year, conn)

        # Process chart images
        chart_images = {}
        if request.sankey_image:
            chart_images['sankey'] = request.sankey_image
        if request.pie_current_image:
            chart_images['pie_current'] = request.pie_current_image
        if request.pie_12mo_image:
            chart_images['pie_12mo'] = request.pie_12mo_image
        if request.net_worth_bar_image:
            chart_images['net_worth_bar'] = request.net_worth_bar_image

        # Send email
        result = email_service.send_monthly_report(
            month=month,
            year=year,
            report_data=report_response,
            chart_images=chart_images
        )

        if result is True:
            return {"status": "success", "message": f"Report for {month} {year} sent successfully"}
        else:
            # result is the error message if it failed
            log.error("report email failed: %s", result)
            return {"status": "error", "message": "The email could not be sent; see the API log"}

    except Exception:
        log.exception("report email failed")
        return {"status": "error", "message": "The email could not be sent; see the API log"}

import calendar
from datetime import datetime

import psycopg2
from fastapi import APIRouter, Depends
from psycopg2.extras import RealDictCursor
from routers.investments import get_investments_for_month
from routers.settings import get_setting
from scripts.db import (
    IGNORED_CATEGORY_SUBQUERY,
    IGNORED_CATEGORY_SUBQUERY_NAME,
    get_db_connection,
)

from security.deps import VIEWER

router = APIRouter()


@router.get("/spending/thismonth", dependencies=[VIEWER])
def get_spending_this_month(conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(f"""
            SELECT c.name, b.amount as budget_amount
            FROM categories c
            LEFT JOIN budget b ON c.name = b.category
            WHERE c.name NOT IN ('payments', 'housing')
              AND {IGNORED_CATEGORY_SUBQUERY_NAME}
            ORDER BY c.rank
        """)

        categories = cur.fetchall()
        output = {}

        net = 0
        for cat in categories:
            output[cat["name"]] = [0, cat["budget_amount"] or 0]
            net += float(cat["budget_amount"] or 0)

        this_month = datetime.now().month
        this_year = str(datetime.now().year)

        cur.execute(
            """
            SELECT category, amount
            FROM transactions
            WHERE month = %s AND year = %s AND category NOT IN ('payments', 'housing') AND category != '' AND category IS NOT NULL
            AND """ + IGNORED_CATEGORY_SUBQUERY + """
        """,
            (this_month, this_year),
        )

        transactions = cur.fetchall()

        for trans in transactions:
            category = trans["category"]
            amount = float(trans["amount"])

            if category in output:
                output[category][0] += amount

        month_name = calendar.month_name[this_month]
        cur.execute(
            """
            SELECT amount FROM rent
            WHERE year = %s AND month = %s
        """,
            (this_year, month_name),
        )

        rent_row = cur.fetchone()
        rent_amount = float(rent_row["amount"]) if rent_row else 0

        for key in output:
            output[key][0] = round(output[key][0], 0)

        for category in output:
            net -= output[category][0]

        return {"spending": output, "net": round(net, 0)}


@router.get("/spending/lastmonth", dependencies=[VIEWER])
def get_spending_last_month(conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(f"""
            SELECT c.name, b.amount as budget_amount
            FROM categories c
            LEFT JOIN budget b ON c.name = b.category
            WHERE c.name NOT IN ('payments', 'housing')
              AND {IGNORED_CATEGORY_SUBQUERY_NAME}
            ORDER BY c.rank
        """)

        categories = cur.fetchall()
        output = {}

        net = 0
        for cat in categories:
            output[cat["name"]] = [0, cat["budget_amount"] or 0]
            net += float(cat["budget_amount"] or 0)

        current_month = datetime.now().month
        last_month = current_month - 1 if current_month > 1 else 12
        this_year = str(datetime.now().year)

        if last_month == 12:
            this_year = str(int(this_year) - 1)

        cur.execute(
            """
            SELECT category, amount
            FROM transactions
            WHERE month = %s AND year = %s AND category NOT IN ('payments', 'housing') AND category != '' AND category IS NOT NULL
            AND """ + IGNORED_CATEGORY_SUBQUERY + """
        """,
            (last_month, this_year),
        )

        transactions = cur.fetchall()

        for trans in transactions:
            category = trans["category"]
            amount = float(trans["amount"])

            if category in output:
                output[category][0] += amount

        month_name = calendar.month_name[last_month]
        cur.execute(
            """
            SELECT amount FROM rent
            WHERE year = %s AND month = %s
        """,
            (this_year, month_name),
        )

        rent_row = cur.fetchone()
        rent_amount = float(rent_row["amount"]) if rent_row else 0

        for key in output:
            output[key][0] = round(output[key][0], 0)

        for category in output:
            net -= output[category][0]

        return {"spending": output, "net": round(net, 0)}


@router.get("/spending/specific/{month}/{year}", dependencies=[VIEWER])
def get_specific_month_spending(month: int, year: str, conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(f"""
            SELECT c.name, b.amount as budget_amount
            FROM categories c
            LEFT JOIN budget b ON c.name = b.category
            WHERE c.name NOT IN ('payments', 'housing')
              AND {IGNORED_CATEGORY_SUBQUERY_NAME}
            ORDER BY c.rank
        """)

        categories = cur.fetchall()
        output = {}

        net = 0
        for cat in categories:
            output[cat["name"]] = [0, cat["budget_amount"] or 0]
            net += float(cat["budget_amount"] or 0)

        # Convert month and year to the right types
        month_int = int(month)
        year_str = str(year)

        cur.execute(
            """
            SELECT category, amount
            FROM transactions
            WHERE month = %s AND year = %s AND category NOT IN ('payments', 'housing')
            AND category != '' AND category IS NOT NULL
            AND """ + IGNORED_CATEGORY_SUBQUERY + """
        """,
            (month_int, year_str),
        )

        transactions = cur.fetchall()

        for trans in transactions:
            category = trans["category"]
            amount = float(trans["amount"])

            if category in output:
                output[category][0] += amount

        month_name = calendar.month_name[month_int]
        cur.execute(
            """
            SELECT amount FROM rent
            WHERE year = %s AND month = %s
        """,
            (year_str, month_name),
        )

        rent_row = cur.fetchone()
        rent_amount = float(rent_row["amount"]) if rent_row else 0

        for key in output:
            output[key][0] = round(output[key][0], 0)

        # Get income value, defaults to 7513 if not found
        cur.execute(
            """
            SELECT amount FROM income
            WHERE year = %s AND month = %s
        """,
            (year_str, month_name),
        )

        income_row = cur.fetchone()
        net = float(income_row["amount"]) if income_row else 7513

        for category in output:
            net -= output[category][0]

        return {"spending": output, "net": round(net, 0)}


@router.get("/spending/yeartodate", dependencies=[VIEWER])
def get_spending_year_to_date(conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        statement = f"""
            SELECT year, month, category, amount
            FROM transactions
            WHERE category NOT IN ('payments', 'work') AND category != '' AND category IS NOT NULL
              AND {IGNORED_CATEGORY_SUBQUERY}
            ORDER BY year, month
        """
        cur.execute(statement)

        transactions = cur.fetchall()

        cur.execute(f"""
            SELECT c.name, b.amount as budget_amount
            FROM categories c
            LEFT JOIN budget b ON c.name = b.category
            WHERE c.name NOT IN ('payments', 'housing')
              AND {IGNORED_CATEGORY_SUBQUERY_NAME}
            ORDER BY c.rank
        """)

        categories = cur.fetchall()
        output = {}

        net = 0
        for cat in categories:
            net += float(cat["budget_amount"] or 0)

        month_dict = {i: calendar.month_name[i] for i in range(1, 13)}
        base = {}
        count = {}
        avg_net = {}

        for month in month_dict.values():
            base[month] = [0, 0]

        current_month = datetime.now().month
        current_year = datetime.now().year

        # Get all years from transactions
        years_in_data = set()
        for trans in transactions:
            years_in_data.add(int(trans["year"]))

        # Include current year even if no transactions yet
        years_in_data.add(current_year)

        # Initialize output for all years with budget for applicable months
        for year in years_in_data:
            year_str = str(year)
            output[year_str] = {k: list(v) for k, v in base.items()}
            avg_net[year_str] = 0
            count[year_str] = 0

            # Set budget for all months up to current month (current year) or all 12 (past years)
            for month_num in range(1, 13):
                month_name = calendar.month_name[month_num]
                if year < current_year or (year == current_year and month_num <= current_month):
                    output[year_str][month_name][1] = round(net, 0)

        # Add spending data
        for trans in transactions:
            comp_year = str(trans["year"])
            comp_month = month_dict[trans["month"]]
            category = trans["category"]
            amount = float(trans["amount"])

            if category != "payments" and category != "work":
                output[comp_year][comp_month][0] += amount

        # Calculate averages (exclude current month from average calculation)
        for year_str in output:
            year = int(year_str)
            for month in output[year_str]:
                month_number = list(calendar.month_name).index(month)

                # Only include in average if it's a completed month with budget
                if output[year_str][month][1] > 0:
                    if not (current_month == month_number and current_year == year):
                        count[year_str] += 1
                        avg_net[year_str] += output[year_str][month][1] - output[year_str][month][0]

                output[year_str][month][0] = round(output[year_str][month][0], 0)

        for year in avg_net:
            if count[year] > 0:
                avg_net[year] = round(avg_net[year] / count[year], 0)
            else:
                avg_net[year] = 0

        return {"spending": output, "avg": avg_net}


@router.get("/spending/yeartodate/categorized", dependencies=[VIEWER])
def get_spending_categorized(conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(f"""
            SELECT c.name, b.amount as budget
            FROM categories c
            LEFT JOIN budget b ON c.name = b.category
            WHERE c.name NOT IN ('payments', 'housing')
              AND {IGNORED_CATEGORY_SUBQUERY_NAME}
        """)

        categories = cur.fetchall()

        base = {}
        for cat in categories:
            base[cat["name"]] = [0, cat["budget"] or 0]

        cur.execute(f"""
            SELECT year, extract(month from date) as month_num, to_char(date, 'Month') as month_name,
                   category, amount
            FROM transactions
            WHERE category NOT IN ('payments', 'housing') AND category != '' AND category IS NOT NULL
              AND {IGNORED_CATEGORY_SUBQUERY}
            ORDER BY year, month_num
        """)

        transactions = cur.fetchall()

        current_month = datetime.now().month
        current_year = str(datetime.now().year)
        current_month_name = calendar.month_name[current_month]

        output = {}
        months = {}

        # Ensure current year exists in output with budget data
        output[current_year] = {k: list(v) for k, v in base.items()}
        months[current_year] = set()

        for trans in transactions:
            year = str(trans["year"])
            month_name = trans["month_name"].strip()
            category = trans["category"]
            amount = float(trans["amount"])

            if year not in output:
                output[year] = {k: list(v) for k, v in base.items()}
                months[year] = set()

            # Only count completed months for the average
            if not (month_name == current_month_name and year == current_year):
                months[year].add(month_name)

            if category in output[year]:
                output[year][category][0] += amount

        for year in output:
            for category in output[year]:
                if len(months[year]) > 0:
                    output[year][category][0] = output[year][category][0] / len(months[year])
                output[year][category][0] = round(output[year][category][0], 0)

        return output


@router.get("/spending/yeartodate/realtivetoincome", dependencies=[VIEWER])
def get_spending_relative_to_income(conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        income_cutoff = float(get_setting(cur, "spending.incomeCutoff"))
        cur.execute(f"""
            SELECT year, extract(month from date) as month_num, to_char(date, 'Month') as month_name,
                   category, amount
            FROM transactions
            WHERE category NOT IN ('payments', 'work') AND category != '' AND category IS NOT NULL
              AND {IGNORED_CATEGORY_SUBQUERY}
            ORDER BY year, month_num
        """)

        transactions = cur.fetchall()

        cur.execute("SELECT year, month, amount FROM income ORDER BY year, month")
        income_records = cur.fetchall()

        cur.execute("SELECT year, month, amount FROM rent ORDER BY year, month")
        rent_records = cur.fetchall()

        cur.execute("""
            SELECT year, extract(month from date) as month_num, to_char(date, 'Month') as month_name,
                   amount
            FROM money_transfers
            ORDER BY year, month_num
        """)

        transfers = cur.fetchall()

        month_dict = {i: calendar.month_name[i] for i in range(1, 13)}

        output = {}
        net = {}
        count = {}

        current_year = datetime.now().year
        years = list(range(2025, current_year + 1))

        # Build output structure with month-specific investments
        for year in years:
            year_str = str(year)

            output[year_str] = {}
            for month_num, month in month_dict.items():
                output[year_str][month] = {
                    "month": month,
                    "disposableIncome": 0,
                    "extraIncome": 0,
                    "investments": get_investments_for_month(cur, year, month_num),
                    "spending": 0,
                    "moneyTransfers": 0,
                    "rent": 0,
                }
            net[year_str] = 0
            count[year_str] = 0

        for trans in transactions:
            year = str(trans["year"])
            month_name = trans["month_name"].strip()
            category = trans["category"]
            amount = float(trans["amount"])

            if year in output and category != "payments" and category != "work":
                output[year][month_name]["spending"] += amount

        for transfer in transfers:
            year = str(transfer["year"])
            month_name = transfer["month_name"].strip()
            amount = float(transfer["amount"])

            if year in output:
                output[year][month_name]["moneyTransfers"] += amount

        for rent in rent_records:
            year = str(rent["year"])
            month_name = rent["month"].strip()
            amount = float(rent["amount"])

            if year in output:
                output[year][month_name]["rent"] = amount

        for income in income_records:
            year = str(income["year"])
            month_name = income["month"].strip()
            amount = float(income["amount"])
            if amount <= income_cutoff:
                disposable_amt = amount
                extra_amt = 0
            else:
                flexible = (amount - income_cutoff) * 0.48
                disposable_amt = income_cutoff + flexible
                extra_amt = amount - disposable_amt

            if year in output:
                output[year][month_name]["disposableIncome"] = round(disposable_amt, 2)
                output[year][month_name]["extraIncome"] = round(extra_amt, 2)

        current_month = datetime.now().month
        current_year = str(datetime.now().year)
        current_month_name = calendar.month_name[current_month]

        for year in output:
            for month in output[year]:
                if not (month == current_month_name and year == current_year):
                    month_net = (
                        output[year][month]["disposableIncome"]
                        - output[year][month]["spending"]
                        - output[year][month]["rent"]
                        - output[year][month]["investments"]
                        - output[year][month]["moneyTransfers"]
                    )

                    if (
                        output[year][month]["disposableIncome"] > 0
                        or output[year][month]["spending"] > 0
                        or output[year][month]["rent"] > 0
                    ):
                        net[year] += month_net
                        count[year] += 1

                output[year][month]["spending"] = round(output[year][month]["spending"], 0)
                output[year][month]["moneyTransfers"] = round(output[year][month]["moneyTransfers"], 0)

        avg_net = {}
        for year in net:
            if count[year] > 0:
                avg_net[year] = round(net[year] / count[year], 0)
            else:
                avg_net[year] = 0

        return {"data": output, "avg": avg_net}


@router.get("/spending/past12months/relativetoincome", dependencies=[VIEWER])
def get_spending_past_12_months(conn=Depends(get_db_connection)):
    """Get spending relative to income for the past 12 completed months."""
    from dateutil.relativedelta import relativedelta

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        # Number of completed months to include is preset-driven.
        months_count = int(get_setting(cur, "spending.past12MonthsCount", 12))
        if months_count < 1:
            months_count = 1

        # Income cutoff for the disposable/extra split is preset-driven.
        income_cutoff = float(get_setting(cur, "spending.incomeCutoff"))

        # Calculate the date range: N months ago to last completed month
        now = datetime.now()
        current_month = now.month
        current_year = now.year

        # Last completed month
        if current_month == 1:
            end_month, end_year = 12, current_year - 1
        else:
            end_month, end_year = current_month - 1, current_year

        # N months before the end month (so we get N completed months)
        end_date = datetime(end_year, end_month, 1)
        start_date = end_date - relativedelta(months=months_count - 1)

        # Build list of (year, month) tuples for the past N months
        months_in_range = []
        date_cursor = start_date
        for _ in range(months_count):
            months_in_range.append((date_cursor.year, date_cursor.month))
            date_cursor = date_cursor + relativedelta(months=1)

        # Get transactions for the date range
        cur.execute(f"""
            SELECT year, extract(month from date) as month_num, to_char(date, 'Month') as month_name,
                   category, amount
            FROM transactions
            WHERE category NOT IN ('payments', 'work') AND category != '' AND category IS NOT NULL
              AND {IGNORED_CATEGORY_SUBQUERY}
            ORDER BY year, month_num
        """)
        transactions = cur.fetchall()

        cur.execute("SELECT year, month, amount FROM income ORDER BY year, month")
        income_records = cur.fetchall()

        cur.execute("SELECT year, month, amount FROM rent ORDER BY year, month")
        rent_records = cur.fetchall()

        cur.execute("""
            SELECT year, extract(month from date) as month_num, to_char(date, 'Month') as month_name,
                   amount
            FROM money_transfers
            ORDER BY year, month_num
        """)
        transfers = cur.fetchall()

        # Initialize output for each month in range with year-specific investments
        output = []
        for year, month_num in months_in_range:
            month_name = calendar.month_name[month_num]
            investments = get_investments_for_month(cur, year, month_num)
            output.append(
                {
                    "month": f"{month_name[:3]} {year}",  # "Jan 2025" format
                    "year": year,
                    "month_num": month_num,
                    "month_name": month_name,
                    "disposableIncome": 0,
                    "extraIncome": 0,
                    "investments": investments,
                    "spending": 0,
                    "moneyTransfers": 0,
                    "rent": 0,
                }
            )

        # Create lookup for quick access
        month_lookup = {(m["year"], m["month_num"]): m for m in output}

        # Populate spending
        for trans in transactions:
            year = int(trans["year"])
            month_num = int(trans["month_num"])
            key = (year, month_num)

            if key in month_lookup and trans["category"] not in ("payments", "work"):
                month_lookup[key]["spending"] += float(trans["amount"])

        # Populate transfers
        for transfer in transfers:
            year = int(transfer["year"])
            month_num = int(transfer["month_num"])
            key = (year, month_num)

            if key in month_lookup:
                month_lookup[key]["moneyTransfers"] += float(transfer["amount"])

        # Populate rent
        for rent in rent_records:
            year = int(rent["year"])
            month_name = rent["month"].strip()
            month_num = list(calendar.month_name).index(month_name)
            key = (year, month_num)

            if key in month_lookup:
                month_lookup[key]["rent"] = float(rent["amount"])

        # Populate income
        for income in income_records:
            year = int(income["year"])
            month_name = income["month"].strip()
            month_num = list(calendar.month_name).index(month_name)
            key = (year, month_num)

            if key in month_lookup:
                amount = float(income["amount"])
                if amount <= income_cutoff:
                    disposable_amt = amount
                    extra_amt = 0
                else:
                    flexible = (amount - income_cutoff) * 0.48
                    disposable_amt = income_cutoff + flexible
                    extra_amt = amount - disposable_amt

                month_lookup[key]["disposableIncome"] = round(disposable_amt, 2)
                month_lookup[key]["extraIncome"] = round(extra_amt, 2)

        # Handle negative money transfers by adding them to disposable income
        for m in output:
            if m["moneyTransfers"] < 0:
                # Negative transfers mean money coming back, add to disposable income
                m["disposableIncome"] += abs(m["moneyTransfers"])
                m["moneyTransfers"] = 0

        # Calculate average (only completed months with data)
        total_net = 0
        count = 0

        for m in output:
            # Only include months that have some activity
            has_data = m["disposableIncome"] > 0 or m["spending"] > 0 or m["rent"] > 0

            if has_data:
                month_net = m["disposableIncome"] - m["spending"] - m["rent"] - m["investments"] - m["moneyTransfers"]
                total_net += month_net
                count += 1

            # Round values for display
            m["spending"] = round(m["spending"], 0)
            m["moneyTransfers"] = round(m["moneyTransfers"], 0)

        avg_net = round(total_net / count, 0) if count > 0 else 0

        return {"data": output, "avg": avg_net, "months_counted": count}


@router.get("/spending/transactions/{category}/{month}/{year}", dependencies=[VIEWER])
def get_transactions_by_category(category: str, month: int, year: str, conn=Depends(get_db_connection)):
    """Get all transactions for a specific category, month, and year sorted by absolute value of amount."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        # Convert month and year to the right types
        month_int = int(month)
        year_str = str(year)

        # Query transactions for the specific category, month, and year
        cur.execute(
            """
            SELECT id, card_issuer, date, month, day, year, amount, vendor, category
            FROM transactions
            WHERE category = %s AND month = %s AND year = %s
            ORDER BY ABS(amount) DESC
        """,
            (category, month_int, year_str),
        )

        transactions = cur.fetchall()

        # Calculate total spending for this category in this month
        total_spent = sum(float(t["amount"]) for t in transactions)

        # Get the budget for this category
        cur.execute(
            """
            SELECT amount as budget_amount
            FROM budget
            WHERE category = %s
        """,
            (category,),
        )

        budget_row = cur.fetchone()
        budget_amount = float(budget_row["budget_amount"]) if budget_row else 0

        return {
            "transactions": transactions,
            "total_spent": round(total_spent, 0),
            "budget_amount": round(budget_amount, 0)
        }


@router.get("/spending/ytd/month/{month}/{year}", dependencies=[VIEWER])
def get_spending_by_category_for_month(month: str, year: str, conn=Depends(get_db_connection)):
    """Get spending by category for a specific month and year, ordered by spending descending."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        # Get the month number from the month name
        month_name = month.strip()
        month_num = list(calendar.month_name).index(month_name)
        year_str = str(year)

        # Get all categories and their budgets
        cur.execute(f"""
            SELECT c.name, b.amount as budget_amount
            FROM categories c
            LEFT JOIN budget b ON c.name = b.category
            WHERE c.name NOT IN ('payments', 'housing')
              AND {IGNORED_CATEGORY_SUBQUERY_NAME}
            ORDER BY c.rank
        """)

        categories = cur.fetchall()
        output = []

        # Get transactions for this month/year
        cur.execute(
            """
            SELECT category, SUM(amount) as total_spending
            FROM transactions
            WHERE month = %s AND year = %s AND category NOT IN ('payments', 'housing')
            AND category != '' AND category IS NOT NULL
            AND """ + IGNORED_CATEGORY_SUBQUERY + """
            GROUP BY category
        """,
            (month_num, year_str),
        )

        spending_data = cur.fetchall()
        spending_dict = {row["category"]: float(row["total_spending"]) for row in spending_data}

        # Build output list
        for cat in categories:
            category_name = cat["name"]
            spending = spending_dict.get(category_name, 0)
            budget = float(cat["budget_amount"] or 0) if cat["budget_amount"] else 0

            if spending > 0 or budget > 0:
                output.append({
                    "category": category_name,
                    "spending": round(spending, 0),
                    "budget": round(budget, 0)
                })

        # Sort by spending in descending order
        output.sort(key=lambda x: x["spending"], reverse=True)

        return {
            "month": month_name,
            "year": year_str,
            "categories": output
        }


@router.get("/spending/ytd/category/{category}/{year}", dependencies=[VIEWER])
def get_spending_by_month_for_category(category: str, year: str, conn=Depends(get_db_connection)):
    """Get spending by month for a specific category and year, ordered by month ascending."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        year_str = str(year)

        # Get the budget for this category
        cur.execute(
            """
            SELECT amount as budget_amount
            FROM budget
            WHERE category = %s
        """,
            (category,),
        )

        budget_row = cur.fetchone()
        budget_amount = float(budget_row["budget_amount"]) if budget_row else 0

        # Get spending by month for this category
        cur.execute(
            """
            SELECT month, SUM(amount) as total_spending
            FROM transactions
            WHERE category = %s AND year = %s
            GROUP BY month
            ORDER BY month ASC
        """,
            (category, year_str),
        )

        spending_data = cur.fetchall()

        # Build output list with month names
        output = []
        for row in spending_data:
            month_num = row["month"]
            month_name = calendar.month_name[month_num]
            spending = float(row["total_spending"])

            output.append({
                "month": month_name,
                "month_num": month_num,
                "spending": round(spending, 0),
                "budget": round(budget_amount, 0)
            })

        return {
            "category": category,
            "budget_amount": round(budget_amount, 0),
            "year": year_str,
            "months": output
        }



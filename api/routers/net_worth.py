import logging
import json
from datetime import datetime

from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends
from psycopg2.extras import RealDictCursor
from scripts.db import get_db_connection

from security.deps import MEMBER, VIEWER

log = logging.getLogger("finances.net_worth")
router = APIRouter()


@router.get("/networth", dependencies=[VIEWER])
def get_net_worth(conn=Depends(get_db_connection)):
    """Monthly net worth totals, each with a per-account breakdown.

    Balances are stored per account; the month's savings/investments totals are
    summed here so existing callers keep the shape they already expect, with
    ``accounts`` added alongside.
    """
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""
            SELECT year, month,
                   COALESCE(NULLIF(btrim(account), ''), 'Unidentified') AS account,
                   SUM(savings) AS savings,
                   SUM(investments) AS investments
            FROM net_worth
            GROUP BY year, month, COALESCE(NULLIF(btrim(account), ''), 'Unidentified')
            ORDER BY year, array_position(
                ARRAY['January', 'February', 'March', 'April', 'May', 'June', 'July',
                    'August', 'September', 'October', 'November', 'December'],
                month
            )
        """)

        net_worth_data = cur.fetchall()

        output = {}
        # (year, month) -> the emitted month dict, so per-account rows for the
        # same month accumulate into one entry while preserving query order.
        index = {}

        for item in net_worth_data:
            year = item["year"]
            month = item["month"]
            savings = round(float(item["savings"] or 0), 0)
            investments = round(float(item["investments"] or 0), 0)

            if year not in output:
                output[year] = []

            key = (year, month)
            entry = index.get(key)
            if entry is None:
                entry = {
                    "month": month,
                    "savings": 0.0,
                    "investments": 0.0,
                    "accounts": [],
                }
                index[key] = entry
                output[year].append(entry)

            entry["savings"] += savings
            entry["investments"] += investments
            entry["accounts"].append(
                {
                    "account": item["account"],
                    "savings": savings,
                    "investments": investments,
                }
            )

        # Largest balance first so the tooltip lists the accounts that matter.
        for months in output.values():
            for entry in months:
                entry["accounts"].sort(
                    key=lambda a: a["savings"] + a["investments"], reverse=True
                )

        return output


@router.post("/networth", dependencies=[MEMBER])
def add_net_worth(data: dict, conn=Depends(get_db_connection)):
    try:
        year = data["year"]
        month = data["month"]
        type_key = data["type"].lower()
        amount = float(data["amount"])

        if type_key not in ("savings", "investments"):
            return {"error": f"Invalid type: {type_key}. Must be 'savings' or 'investments'."}

        # Account is optional; entries without one are attributed to
        # 'Unidentified', matching how pre-account rows were migrated.
        account = str(data.get("account") or "").strip() or "Unidentified"

        savings = amount if type_key == "savings" else 0
        investments = amount if type_key == "investments" else 0

        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # One row per (year, month, account); repeated adds accumulate into
            # that account's balance the way they previously accumulated into
            # the month's total.
            cur.execute(
                """
                INSERT INTO net_worth (year, month, account, savings, investments)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (year, month, account) DO UPDATE
                SET savings = net_worth.savings + EXCLUDED.savings,
                    investments = net_worth.investments + EXCLUDED.investments
                """,
                (year, month, account, savings, investments),
            )

            conn.commit()

            return get_net_worth(conn)

    except Exception:
        log.exception("net worth: save failed")
        return {"error": "Could not save the net worth entry"}


@router.get("/networth/accounts", dependencies=[VIEWER])
def get_net_worth_accounts(conn=Depends(get_db_connection)):
    """Distinct account names already used, for the add-entry autocomplete."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""
            SELECT DISTINCT COALESCE(NULLIF(btrim(account), ''), 'Unidentified') AS account
            FROM net_worth
            ORDER BY account
        """)
        return {"accounts": [r["account"] for r in cur.fetchall()]}


@router.get("/networth/stockvesting", dependencies=[VIEWER])
def get_net_worth_stock_vesting(conn=Depends(get_db_connection)):
    today = datetime.now().strftime("%Y-%m-%d")

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""
            SELECT *
            FROM stock_vesting_schedule
            WHERE waived = 'False'
            ORDER BY vesting_date DESC
        """)

        stocks_vesting = cur.fetchall()

        cur.execute(
            """
            SELECT SUM(shares) as vested_shares
            FROM stock_vesting_schedule
            WHERE vesting_date <= %s
            AND waived = 'False'
        """,
            (today,),
        )

        vested_result = cur.fetchone()
        total_vested_shares = vested_result["vested_shares"] if vested_result and vested_result["vested_shares"] else 0

        # Get unique companies for the dropdown
        cur.execute("""
            SELECT DISTINCT company
            FROM stock_vesting_schedule
            WHERE waived = 'False'
            ORDER BY company
        """)
        companies = [row["company"] for row in cur.fetchall()]

        # Calculate per-company vested and total shares
        company_shares = {}
        for company in companies:
            cur.execute(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN vesting_date <= %s THEN shares ELSE 0 END), 0) as vested_shares,
                    COALESCE(SUM(shares), 0) as total_shares
                FROM stock_vesting_schedule
                WHERE company = %s
                AND waived = 'False'
                """,
                (today, company),
            )
            result = cur.fetchone()
            company_shares[company] = {
                "vested_shares": result["vested_shares"],
                "total_shares": result["total_shares"]
            }

        schedule_output = {}
        schedule_details = []
        for item in stocks_vesting:
            date = item["vesting_date"]
            company = item["company"]

            # For backward compatibility, keep the simple date->shares mapping
            if date not in schedule_output:
                schedule_output[date] = item["shares"]
            else:
                schedule_output[date] += item["shares"]

            # Add detailed entry with company information
            schedule_details.append({
                "date": date,
                "shares": item["shares"],
                "company": company
            })

        return {
            "vesting_schedule": schedule_output,
            "total_vested_shares": total_vested_shares,
            "vesting_details": schedule_details,
            "companies": companies,
            "company_shares": company_shares
        }


@router.post("/networth/stockvesting", dependencies=[MEMBER])
def add_net_worth_stock_vesting(data: dict, conn=Depends(get_db_connection)):
    try:
        start_date = data["start"]
        end_date = data["end"]
        schedule = data["schedule"].lower()
        cliff_months = int(data["cliff"])
        total_shares = int(data["shares"])
        company = data.get("company") or "Company"

        try:
            start = datetime.strptime(start_date, "%Y-%m-%d")
            end = datetime.strptime(end_date, "%Y-%m-%d")
            print(f"Parsed dates: start={start}, end={end}")
        except ValueError as e:
            return {"error": "Invalid date format. Expected YYYY-MM-DD."}

        frequency_map = {"monthly": 1, "quarterly": 3, "semi-annually": 6, "annually": 12}

        if schedule not in frequency_map:
            print(f"Invalid schedule: {schedule}")
            return {"error": f"Invalid schedule: {schedule}. Must be one of {list(frequency_map.keys())}"}

        frequency_months = frequency_map[schedule]
        vesting_entries = []

        total_duration_months = ((end.year - start.year) * 12) + (end.month - start.month)
        if end.day >= start.day:
            total_duration_months += 1

        cliff_date = start + relativedelta(months=cliff_months)

        if cliff_months > 0:
            cliff_percentage = cliff_months / total_duration_months
            rounded_percentage = round(cliff_percentage * 20) / 20  # Rounds to nearest 0.05 (5%)
            cliff_shares = int(total_shares * rounded_percentage)

            print(f"Cliff percentage: {cliff_percentage:.2%}, rounded to {rounded_percentage:.2%}")
            print(f"Cliff shares: {cliff_shares}")

            remaining_shares = total_shares - cliff_shares

            periods_after_cliff = (total_duration_months - cliff_months) // frequency_months

            shares_per_period = remaining_shares // periods_after_cliff

            vesting_entries.append((cliff_date.strftime("%Y-%m-%d"), cliff_shares))

            current_date = cliff_date
            for i in range(periods_after_cliff):
                current_date = current_date + relativedelta(months=frequency_months)

                if current_date > end:
                    current_date = end

                if i == periods_after_cliff - 1:
                    remaining_count = remaining_shares - (shares_per_period * periods_after_cliff)
                    shares_to_add = shares_per_period + remaining_count
                else:
                    shares_to_add = shares_per_period

                vesting_entries.append((current_date.strftime("%Y-%m-%d"), shares_to_add))

                if current_date >= end:
                    break
        else:
            periods = total_duration_months // frequency_months
            shares_per_period = total_shares // periods
            remaining_count = total_shares - (shares_per_period * periods)

            current_date = start
            for i in range(periods):
                current_date = current_date + relativedelta(months=frequency_months)

                if current_date > end:
                    current_date = end

                if i == periods - 1:
                    shares_to_add = shares_per_period + remaining_count
                else:
                    shares_to_add = shares_per_period

                vesting_entries.append((current_date.strftime("%Y-%m-%d"), shares_to_add))

                if current_date >= end:
                    break

        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables 
                    WHERE table_name = 'stock_vesting_schedule'
                );
            """)
            table_exists = cur.fetchone()["exists"]

            if not table_exists:
                print("stock_vesting_schedule table does not exist!")
                return {"error": "The stock_vesting_schedule table does not exist in the database."}

            for date, shares in vesting_entries:
                cur.execute(
                    """
                    INSERT INTO stock_vesting_schedule (vesting_date, shares, company, waived)
                    VALUES (%s, %s, %s, %s) RETURNING id
                """,
                    (date, shares, company, "False"),
                )
                inserted_id = cur.fetchone()["id"]

            conn.commit()
            print("All entries inserted and committed successfully")

            return get_net_worth_stock_vesting(conn)

    except Exception as e:
        log.exception("stock vesting: save failed")
        return {"error": "Could not save the vesting schedule"}


@router.post("/networth/stockvesting/end", dependencies=[MEMBER])
def end_stock_vesting_schedule(data: dict, conn=Depends(get_db_connection)):
    """
    End stock vesting schedule by marking all vesting entries after a given date as waived.

    Args:
        data: dict containing 'company' (str) and 'end_date' (str in YYYY-MM-DD format)
    """
    try:
        company = data.get("company")
        end_date = data.get("end_date")

        if not company or not end_date:
            return {"error": "Both 'company' and 'end_date' are required"}

        # Validate date format
        try:
            datetime.strptime(end_date, "%Y-%m-%d")
        except ValueError:
            return {"error": "Invalid date format. Expected YYYY-MM-DD"}

        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # Update all vesting entries after the specified date for the company
            cur.execute(
                """
                UPDATE stock_vesting_schedule
                SET waived = 'True'
                WHERE company = %s
                AND vesting_date > %s
                AND waived = 'False'
                RETURNING id
                """,
                (company, end_date),
            )

            updated_rows = cur.fetchall()
            conn.commit()

            print(f"Ended vesting schedule for {company} after {end_date}. Updated {len(updated_rows)} entries.")

            return {
                "success": True,
                "message": f"Successfully ended vesting schedule for {company} after {end_date}",
                "updated_count": len(updated_rows)
            }

    except Exception as e:
        log.exception("stock vesting: end failed")
        return {"error": "Could not end the vesting schedule"}


_MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
_MONTH_INDEX = {name: i for i, name in enumerate(_MONTHS)}

# Rolling history window and forecast horizon, in months.
_WINDOW_MONTHS = 12
_FORECAST_MONTHS = 3
# Below this many observed points a linear fit is noise, so we return history only.
_MIN_POINTS_TO_FORECAST = 3


def _linear_forecast(values, periods):
    """Least-squares fit over evenly spaced points, extrapolated `periods` ahead.

    x is the index 0..n-1 (months are contiguous by construction), so the fit is
    an ordinary linear regression. A zero-variance x (single point) can't define
    a slope; callers gate on _MIN_POINTS_TO_FORECAST before reaching that case.
    Forecasts are clamped at 0 -- a negative savings or investments balance is
    not meaningful here, and an extrapolated downward trend would otherwise run
    straight through zero.
    """
    n = len(values)
    mean_x = (n - 1) / 2
    mean_y = sum(values) / n

    denom = sum((x - mean_x) ** 2 for x in range(n))
    if denom == 0:
        slope = 0.0
    else:
        slope = sum((x - mean_x) * (y - mean_y) for x, y in enumerate(values)) / denom
    intercept = mean_y - slope * mean_x

    return [max(0.0, intercept + slope * (n + i)) for i in range(periods)]


@router.get("/networth/forecast", dependencies=[VIEWER])
def get_net_worth_forecast(conn=Depends(get_db_connection)):
    """Rolling 12 months of net worth plus a 3-month linear forecast.

    The window is anchored to the latest month present in the table, not to the
    current date, so a gap in recent data shortens the forecast base rather than
    silently forecasting from stale numbers.
    """
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        # Forecast on monthly totals, so per-account rows are summed first.
        cur.execute("""
            SELECT year, month,
                   SUM(savings) AS savings,
                   SUM(investments) AS investments
            FROM net_worth
            GROUP BY year, month
            ORDER BY year, array_position(
                ARRAY['January', 'February', 'March', 'April', 'May', 'June', 'July',
                    'August', 'September', 'October', 'November', 'December'],
                month
            )
        """)
        rows = cur.fetchall()

    # Rows are ordered oldest -> newest by the query; the tail is the window.
    ordered = [
        {
            "year": int(r["year"]),
            "month": r["month"],
            "savings": round(float(r["savings"]), 0),
            "investments": round(float(r["investments"]), 0),
        }
        for r in rows
        if r["month"] in _MONTH_INDEX
    ]
    history = ordered[-_WINDOW_MONTHS:]

    if len(history) < _MIN_POINTS_TO_FORECAST:
        return {
            "history": history,
            "forecast": [],
            "forecast_available": False,
            "reason": (
                f"Need at least {_MIN_POINTS_TO_FORECAST} months of data to forecast; "
                f"have {len(history)}."
            ),
        }

    savings = _linear_forecast([p["savings"] for p in history], _FORECAST_MONTHS)
    investments = _linear_forecast([p["investments"] for p in history], _FORECAST_MONTHS)

    last = history[-1]
    anchor = datetime(last["year"], _MONTH_INDEX[last["month"]] + 1, 1)

    forecast = []
    for i in range(_FORECAST_MONTHS):
        when = anchor + relativedelta(months=i + 1)
        forecast.append({
            "year": when.year,
            "month": _MONTHS[when.month - 1],
            "savings": round(savings[i], 0),
            "investments": round(investments[i], 0),
            "forecast": True,
        })

    return {
        "history": history,
        "forecast": forecast,
        "forecast_available": True,
    }

import calendar
from datetime import date, datetime, timedelta

import psycopg2
from fastapi import APIRouter, Depends
from psycopg2.extras import RealDictCursor
from scripts.db import get_db_connection

from security.deps import MEMBER, VIEWER

router = APIRouter()

def _fetch_recurring_defaults(cur):
    """Load the editable recurring defaults from the database."""
    cur.execute("SELECT day, source, amount FROM recurring_defaults ORDER BY day, source")
    rows = cur.fetchall()
    return [{"day": int(r["day"]), "source": r["source"], "amount": float(r["amount"])} for r in rows]


def get_last_day_of_month(year, month):
    """Return the last day of the given month and year."""
    return calendar.monthrange(year, month)[1]


def get_valid_day_for_month(day, year, month):
    """Ensure the day is valid for the given month, return last day if not."""
    last_day = get_last_day_of_month(year, month)
    return min(day, last_day)


def generate_defaults_for_period(start_date, end_date, defaults):
    """Generate default transactions for the given date range.

    `defaults` is the editable recurring list loaded from the database.
    """
    defaults_for_period = []
    current_date = start_date

    added_sources_by_month = {}

    while current_date <= end_date:
        year = current_date.year
        month = current_date.month
        month_key = f"{year}-{month}"

        if month_key not in added_sources_by_month:
            added_sources_by_month[month_key] = set()

        for default in defaults:
            source = default["source"]

            if source in added_sources_by_month[month_key]:
                continue

            valid_day = get_valid_day_for_month(default["day"], year, month)

            transaction_date = date(year, month, valid_day)

            if start_date <= transaction_date <= end_date:
                defaults_for_period.append(
                    {"date": transaction_date.isoformat(), "source": source, "amount": default["amount"]}
                )

                added_sources_by_month[month_key].add(source)

        current_date += timedelta(days=1)

    return defaults_for_period


@router.get("/moneyschedule", dependencies=[VIEWER])
def get_money_schedule(conn=Depends(get_db_connection)):
    today = date.today()
    end_date = today + timedelta(days=45)

    statement = """
    SELECT * FROM money_schedule
    WHERE date >= CURRENT_DATE 
    AND date <= CURRENT_DATE + INTERVAL '45 days'
    AND source != 'Bank'
    ORDER BY date ASC
    """

    bank_statement = """
    SELECT amount, date FROM money_schedule
    WHERE source = 'Bank'
    ORDER BY date DESC
    LIMIT 1
    """

    intermediate_statement = f""""""

    with conn.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute(statement)
        existing_transactions = cursor.fetchall()

        cursor.execute(bank_statement)
        bank_data = cursor.fetchone()
        bank_amount = bank_data["amount"] if bank_data else None
        bank_date = bank_data["date"] if bank_data else None

        if bank_date:
            intermediate_statement = """
            SELECT amount FROM money_schedule
            WHERE date >= %s
            AND date < CURRENT_DATE
            AND source != 'Bank'
            """
            cursor.execute(intermediate_statement, (bank_date,))
            intermediate_transactions = cursor.fetchall()
            if intermediate_transactions:
                intermediate_amount = sum(txn["amount"] for txn in intermediate_transactions)
                bank_amount += intermediate_amount

        recurring_defaults = _fetch_recurring_defaults(cursor)
        default_transactions = generate_defaults_for_period(today, end_date, recurring_defaults)

        existing_identifiers = {f"{txn['date']}_{txn['source']}" for txn in existing_transactions}

        transactions_to_add = []
        for txn in default_transactions:
            identifier = f"{txn['date']}_{txn['source']}"
            if identifier not in existing_identifiers:
                transactions_to_add.append(txn)

        if transactions_to_add:
            insert_query = """
            INSERT INTO money_schedule (date, source, amount)
            VALUES (%(date)s, %(source)s, %(amount)s)
            RETURNING id, date, source, amount
            """

            newly_added = []
            for txn in transactions_to_add:
                cursor.execute(insert_query, txn)
                newly_added.append(cursor.fetchone())

            conn.commit()

            existing_transactions.extend(newly_added)

            existing_transactions.sort(key=lambda x: x["date"])

    return {"transactions": existing_transactions, "bank_balance": bank_amount if bank_amount else 0}


@router.post("/moneyschedule/add", dependencies=[MEMBER])
def add_money_schedule(data: dict, conn=Depends(get_db_connection)):
    year, month, day = data["date"].split("-")
    date_obj = datetime(int(year), int(month), int(day))
    source = data["source"].title()
    amount = float(data["amount"])

    with conn.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute(
            """
            INSERT INTO money_schedule (date, source, amount)
            VALUES (%s, %s, %s)
            RETURNING id, date, source, amount
        """,
            (date_obj, source, amount),
        )

        conn.commit()

    return get_money_schedule(conn)


@router.post("/moneyschedule/update", dependencies=[MEMBER])
def update_money_schedule(data: dict, conn=Depends(get_db_connection)):
    id = data["id"]
    year, month, day = data["date"].split("-")
    date_obj = datetime(int(year), int(month), int(day))
    source = data["source"]
    amount = float(data["amount"])

    with conn.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute(
            """
            UPDATE money_schedule
            SET date = %s, source = %s, amount = %s
            WHERE id = %s
            RETURNING id, date, source, amount
        """,
            (date_obj, source, amount, id),
        )

        conn.commit()

    return get_money_schedule(conn)


# --- Recurring defaults CRUD (drives Money Schedule prefilling) ---


@router.get("/moneyschedule/recurring", dependencies=[VIEWER])
def list_recurring_defaults(conn=Depends(get_db_connection)):
    """Return all recurring defaults, each with id/day/source/amount."""
    with conn.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute("SELECT id, day, source, amount FROM recurring_defaults ORDER BY day, source")
        rows = cursor.fetchall()
        return [
            {"id": r["id"], "day": int(r["day"]), "source": r["source"], "amount": float(r["amount"])}
            for r in rows
        ]


@router.post("/moneyschedule/recurring", dependencies=[MEMBER])
def add_recurring_default(data: dict, conn=Depends(get_db_connection)):
    day = int(data["day"])
    source = data["source"].strip()
    amount = float(data["amount"])
    with conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO recurring_defaults (day, source, amount) VALUES (%s, %s, %s)",
            (day, source, amount),
        )
        conn.commit()
    return list_recurring_defaults(conn)


@router.post("/moneyschedule/recurring/update", dependencies=[MEMBER])
def update_recurring_default(data: dict, conn=Depends(get_db_connection)):
    item_id = int(data["id"])
    day = int(data["day"])
    source = data["source"].strip()
    amount = float(data["amount"])
    with conn.cursor() as cursor:
        cursor.execute(
            "UPDATE recurring_defaults SET day = %s, source = %s, amount = %s WHERE id = %s",
            (day, source, amount, item_id),
        )
        conn.commit()
    return list_recurring_defaults(conn)


@router.delete("/moneyschedule/recurring/{item_id}", dependencies=[MEMBER])
def delete_recurring_default(item_id: int, conn=Depends(get_db_connection)):
    with conn.cursor() as cursor:
        cursor.execute("DELETE FROM recurring_defaults WHERE id = %s", (item_id,))
        conn.commit()
    return list_recurring_defaults(conn)

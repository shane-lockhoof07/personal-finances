"""Demo mode: a generated household, reset at start and nightly.

DEMO=true replaces the whole ledger with two years of invented data for a
couple, Jordan and Alex, on three cards: spending, income, rent, net worth by
account, transfers, a money schedule, a stock grant and a balance sheet. A
few recent transactions are left uncategorized, with suggestions from
history, so the categorize page has something to do.

Nothing leaves the server in demo mode: no AI provider is configured, and
restore and password changes are refused.
"""

from __future__ import annotations

import calendar
import logging
import random
import uuid
from datetime import date, timedelta

from psycopg2.extras import Json, execute_values

import config
from scripts import db
from security import passwords

log = logging.getLogger("finances.demo")

# (username, display name, role)
DEMO_ACCOUNTS = [
    ("jordan", "Jordan", "admin"),
    ("alex", "Alex", "member"),
    ("guest", "Guest", "viewer"),
]

CATEGORIES = [
    # name, monthly budget, item type, vendors with (low, high) amounts
    ("groceries", 900, "Needs", [("GREENLEAF MARKET", 40, 160), ("HARVEST FOODS #22", 25, 120), ("CORNER BODEGA", 8, 30)]),
    ("dining out", 350, "Wants", [("LUCKY NOODLE HOUSE", 25, 70), ("THE BRICK OVEN", 30, 90), ("TACO GARAGE", 15, 40)]),
    ("coffee", 60, "Wants", [("CORNER CAFE #1042", 4, 9), ("DAILY GRIND ROASTERS", 5, 12)]),
    ("gas", 200, "Needs", [("FUEL STOP 118", 35, 65), ("SUMMIT GAS & GO", 30, 60)]),
    ("utilities", 220, "Needs", [("CITY POWER & LIGHT", 70, 140), ("RIVERSIDE WATER DEPT", 30, 60), ("FIBERLINK INTERNET", 65, 65)]),
    ("shopping", 250, "Wants", [("ONLINE MEGASTORE", 15, 120), ("HOMEGOODS DEPOT", 20, 150)]),
    ("travel", 400, "Wants", [("SKYWAY AIRLINES", 180, 420), ("HARBOR VIEW HOTEL", 140, 300)]),
    ("pets", 80, "Needs", [("PAWS & CLAWS SUPPLY", 25, 70)]),
    ("medical", 100, "Needs", [("WELLSPRING PHARMACY", 10, 45), ("VALLEY CLINIC", 25, 120)]),
    ("subscriptions", 45, "Wants", [("STREAMFLIX", 16, 16), ("MUSICBOX PREMIUM", 11, 11), ("CLOUDSAFE STORAGE", 3, 3)]),
    ("gifts", 100, "Wants", [("PAPER & RIBBON", 15, 80)]),
    ("housing", 0, "Needs", []),
    ("payments", 0, "Ignore", [("AUTOPAY THANK YOU", -1500, -400)]),
]
CARDS = [("discover", "discover"), ("amex_blue", "amex"), ("capone_venture", "capital_one")]
MONTHS = list(calendar.month_name)[1:]


def _months(n: int) -> list[tuple[int, int]]:
    today = date.today()
    y, m = today.year, today.month
    out = []
    for _ in range(n):
        out.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(out))


def _wipe(cur) -> None:
    cur.execute(
        "SELECT string_agg(format('%I', tablename), ', ') FROM pg_tables "
        "WHERE schemaname = 'public' AND tablename <> 'schema_migrations'"
    )
    cur.execute(f"TRUNCATE {cur.fetchone()[0]} RESTART IDENTITY CASCADE")


def _users(cur) -> None:
    pw = config.settings.demo_password
    if len(pw) < passwords.MIN_LENGTH:
        log.warning("DEMO_PASSWORD is shorter than %d characters; the demo accounts get none", passwords.MIN_LENGTH)
        pw_hash = ""
    else:
        pw_hash = passwords.hash_password(pw)
    for username, name, role in DEMO_ACCOUNTS:
        cur.execute(
            "INSERT INTO users (username, display_name, role, password_hash) VALUES (%s, %s, %s, %s)",
            (username, name, role, pw_hash),
        )


def _transactions(cur, rng: random.Random, months: list[tuple[int, int]]) -> None:
    rows = []
    line = {}
    today = date.today()
    for y, m in months:
        days = calendar.monthrange(y, m)[1]
        for name, budget, _, vendors in CATEGORIES:
            if not vendors:
                continue
            count = {"groceries": 9, "dining out": 6, "coffee": 8, "gas": 4, "utilities": 3, "shopping": 4,
                     "travel": 1 if rng.random() < 0.4 else 0, "pets": 1, "medical": 1 if rng.random() < 0.5 else 0,
                     "subscriptions": 3, "gifts": 1 if m in (11, 12) or rng.random() < 0.2 else 0, "payments": 2}[name]
            for i in range(count):
                vendor, lo, hi = vendors[i % len(vendors)] if name in ("utilities", "subscriptions") else rng.choice(vendors)
                d = date(y, m, rng.randint(1, days))
                if d > today:
                    continue
                card, family = rng.choice(CARDS)
                amount = round(rng.uniform(lo, hi), 2)
                key = (family, d, amount, vendor)
                line[key] = line.get(key, -1) + 1
                rows.append((str(uuid.uuid4()), card, family, d, d.month, d.day, d.year, amount, vendor, name, line[key]))
    # The newest week stays uncategorized: something for the categorize page.
    cutoff = today - timedelta(days=6)
    rows = [r[:9] + ("" if r[3] >= cutoff and r[9] != "payments" else r[9], r[10]) for r in rows]
    # Two vendors the ledger has never seen, so history has no answer for them.
    for vendor, amount in (("NORTHSTAR CLIMBING GYM", 89.0), ("BLUE HERON BOOKSHOP", 23.5)):
        d = today - timedelta(days=rng.randint(0, 5))
        rows.append((str(uuid.uuid4()), "discover", "discover", d, d.month, d.day, d.year, amount, vendor, "", 0))
    execute_values(
        cur,
        "INSERT INTO transactions (id, card_issuer, card_family, date, month, day, year, amount, vendor, category, line_id) VALUES %s",
        rows,
    )


def _ledger(cur, rng: random.Random, months: list[tuple[int, int]]) -> None:
    for rank, (name, budget, kind, _) in enumerate(CATEGORIES, 1):
        cur.execute("INSERT INTO categories (name, rank) VALUES (%s, %s)", (name, rank))
        cur.execute("INSERT INTO budget (category, amount, item_type) VALUES (%s, %s, %s)", (name, budget, kind))
    cur.execute("INSERT INTO categories (name, rank) VALUES ('work', %s)", (len(CATEGORIES) + 1,))
    cur.execute("INSERT INTO budget (category, amount, item_type) VALUES ('work', 0, 'Ignore')")
    savings, brokerage, retirement = 18000.0, 42000.0, 61000.0
    for y, m in months:
        month = MONTHS[m - 1]
        income = 9200 + (600 if m in (3, 9) else 0) + rng.randint(-150, 150)
        cur.execute("INSERT INTO income (year, month, amount) VALUES (%s, %s, %s)", (y, month, income))
        cur.execute("INSERT INTO rent (year, month, amount) VALUES (%s, %s, %s)", (y, month, 2150 if y < date.today().year else 2250))
        savings += rng.uniform(300, 900)
        brokerage *= 1 + rng.uniform(-0.03, 0.045)
        brokerage += 750
        retirement *= 1 + rng.uniform(-0.025, 0.04)
        retirement += 1000
        for account, s, i in (("Checking & Savings", savings, 0), ("Brokerage", 0, brokerage), ("401(k)", 0, retirement)):
            cur.execute(
                "INSERT INTO net_worth (year, month, account, savings, investments) VALUES (%s, %s, %s, %s, %s)",
                (str(y), month, account, round(s, 2), round(i, 2)),
            )
        if rng.random() < 0.5:
            cur.execute(
                "INSERT INTO money_transfers (id, date, year, month, amount, type, description) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (str(uuid.uuid4()), date(y, m, 1), str(y), m, rng.choice([120, 250, -300, 600]),
                 rng.choice(["Venmo", "PayPal", "Cash"]), rng.choice(["Concert tickets", "Shared dinner", "Gift split", "Moving help"])),
            )
    first_year = months[0][0]
    cur.execute("INSERT INTO investment_history (start_year, start_month, amount) VALUES (%s, 1, 1500), (%s, 1, 1750)",
                (first_year, first_year + 1))
    for day, source, amount in ((1, "Rent", -2250), (5, "Paycheck (Jordan)", 2600), (12, "Discover", 0),
                                (15, "Paycheck (Alex)", 2000), (20, "Amex Blue", 0), (25, "Capital One Venture", 0)):
        cur.execute("INSERT INTO recurring_defaults (day, source, amount) VALUES (%s, %s, %s)", (day, source, amount))
    cur.execute("INSERT INTO money_schedule (date, source, amount) VALUES (%s, 'Bank', 6400)", (date.today() - timedelta(days=2),))
    grant = date(months[0][0], months[0][1], 15)
    for q in range(16):
        vest = grant + timedelta(days=91 * (q + 4))
        cur.execute("INSERT INTO stock_vesting_schedule (vesting_date, shares, company, waived) VALUES (%s, 250, 'Acme Robotics', FALSE)",
                    (vest,))
    years = sorted({y for y, _ in months})
    for item_type, category, name, base in (("assets", "cash", "Emergency fund", 15000), ("assets", "investments", "Brokerage", 40000),
                                            ("assets", "vehicles", "Hatchback", 14000), ("liabilities", "carLoans", "Car loan", 9000)):
        data = [{str(y): round(base * (1.08 if item_type == "assets" else 0.7) ** i, 2)} for i, y in enumerate(years)]
        cur.execute(
            "INSERT INTO annual_balance_sheet (item_id, type, category, name, annual_data, status) VALUES (%s, %s, %s, %s, %s, 'active')",
            (str(uuid.uuid4()), item_type, category, name, Json(data)),
        )


def reset() -> None:
    """Replace everything with a fresh generated household."""
    from ai import suggestions

    rng = random.Random(20261202)
    months = _months(24)
    conn = db.connect(retries=10)
    try:
        with conn.cursor() as cur:
            _wipe(cur)
            _users(cur)
            _ledger(cur, rng, months)
            _transactions(cur, rng, months)
        conn.commit()
        made = suggestions.suggest_from_history(conn)
        log.info("demo: household generated (%d months, %d history suggestions)", len(months), made)
    finally:
        conn.close()

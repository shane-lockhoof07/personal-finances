"""The pages that add up the whole ledger do it in SQL. These tests add the
same made-up ledger up again row by row, as the code did before, and expect the
same answers, and check that a page's queries do not grow with the ledger."""

from __future__ import annotations

import calendar
import random
import subprocess
import sys
import time
import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal

import pytest
from dateutil.relativedelta import relativedelta
from psycopg2.extras import execute_values

import category_rules
from ai import suggestions
from routers.investments import get_investments_for_month, monthly_investments
from scripts import db

BUDGET = [("groceries", 900, "Needs"), ("coffee", 60, "Wants"), ("travel", 400, "Wants"), ("work", 0, "Ignore"),
          ("hobby", 50, "Ignore"), ("payments", 0, "Ignore"), ("housing", 0, "Needs")]
CATEGORIES = [name for name, _, _ in BUDGET] + ["unbudgeted"]
IGNORED = {name for name, _, kind in BUDGET if kind == "Ignore"}
VENDORS = ["CORNER CAFE", "GREENLEAF MARKET", "SKYWAY AIRLINES", "LUCKY NOODLE HOUSE"]


@pytest.fixture()
def ledger(conn):
    """Three years with refunds, blank and missing categories, and months
    with nothing in them. Returns the transactions as dicts."""
    rng = random.Random(11)
    first = date.today().replace(day=1) - relativedelta(months=35)
    rows = []
    for i in range(36):
        month = first + relativedelta(months=i)
        if i in (4, 20):
            continue
        for _ in range(40):
            day = month.replace(day=rng.randint(1, calendar.monthrange(month.year, month.month)[1]))
            rows.append({
                "id": str(uuid.UUID(int=rng.getrandbits(128))), "date": day,
                "amount": Decimal(rng.randint(-4000, 30000)) / 100,
                "vendor": f"{rng.choice(VENDORS)} {rng.randint(1, 30)}",
                "category": rng.choice(CATEGORIES + ["", None]),
            })
    with conn.cursor() as cur:
        execute_values(cur, "INSERT INTO categories (name, rank) VALUES %s", [(n, i) for i, n in enumerate(CATEGORIES)])
        execute_values(cur, "INSERT INTO budget (category, amount, item_type) VALUES %s", BUDGET)
        execute_values(
            cur,
            "INSERT INTO transactions (id, card_issuer, card_family, date, month, day, year, amount, vendor, category,"
            " line_id) VALUES %s",
            [(r["id"], "discover", "discover", r["date"], r["date"].month, r["date"].day, r["date"].year, r["amount"],
              r["vendor"], r["category"], i) for i, r in enumerate(rows)],
        )
        for i in range(36):
            month = first + relativedelta(months=i)
            name = calendar.month_name[month.month]
            cur.execute("INSERT INTO income VALUES (%s, %s, %s)", (month.year, name, 5000 + i))
            cur.execute("INSERT INTO rent VALUES (%s, %s, 1500)", (month.year, name))
            for account in ("Checking", "Brokerage"):
                cur.execute("INSERT INTO net_worth (year, month, account, savings, investments) VALUES (%s, %s, %s, %s, %s)",
                            (str(month.year), name, account, 1000 + i, 20000 + 100 * i))
        later = first + relativedelta(months=17)
        execute_values(cur, "INSERT INTO investment_history (start_year, start_month, amount) VALUES %s",
                       [(first.year, first.month, 700), (later.year, later.month, 950.5)])
    return rows


def counted(rows, *left_out):
    return [r for r in rows if r["category"] and r["category"] not in IGNORED and r["category"] not in left_out]


def dollars(amount: Decimal, months: int = 1) -> float:
    return round(float(amount) / months, 0)


def test_year_to_date_matches_the_rows(ledger, member):
    expected = defaultdict(Decimal)
    for r in counted(ledger, "payments", "work"):
        expected[str(r["date"].year), calendar.month_name[r["date"].month]] += r["amount"]
    spending = member.get("/spending/yeartodate").json()["spending"]
    assert {y for y, _ in expected} <= set(spending)
    for year, months in spending.items():
        for month, (spent, _) in months.items():
            assert spent == dollars(expected[year, month]), (year, month)


def test_year_by_category_matches_the_rows(ledger, member):
    expected, months = defaultdict(Decimal), defaultdict(set)
    today = date.today()
    for r in counted(ledger, "payments", "housing"):
        year = str(r["date"].year)
        expected[year, r["category"]] += r["amount"]
        if (r["date"].year, r["date"].month) != (today.year, today.month):
            months[year].add(r["date"].month)
    output = member.get("/spending/yeartodate/categorized").json()
    assert {y for y, _ in expected} <= set(output)
    for year, categories in output.items():
        assert set(categories) == {"groceries", "coffee", "travel", "unbudgeted"}
        for category, (spent, _) in categories.items():
            assert spent == dollars(expected[year, category], len(months[year]) or 1), (year, category)


def test_relative_to_income_matches_the_rows(ledger, member, conn):
    expected = defaultdict(Decimal)
    for r in counted(ledger, "payments", "work"):
        expected[r["date"].year, r["date"].month] += r["amount"]
    with conn.cursor() as cur:
        by_year = member.get("/spending/yeartodate/realtivetoincome").json()["data"]
        assert by_year
        for year, months in by_year.items():
            for number in range(1, 13):
                m = months[calendar.month_name[number]]
                assert m["spending"] == dollars(expected[int(year), number]), (year, number)
                assert m["investments"] == get_investments_for_month(cur, int(year), number)
        past = member.get("/spending/past12months/relativetoincome").json()["data"]
        assert len(past) == 12
        for m in past:
            assert m["spending"] == dollars(expected[m["year"], m["month_num"]]), m["month"]
            assert m["investments"] == get_investments_for_month(cur, m["year"], m["month_num"])


def test_monthly_report_matches_the_rows(ledger, member):
    when = date.today().replace(day=1) - relativedelta(months=1)
    report = member.get(f"/reports/monthly/{calendar.month_name[when.month]}/{when.year}").json()
    for category in CATEGORIES:
        amounts = sorted((r["amount"] for r in ledger if r["category"] == category
                          and (r["date"].year, r["date"].month) == (when.year, when.month)), key=abs, reverse=True)
        top = [t["amount"] for t in report["top_transactions"].get(category, [])]
        assert top == ([] if category in ("payments", "housing") else [dollars(a) for a in amounts[:5]]), category
    newest = 34  # the fixture's month before this one
    assert [(m["savings"], m["investments"]) for m in report["net_worth_history"]] == [
        (2.0 * (1000 + i), 2.0 * (20000 + 100 * i)) for i in range(newest - 11, newest + 1)]


def test_all_transactions_have_the_same_fields_and_types(ledger, member):
    response = member.get("/transactions")
    assert response.headers["content-type"] == "application/json"
    got = {t["id"]: t for t in response.json()["transactions"]}
    assert len(got) == len(ledger)
    for i, r in enumerate(ledger):
        assert got[r["id"]] == {
            "id": r["id"], "card_issuer": "discover", "card_family": "discover", "date": r["date"].isoformat(),
            "month": r["date"].month, "day": r["date"].day, "year": r["date"].year, "amount": float(r["amount"]),
            "vendor": r["vendor"], "category": r["category"], "line_id": i, "category_rule_id": None,
        }
    dates = [t["date"] for t in response.json()["transactions"]]
    assert dates == sorted(dates, reverse=True)


def test_investments_lookup_matches_the_query(conn):
    with conn.cursor() as cur:
        cur.execute("INSERT INTO investment_history (start_year, start_month, amount) VALUES"
                    " (2025, 12, 300.25), (2024, 3, 100), (2025, 1, 200)")
    with db.pooled() as c:
        from psycopg2.extras import RealDictCursor

        with c.cursor(cursor_factory=RealDictCursor) as cur:
            lookup = monthly_investments(cur)
            for year in (2023, 2024, 2025, 2026):
                for month in range(1, 13):
                    assert lookup(year, month) == get_investments_for_month(cur, year, month), (year, month)


def test_history_suggests_what_reading_every_row_suggested(ledger, conn):
    exact, similar = {}, {}
    for r in sorted((r for r in ledger if r["category"]), key=lambda r: (r["date"], r["id"])):
        exact[r["vendor"].lower()] = similar[suggestions.normalize_vendor(r["vendor"])] = r["category"]
    with db.pooled() as c:
        suggestions.suggest_from_history(c)
    with conn.cursor() as cur:
        cur.execute("SELECT t.vendor, s.category FROM category_suggestions s JOIN transactions t ON t.id = s.transaction_id")
        rows = cur.fetchall()
    assert rows
    for vendor, category in rows:
        assert category == exact.get(vendor.lower(), similar[suggestions.normalize_vendor(vendor)])


def test_the_pages_do_not_query_per_month_or_category(ledger, member, monkeypatch):
    """One query for each kind of data, however many months and categories."""
    from psycopg2.extras import RealDictCursor

    ran = []
    execute = RealDictCursor.execute
    monkeypatch.setattr(RealDictCursor, "execute", lambda self, *a: (ran.append(1), execute(self, *a))[1])
    when = date.today().replace(day=1) - relativedelta(months=1)
    for url, most in (("/spending/yeartodate", 3), ("/spending/yeartodate/realtivetoincome", 7),
                      ("/spending/past12months/relativetoincome", 8), ("/spending/yeartodate/fiftythirtytwenty", 5),
                      (f"/reports/monthly/{calendar.month_name[when.month]}/{when.year}", 30)):
        ran.clear()
        assert member.get(url).status_code == 200
        assert len(ran) <= most, f"{url}: {len(ran)} queries"


def test_rule_suggestions_do_not_slow_down_with_a_chains_stores(conn):
    """Each store of a chain once re-read all the chain's texts: 2,000 stores
    took over 20 seconds. Generous, so that a busy machine does not fail it."""
    rows = [(str(uuid.uuid4()), date(2026, 1, 1), 5, f"CORNER CAFE {i}", "coffee", 0) for i in range(2000)]
    with conn.cursor() as cur:
        execute_values(cur, "INSERT INTO transactions (id, date, amount, vendor, category, line_id) VALUES %s", rows)
    from psycopg2.extras import RealDictCursor

    with db.pooled() as c, c.cursor(cursor_factory=RealDictCursor) as cur:
        started = time.monotonic()
        found = category_rules.suggest_rules(cur)
    assert [(s["pattern"], s["category"], s["support"]) for s in found] == [("corner cafe", "coffee", 2000)]
    assert time.monotonic() - started < 5


def test_a_database_restart_does_not_fail_the_next_requests(member, conn):
    assert member.get("/budget").status_code == 200
    with conn.cursor() as cur:
        cur.execute("SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity"
                    " WHERE datname = current_database() AND pid <> pg_backend_pid()")
        assert cur.fetchone()[0] >= 4
    time.sleep(0.2)
    assert [member.get("/budget").status_code for _ in range(5)] == [200] * 5


def test_pandas_is_loaded_only_for_a_statement():
    """It is a third of the API's idle memory."""
    code = "import sys, main; sys.exit('pandas' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True).returncode == 0

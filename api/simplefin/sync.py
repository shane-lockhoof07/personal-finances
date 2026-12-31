"""Fetch posted card transactions from SimpleFIN into the ledger.

What is imported, per account:
- only accounts an admin enabled (mapped to a card, given a start date, and
  with the amount sign confirmed against a preview);
- only posted transactions: pending ones still change;
- only transactions dated on or after the account's `import_from`, so for
  each card the CSV history and SimpleFIN cover different days.

Requests are scarce: SimpleFIN expects at most 24 a day per Access URL and
can disable one that keeps going past that. One request returns every
account, so a daily sync is one request per connection (more only for a
first import reaching back further than MAX_RANGE_DAYS). Every request is
counted against DAILY_REQUEST_LIMIT first, previews and refreshes included.

Each run re-reads LOOKBACK_DAYS before the account's last good sync, because
a transaction can post days after it happened (dated by when it happened).
A sync is good for an account when the server returned it with no error for it
or its bank login: `last_synced_at` stays put while a login is broken, so the
first sync after the repair covers the whole outage. How far back a bank's
history goes varies; days it no longer returns are recorded as a gap in
`last_sync_result` (see missing_days).
Rows are de-duplicated on `transactions.external_id`, and an id a bank
re-issued is recognized by date, amount and vendor (see _reissued_match).
They get a line_id
past every existing row with the same (card_family, date, amount, vendor), so
the statement de-duplication key never merges two distinct purchases.
"""

from __future__ import annotations

import logging
import string
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from psycopg2.extras import Json, RealDictCursor

import config
from scripts.card_family import card_family
from security import crypto
from simplefin.client import MAX_RANGE_DAYS, SimpleFinClient, SimpleFinError

log = logging.getLogger("finances.simplefin")

LOOKBACK_DAYS = 10
# The furthest back a sync reaches after an outage: 9 requests at most, which
# fits in one day's allowance.
MAX_CATCH_UP_DAYS = 365
# Banks differ in how much history they hand over, and the server does not say.
# Past this many days, an outage counts as covered only if the answer shows it.
USUAL_HISTORY_DAYS = 90
# How long a gap stays on the page.
GAP_SHOWN_DAYS = 90
DAILY_REQUEST_LIMIT = 20
# Distinct from the migrations lock: one sync at a time (scheduled or manual).
LOCK_ID = 0x73696D706C6566  # "simplef"
EXTERNAL_PREFIX = "simplefin:"


class OverDailyLimit(RuntimeError):
    pass


def url_context(connection_id: int) -> str:
    return f"simplefin_connection:{connection_id}:access_url"


def access_url(row: dict) -> str:
    return crypto.decrypt(row["access_url_ciphertext"], context=url_context(row["id"]))


def today() -> date:
    return datetime.now(ZoneInfo(config.settings.timezone)).date()


def local_date(epoch) -> date:
    return datetime.fromtimestamp(int(epoch), ZoneInfo(config.settings.timezone)).date()


def clean_name(value) -> str | None:
    """An account or institution name fit to show: some banks send a
    character (often the "®") that arrives as U+FFFD replacement marks,
    which are dropped along with control characters and doubled spaces."""
    if value is None:
        return None
    text = "".join(ch for ch in str(value) if ch != "\ufffd" and (ch.isprintable() or ch == " "))
    return " ".join(text.split()) or None


def vendor_of(txn: dict) -> str:
    """The bank's own text when the server passes it on (`memo`), which is
    what statements show and what history suggestions know; then the
    cleaned-up description, then the payee. Normalized like the parsers."""
    for key in ("memo", "description", "payee"):
        raw = str(txn.get(key) or "").strip()
        if raw:
            return string.capwords(raw.replace("\t", " "))
    return ""


def txn_date(txn: dict) -> date | None:
    """When it happened (transacted_at), else when it posted."""
    for key in ("transacted_at", "posted"):
        try:
            if txn.get(key) and int(txn[key]) > 0:
                return local_date(txn[key])
        except (TypeError, ValueError):
            continue
    return None


def is_posted(txn: dict) -> bool:
    try:
        return not txn.get("pending") and int(txn.get("posted") or 0) > 0
    except (TypeError, ValueError):
        return False


def to_row(txn: dict, account: dict) -> dict | None:
    """A SimpleFIN transaction as a ledger row, or None when not imported."""
    if not is_posted(txn):
        return None
    when = txn_date(txn)
    try:
        amount = Decimal(str(txn["amount"]))
        tid = str(txn["id"])
    except (KeyError, InvalidOperation):
        when = None
    if when is None:
        log.warning("simplefin: skipping a malformed transaction on an account of connection %s",
                    account["connection_id"])
        return None
    if when < account["import_from"]:
        return None
    if account["invert_amount"]:
        amount = -amount
    return {
        "external_id": f"{EXTERNAL_PREFIX}{account['id']}:{tid}",
        "card_issuer": account["card_issuer"],
        "card_family": card_family(account["card_issuer"]),
        "date": when,
        "amount": amount.quantize(Decimal("0.01")),
        "vendor": vendor_of(txn),
    }


def account_prefix(account_id: str) -> str:
    return f"{EXTERNAL_PREFIX}{account_id}:"


def linked_cutovers(cur) -> dict[str, date]:
    """{card_family: first date SimpleFIN imports} for every family with an
    enabled account. Statement rows for a family on or after its date are
    left to SimpleFIN. Per family, not per card: statements cannot tell some
    variants of a family apart (see scripts/card_family)."""
    cur.execute("SELECT card_issuer, import_from FROM simplefin_accounts WHERE enabled")
    out: dict[str, date] = {}
    for row in cur.fetchall():
        issuer, start = (row["card_issuer"], row["import_from"]) if isinstance(row, dict) else row
        fam = card_family(issuer)
        if fam and start and (fam not in out or start < out[fam]):
            out[fam] = start
    return out


def _reissued_match(cur, account_id: str, row: dict, fetched: set[str], used: set[str],
                    covered_from: date | None) -> str | None:
    """An existing SimpleFIN row of this account that is this transaction
    under an older id: same date, amount and vendor, and its id is no longer
    among what the server returned for days it did return. Some banks re-issue
    ids for whole blocks of days (Capital One, September 2026)."""
    if covered_from is None or row["date"] < covered_from:
        return None
    prefix = account_prefix(account_id)
    cur.execute(
        """
        SELECT id, external_id FROM transactions
        WHERE left(external_id, %s) = %s AND date = %s AND amount = %s AND vendor = %s
        ORDER BY line_id, id
        """,
        (len(prefix), prefix, row["date"], row["amount"], row["vendor"]),
    )
    for tid, ext in cur.fetchall():
        if ext[len(prefix):] not in fetched and tid not in used:
            return tid
    return None


def import_rows(cur, rows: list[dict], *, account_id: str | None = None, fetched: set[str] | None = None,
                covered_from: date | None = None) -> dict:
    """Insert rows not already present (by external_id).

    With `account_id` and `fetched` (every transaction id the server returned
    for that account, pending included), a new id that matches a row whose
    old id the server no longer returns re-keys that row instead of adding a
    copy. Matches are one-to-one, so two real identical purchases both stay.
    Rows a person deleted as duplicates are not brought back.
    Returns {"inserted", "reissued"}.
    """
    result = {"inserted": 0, "reissued": 0}
    if not rows:
        return result
    ids = [r["external_id"] for r in rows]
    cur.execute("SELECT external_id FROM transactions WHERE external_id = ANY(%s)", (ids,))
    present = {r[0] for r in cur.fetchall()}
    cur.execute("SELECT external_id FROM simplefin_deleted WHERE external_id = ANY(%s)", (ids,))
    present |= {r[0] for r in cur.fetchall()}
    used: set[str] = set()
    # Oldest first, so line_ids follow the order the purchases happened.
    for r in sorted(rows, key=lambda r: (r["date"], r["external_id"])):
        if r["external_id"] in present:
            continue
        if account_id is not None and fetched is not None:
            old = _reissued_match(cur, account_id, r, fetched, used, covered_from)
            if old:
                cur.execute("UPDATE transactions SET external_id = %s WHERE id = %s", (r["external_id"], old))
                used.add(old)
                present.add(r["external_id"])
                result["reissued"] += 1
                continue
        cur.execute(
            """
            SELECT coalesce(max(line_id) + 1, 0) FROM transactions
            WHERE card_family = %s AND date = %s AND amount = %s AND vendor = %s
            """,
            (r["card_family"], r["date"], r["amount"], r["vendor"]),
        )
        line_id = cur.fetchone()[0]
        cur.execute(
            """
            INSERT INTO transactions
                (id, card_issuer, card_family, date, month, day, year, amount, vendor, category, line_id, external_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NULL, %s, %s)
            ON CONFLICT DO NOTHING
            RETURNING id
            """,
            (
                str(uuid.uuid4()), r["card_issuer"], r["card_family"], r["date"],
                r["date"].month, r["date"].day, r["date"].year, r["amount"], r["vendor"],
                line_id, r["external_id"],
            ),
        )
        if cur.fetchone():
            result["inserted"] += 1
            present.add(r["external_id"])
    return result


def last_good_day(account: dict) -> date | None:
    synced = account.get("last_synced_at")
    return synced.astimezone(ZoneInfo(config.settings.timezone)).date() if synced else None


def gaps_checked(account: dict) -> bool:
    """Whether `last_synced_at` can be relied on. Versions before this key was
    written moved it on while a bank login was broken, so an account without
    the key is read again from further back, once."""
    return bool((account.get("last_sync_result") or {}).get("gaps_checked"))


def window_start(account: dict, on: date | None = None) -> date:
    """The first date to request: import_from, or LOOKBACK_DAYS before the
    last good sync, whichever is later (never after today). After an outage,
    at most MAX_CATCH_UP_DAYS back."""
    on = on or today()
    start = account["import_from"]
    good = last_good_day(account)
    if good:
        oldest = on - timedelta(days=MAX_CATCH_UP_DAYS)
        since = max(oldest, good - timedelta(days=LOOKBACK_DAYS)) if gaps_checked(account) else oldest
        start = max(start, since)
    return min(start, on)


def account_problem(account: dict, body: dict) -> str | None:
    """Why this answer is not good data for the account: the code of an error
    about it or its bank login, "not_returned" when it is absent, or None.
    General errors (gen.*, such as a rate warning) do not concern one account,
    except gen.auth."""
    returned = next((a for a in body["accounts"]
                     if isinstance(a, dict) and str(a.get("id")) == account["id"]), None)
    conn_ids = {account.get("conn_id"), (returned or {}).get("conn_id")} - {None}
    for e in body.get("errlist") or []:
        if not isinstance(e, dict):
            continue
        code = str(e.get("code") or "")
        if e.get("account_id") is not None:
            applies = str(e["account_id"]) == account["id"]
        elif e.get("conn_id") is not None:
            # An account whose login is unknown may be behind this one.
            applies = not conn_ids or e["conn_id"] in conn_ids
        else:
            applies = code.startswith(("con.", "act.", "gen.auth"))
        if applies:
            return code or "error"
    return None if returned else "not_returned"


def missing_days(cur, account: dict, start: date, found: list[dict]) -> dict | None:
    """After an outage, the days the bank no longer returned, as {"from",
    "to"} (ISO dates), or None when the answer reaches back to the last good
    sync. Without a transaction that old to show it, the outage counts as
    covered unless the ledger has one the answer lacks, or it is longer than
    USUAL_HISTORY_DAYS."""
    good = last_good_day(account)
    if good is None or not gaps_checked(account):
        return None
    outage = (today() - good).days
    if outage <= LOOKBACK_DAYS:
        return None
    oldest = min((d for d in map(txn_date, found) if d), default=None)
    if oldest and oldest <= good:
        return None
    if outage <= USUAL_HISTORY_DAYS:
        prefix = account_prefix(account["id"])
        cur.execute(
            "SELECT EXISTS (SELECT 1 FROM transactions WHERE left(external_id, %s) = %s AND date BETWEEN %s AND %s)",
            (len(prefix), prefix, start, good),
        )
        if not cur.fetchone()[0]:
            return None
    return {"from": good.isoformat(), "to": (oldest or today()).isoformat()}


def known_gaps(account: dict) -> list[dict]:
    """Gaps found by earlier syncs that are still shown."""
    since = (today() - timedelta(days=GAP_SHOWN_DAYS)).isoformat()
    return [g for g in (account.get("last_sync_result") or {}).get("gaps") or [] if g["found_on"] >= since]


def chunks(start: date, end: date) -> list[tuple[date, date]]:
    """[start, end) in pieces of at most MAX_RANGE_DAYS, newest first, so an
    interrupted first import still has the recent days."""
    out = []
    hi = end
    while hi > start:
        lo = max(start, hi - timedelta(days=MAX_RANGE_DAYS))
        out.append((lo, hi))
        hi = lo
    return out


def take_request(conn, connection_id: int) -> None:
    """Count one request against today's allowance or raise OverDailyLimit.
    Commits at once, so a request is counted even if what follows fails."""
    day = today()
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE simplefin_connections
            SET request_count = CASE WHEN request_day = %s THEN request_count + 1 ELSE 1 END,
                request_day = %s
            WHERE id = %s AND (request_day IS DISTINCT FROM %s OR request_count < %s)
            RETURNING request_count
            """,
            (day, day, connection_id, day, DAILY_REQUEST_LIMIT),
        )
        ok = cur.fetchone() is not None
    conn.commit()
    if not ok:
        raise OverDailyLimit(f"{DAILY_REQUEST_LIMIT} requests to SimpleFIN today already")


def clean_errlist(body: dict) -> list[dict]:
    return [
        {k: e.get(k) for k in ("code", "msg", "conn_id", "account_id") if e.get(k) is not None}
        for e in (body.get("errlist") or []) if isinstance(e, dict)
    ]


def record_response(cur, connection_id: int, body: dict) -> None:
    """Store the errlist and refresh the accounts' names and balances (new
    accounts are added, not imported)."""
    errlist = clean_errlist(body)
    cur.execute(
        "UPDATE simplefin_connections SET last_errors = %s, status = 'active', updated_at = now() WHERE id = %s",
        (Json(errlist), connection_id),
    )
    orgs = {c.get("conn_id"): c.get("org_name") or c.get("name") for c in (body.get("connections") or [])
            if isinstance(c, dict)}
    for a in body.get("accounts") or []:
        if not isinstance(a, dict) or not a.get("id"):
            continue
        try:
            balance = Decimal(str(a["balance"])) if a.get("balance") is not None else None
        except InvalidOperation:
            balance = None
        bdate = datetime.fromtimestamp(int(a["balance-date"]), timezone.utc) if a.get("balance-date") else None
        org = orgs.get(a.get("conn_id")) or (a.get("org") or {}).get("name")
        cur.execute(
            """
            INSERT INTO simplefin_accounts (connection_id, id, conn_id, org_name, name, currency, balance, balance_date)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (connection_id, id) DO UPDATE SET
                conn_id = EXCLUDED.conn_id, org_name = coalesce(EXCLUDED.org_name, simplefin_accounts.org_name),
                name = EXCLUDED.name, currency = EXCLUDED.currency,
                balance = EXCLUDED.balance, balance_date = EXCLUDED.balance_date
            """,
            (connection_id, str(a["id"]), a.get("conn_id"), clean_name(org), clean_name(a.get("name")),
             a.get("currency"), balance, bdate),
        )


def mark_failure(conn, connection_id: int, exc: SimpleFinError) -> None:
    status = "revoked" if exc.revoked else "payment_required" if exc.payment_required else "active"
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE simplefin_connections SET status = %s, last_errors = %s, updated_at = now() WHERE id = %s",
            (status, Json([{"code": exc.code, "msg": str(exc)}]), connection_id),
        )
    conn.commit()


def fetch(conn, client: SimpleFinClient, connection_id: int, **kwargs) -> dict:
    """One counted request; records the errlist and balances it returns."""
    take_request(conn, connection_id)
    try:
        body = client.accounts(**kwargs)
    except SimpleFinError as exc:
        conn.rollback()
        mark_failure(conn, connection_id, exc)
        raise
    with conn.cursor() as cur:
        record_response(cur, connection_id, body)
    conn.commit()
    return body


def sync_connection(conn, row: dict, summary: dict, client_factory=SimpleFinClient) -> None:
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT * FROM simplefin_accounts WHERE connection_id = %s AND enabled ORDER BY id", (row["id"],)
        )
        accounts = cur.fetchall()
    conn.commit()
    if not accounts:
        return
    try:
        client = client_factory(access_url(row))
    except (crypto.CryptoUnavailable, crypto.DecryptionFailed) as exc:
        summary["errors"].append({"connection": row["id"], "error": type(exc).__name__})
        log.error("simplefin: cannot use connection %s: %s", row["id"], type(exc).__name__)
        return

    starts = {a["id"]: window_start(a) for a in accounts}
    end = today() + timedelta(days=1)
    txns: dict[str, list] = {a["id"]: [] for a in accounts}
    complete = True
    # Accounts the server had no good data for, and why.
    problems: dict[str, str] = {}
    errlist: list[dict] = []
    # Per account, the earliest day the server answered for: an id missing
    # from there on is one the server no longer returns (see _reissued_match).
    covered_from: dict[str, date] = {}
    with client:
        for lo, hi in chunks(min(starts.values()), end):
            # Older days only for the accounts that need them. A broken login
            # is found in the newest piece and costs no further requests.
            wanted = [a for a in accounts if a["id"] not in problems and starts[a["id"]] < hi]
            if not wanted:
                continue
            lo = max(lo, min(starts[a["id"]] for a in wanted))
            try:
                body = fetch(conn, client, row["id"], start=lo, end=hi, account_ids=[a["id"] for a in wanted])
            except OverDailyLimit:
                summary["errors"].append({"connection": row["id"], "error": "daily_limit"})
                complete = False
                break
            except SimpleFinError as exc:
                summary["errors"].append({"connection": row["id"], "error": exc.code})
                log.warning("simplefin: connection %s: %s", row["id"], exc.code)
                return
            for a in wanted:
                covered_from[a["id"]] = lo
                problem = account_problem(a, body)
                if problem:
                    problems[a["id"]] = problem
            for a in body["accounts"]:
                if isinstance(a, dict) and str(a.get("id")) in txns:
                    txns[str(a["id"])].extend(a.get("transactions") or [])
            for e in clean_errlist(body):
                if e not in errlist:
                    errlist.append(e)
                    summary["warnings"].append({"connection": row["id"], **{k: e.get(k) for k in ("code", "msg")}})
    if errlist:
        # Each answer replaced the stored list; a later one may not have
        # covered the account an earlier one complained about.
        with conn.cursor() as cur:
            cur.execute("UPDATE simplefin_connections SET last_errors = %s WHERE id = %s", (Json(errlist), row["id"]))
        conn.commit()

    for acct in accounts:
        found = txns[acct["id"]]
        rows = [r for r in (to_row(t, acct) for t in found) if r]
        fetched_ids = {str(t.get("id")) for t in found if t.get("id") is not None}
        try:
            with conn.cursor() as cur:
                counts = import_rows(cur, rows, account_id=acct["id"], fetched=fetched_ids,
                                     covered_from=covered_from.get(acct["id"]))
                inserted = counts["inserted"]
                result = {
                    "fetched": len(found), "posted": len(rows), "inserted": inserted,
                    "reissued": counts["reissued"],
                    "pending_skipped": sum(1 for t in found if not is_posted(t)),
                    "complete": complete,
                }
                # Without good data for the whole window, the next sync must
                # start from the same day again.
                problem = problems.get(acct["id"])
                good = complete and not problem
                synced_at = datetime.now(timezone.utc) if good else acct["last_synced_at"]
                result["gaps_checked"] = good or gaps_checked(acct)
                if problem:
                    result["problem"] = problem
                    log.warning("simplefin: no good data for an account of connection %s (%s); "
                                "its last good sync stays %s", row["id"], problem, last_good_day(acct))
                gaps = known_gaps(acct)
                gap = missing_days(cur, acct, starts[acct["id"]], found) if good else None
                if gap:
                    gaps.append({**gap, "found_on": today().isoformat()})
                    log.warning("simplefin: an account of connection %s has a gap: the bank no longer returns "
                                "%s to %s", row["id"], gap["from"], gap["to"])
                if gaps:
                    result["gaps"] = gaps
                cur.execute(
                    "UPDATE simplefin_accounts SET last_synced_at = %s, last_sync_result = %s "
                    "WHERE connection_id = %s AND id = %s",
                    (synced_at, Json(result), row["id"], acct["id"]),
                )
            conn.commit()
            summary["inserted"] += inserted
            summary["accounts"].append({"connection": row["id"], "account": acct["id"], **result})
        except Exception:
            conn.rollback()
            summary["errors"].append({"connection": row["id"], "account": acct["id"], "error": "internal"})
            log.exception("simplefin: importing an account of connection %s failed", row["id"])


def sync_all(conn, *, client_factory=SimpleFinClient) -> dict:
    """Sync every active connection's enabled accounts. Returns
    {"inserted", "accounts", "errors", "warnings", "skipped"}."""
    summary: dict = {"inserted": 0, "accounts": [], "errors": [], "warnings": [], "skipped": None}
    with conn.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_ID,))
        got_lock = cur.fetchone()[0]
    conn.commit()
    if not got_lock:
        summary["skipped"] = "already_running"
        return summary
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM simplefin_connections WHERE status = 'active' ORDER BY id")
            rows = cur.fetchall()
        conn.commit()
        for row in rows:
            sync_connection(conn, row, summary, client_factory)
    finally:
        conn.rollback()  # a failed statement would otherwise block the unlock
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(%s)", (LOCK_ID,))
        conn.commit()
    return summary


def run_scheduled(conn) -> dict:
    """The daily job: sync, then category rules and history suggestions for
    what arrived. The model tier is left to the overnight pass, which has its
    own budget."""
    summary = sync_all(conn)
    if summary["inserted"]:
        import category_rules
        from ai import suggestions

        try:
            category_rules.apply_to_uncategorized(conn)
        except Exception:
            conn.rollback()
            log.exception("simplefin: category rules after sync failed")
        try:
            suggestions.suggest_from_history(conn)
        except Exception:
            log.exception("simplefin: suggestions after sync failed")
    return summary

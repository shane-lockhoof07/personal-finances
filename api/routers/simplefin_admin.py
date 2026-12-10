"""Linked card accounts through SimpleFIN (admin).

Flow, as Settings > Linked accounts drives it:
1. The person signs in to their banks on the SimpleFIN Bridge site and
   creates a setup token there.
2. POST /admin/simplefin/connections claims the token (it works once) and
   stores the Access URL encrypted, then lists the accounts it can read.
3. For each card account: preview recent transactions, then map it to one of
   the app's cards, choose the first date to import, confirm the sign, enable.
4. The daily job (scheduler) or "Sync now" imports posted transactions.

Requests to SimpleFIN are counted (see simplefin.sync.DAILY_REQUEST_LIMIT);
previews and refreshes use the same allowance as the sync.
"""

from __future__ import annotations

import logging
import os
from datetime import date, timedelta

import yaml
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field

import config
from scripts.card_family import card_family
from scripts.db import get_db_connection
from security import audit, crypto
from security.deps import ADMIN, current_user
from simplefin import client as sf_client
from simplefin import sync as sf_sync

log = logging.getLogger("finances.simplefin")
router = APIRouter()

PREVIEW_DAYS = 30
PREVIEW_ROWS = 15


class ConnectionIn(BaseModel):
    setup_token: str = Field(min_length=20, max_length=2000)
    label: str | None = Field(default=None, max_length=80)


class PairIn(BaseModel):
    a: str = Field(min_length=1, max_length=64)
    b: str = Field(min_length=1, max_length=64)


class AccountIn(BaseModel):
    connection_id: int
    account_id: str = Field(min_length=1, max_length=200)
    card_issuer: str | None = Field(default=None, max_length=64)
    import_from: str | None = None
    invert_amount: bool = True
    enabled: bool = False
    # Move every other enabled card of the same family to this first date too
    # (they must share one; see save_account).
    apply_to_family: bool = False


def _make_client(url: str) -> sf_client.SimpleFinClient:
    """Indirection so tests can swap in a client with a mock transport."""
    return sf_client.SimpleFinClient(url)


def _claim(token: str) -> str:
    """Indirection so tests can swap in a mock transport."""
    return sf_client.claim(token)


def _no_demo() -> None:
    if config.settings.demo:
        raise HTTPException(403, detail="Linked accounts are disabled in the demo")


def card_options(cur) -> list[str]:
    """The app's cards: every parser card_name plus any card already in the
    ledger, so a linked account can feed the same card as its statements."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "parser_config.yaml")
    names: set[str] = set()
    try:
        with open(path, encoding="utf-8") as f:
            for p in (yaml.safe_load(f) or {}).get("parsers", {}).values():
                if isinstance(p, dict) and p.get("card_name") and p["card_name"].lower() != "generic":
                    names.add(p["card_name"])
    except OSError:
        log.warning("simplefin: parser_config.yaml not readable; offering ledger cards only")
    cur.execute("SELECT DISTINCT card_issuer AS c FROM transactions WHERE card_issuer IS NOT NULL AND card_issuer <> ''")
    names.update(r["c"] if isinstance(r, dict) else r[0] for r in cur.fetchall())
    return sorted(names, key=str.lower)


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, sf_sync.OverDailyLimit):
        return HTTPException(429, detail=f"{exc}; try again tomorrow")
    if isinstance(exc, sf_client.SimpleFinError):
        if exc.status == 0:
            return HTTPException(502, detail=f"Could not reach SimpleFIN ({exc.code})")
        if exc.revoked:
            return HTTPException(409, detail="SimpleFIN refused this connection: create a new setup token")
        if exc.payment_required:
            return HTTPException(409, detail="The SimpleFIN subscription needs renewing")
        return HTTPException(502, detail=f"SimpleFIN refused the request ({exc.code})")
    raise exc


def latest_statement_date(cur, family: str) -> date | None:
    """The newest transaction a CSV statement brought in for a card family."""
    cur.execute(
        "SELECT max(date) AS latest FROM transactions WHERE external_id IS NULL AND card_family = %s",
        (family,),
    )
    row = cur.fetchone()
    return (row["latest"] if isinstance(row, dict) else row[0]) if row else None


# Likely duplicates, newest first:
# - statement_and_simplefin: a CSV row and a SimpleFIN row on the same card
#   family with the same amount within 3 days (their vendor text differs);
# - simplefin_twice: two SimpleFIN rows with the same family, date, amount and
#   vendor (two real identical purchases look the same: dismiss those).
DUPLICATES_SQL = """
WITH pairs AS (
    SELECT 'statement_and_simplefin' AS kind, c.id AS a, s.id AS b
    FROM transactions s
    JOIN transactions c
      ON c.card_family = s.card_family AND c.amount = s.amount
     AND c.date BETWEEN s.date - 3 AND s.date + 3 AND c.external_id IS NULL
    WHERE s.external_id LIKE 'simplefin:%%'
    UNION ALL
    SELECT 'simplefin_twice', s1.id, s2.id
    FROM transactions s1
    JOIN transactions s2
      ON s2.card_family = s1.card_family AND s2.date = s1.date AND s2.amount = s1.amount
     AND s2.vendor = s1.vendor AND s1.id < s2.id
    WHERE s1.external_id LIKE 'simplefin:%%' AND s2.external_id LIKE 'simplefin:%%'
)
SELECT p.kind,
       ta.id AS a_id, ta.date AS a_date, ta.vendor AS a_vendor, ta.amount AS a_amount,
       ta.card_issuer AS a_card, ta.category AS a_category, ta.external_id AS a_external,
       tb.id AS b_id, tb.date AS b_date, tb.vendor AS b_vendor, tb.amount AS b_amount,
       tb.card_issuer AS b_card, tb.category AS b_category, tb.external_id AS b_external
FROM pairs p
JOIN transactions ta ON ta.id = p.a
JOIN transactions tb ON tb.id = p.b
WHERE NOT EXISTS (
    SELECT 1 FROM duplicate_dismissals d WHERE d.a = least(p.a, p.b) AND d.b = greatest(p.a, p.b)
)
AND (%(only)s::text IS NULL OR %(only)s IN (p.a, p.b))
AND (%(other)s::text IS NULL OR %(other)s IN (p.a, p.b))
ORDER BY greatest(ta.date, tb.date) DESC, p.a, p.b
LIMIT 300
"""


def duplicate_pairs(cur, only: str | None = None, other: str | None = None) -> list[dict]:
    cur.execute(DUPLICATES_SQL, {"only": only, "other": other})
    out = []
    for r in cur.fetchall():
        side = lambda k: {  # noqa: E731
            "id": r[f"{k}_id"], "date": r[f"{k}_date"], "vendor": r[f"{k}_vendor"],
            "amount": float(r[f"{k}_amount"]), "card": r[f"{k}_card"], "category": r[f"{k}_category"],
            "source": "simplefin" if r[f"{k}_external"] else "statement",
        }
        out.append({"kind": r["kind"], "a": side("a"), "b": side("b")})
    return out


def _connection(cur, connection_id: int) -> dict:
    cur.execute("SELECT * FROM simplefin_connections WHERE id = %s", (connection_id,))
    row = cur.fetchone()
    if not row:
        raise HTTPException(404, detail="No such connection")
    return row


@router.get("/admin/simplefin", dependencies=[ADMIN])
def simplefin_settings(conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT id, label, server, status, last_errors, request_day, request_count, created_at "
            "FROM simplefin_connections ORDER BY id"
        )
        connections = cur.fetchall()
        cur.execute("SELECT * FROM simplefin_accounts ORDER BY connection_id, org_name, name")
        accounts = cur.fetchall()
        cur.execute(
            "SELECT card_family, max(date) AS latest FROM transactions "
            "WHERE external_id IS NULL GROUP BY card_family"
        )
        latest_csv = {r["card_family"]: r["latest"] for r in cur.fetchall()}
        cards = card_options(cur)
        linked = sf_sync.linked_cutovers(cur)
    day = sf_sync.today()
    by_connection: dict[int, list] = {}
    for a in accounts:
        fam = card_family(a["card_issuer"]) if a["card_issuer"] else None
        by_connection.setdefault(a["connection_id"], []).append({
            "id": a["id"],
            "conn_id": a["conn_id"],
            "org_name": a["org_name"],
            "name": a["name"],
            "currency": a["currency"],
            "balance": float(a["balance"]) if a["balance"] is not None else None,
            "card_issuer": a["card_issuer"],
            "import_from": a["import_from"],
            "invert_amount": a["invert_amount"],
            "enabled": a["enabled"],
            "last_synced_at": a["last_synced_at"],
            "last_sync_result": a["last_sync_result"],
            "latest_statement_date": latest_csv.get(fam) if fam else None,
        })
    out = []
    for c in connections:
        used = c["request_count"] if c["request_day"] == day else 0
        out.append({
            "id": c["id"], "label": c["label"], "server": c["server"], "status": c["status"],
            "last_errors": c["last_errors"], "created_at": c["created_at"],
            "requests_left_today": max(0, sf_sync.DAILY_REQUEST_LIMIT - used),
            "accounts": by_connection.get(c["id"], []),
        })
    return {
        "demo": config.settings.demo,
        "tokens_storable": crypto.available(),
        "sync_hour": config.settings.simplefin_sync_hour,
        "sync_minute": config.settings.simplefin_sync_minute,
        "timezone": config.settings.timezone,
        # What a cleared override falls back to (the deployment's settings).
        "defaults": {
            "timezone": config.settings.deploy_timezone,
            "sync_hour": config.settings.deploy_sync_hour,
            "sync_minute": config.settings.deploy_sync_minute,
        },
        "daily_request_limit": sf_sync.DAILY_REQUEST_LIMIT,
        "cards": cards,
        # For the page: which family each card is in, where each family's
        # statements end, and from when SimpleFIN owns each linked family.
        "card_families": {c: card_family(c) for c in cards},
        "latest_statement_dates": latest_csv,
        "linked_cutovers": linked,
        "connections": out,
    }


@router.post("/admin/simplefin/connections", dependencies=[ADMIN], status_code=201)
def add_connection(data: ConnectionIn, request: Request, user: dict = Depends(current_user),
                   conn=Depends(get_db_connection)):
    """Claim a setup token and store the Access URL it yields."""
    _no_demo()
    # A token can be claimed once: make sure the result can be stored first.
    if not crypto.available():
        raise HTTPException(503, detail="FIN_MASTER_KEYS is not set, so the connection cannot be stored")
    try:
        url = _claim(data.setup_token)
    except sf_client.InvalidToken as exc:
        raise HTTPException(400, detail=str(exc))
    except sf_client.SimpleFinError as exc:
        if exc.code == "claim_refused":
            raise HTTPException(400, detail="That setup token was already used or does not exist; create a new one")
        raise _error(exc)
    server = sf_client.split_access_url(url)[0]
    with conn.cursor() as cur:
        # Placeholder ciphertext first: the real one is bound to the row id.
        cur.execute(
            "INSERT INTO simplefin_connections (label, server, access_url_ciphertext, created_by) "
            "VALUES (%s, %s, '', %s) RETURNING id",
            ((data.label or "").strip() or "SimpleFIN", server, user["id"]),
        )
        cid = cur.fetchone()[0]
        cur.execute(
            "UPDATE simplefin_connections SET access_url_ciphertext = %s WHERE id = %s",
            (crypto.encrypt(url, context=sf_sync.url_context(cid)), cid),
        )
        audit.record(cur, "simplefin.connection_added", request=request, actor_id=user["id"],
                     target_type="simplefin_connection", target_id=cid, detail={"server": server})
    conn.commit()
    # List the accounts now; the connection is kept even if this fails.
    accounts, error = 0, None
    try:
        with _make_client(url) as client:
            body = sf_sync.fetch(conn, client, cid, balances_only=True)
        accounts = len(body["accounts"])
    except (sf_sync.OverDailyLimit, sf_client.SimpleFinError) as exc:
        error = _error(exc).detail
    return {"id": cid, "server": server, "accounts": accounts, "error": error}


@router.post("/admin/simplefin/connections/{connection_id}/refresh", dependencies=[ADMIN])
def refresh_connection(connection_id: int, conn=Depends(get_db_connection)):
    """Re-read the account list and balances (one request). Also how a
    connection marked payment_required comes back once renewed."""
    _no_demo()
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        row = _connection(cur, connection_id)
    conn.commit()
    try:
        with _make_client(sf_sync.access_url(row)) as client:
            body = sf_sync.fetch(conn, client, connection_id, balances_only=True)
    except (sf_sync.OverDailyLimit, sf_client.SimpleFinError) as exc:
        raise _error(exc)
    return {"id": connection_id, "accounts": len(body["accounts"]), "errlist": body.get("errlist") or []}


@router.delete("/admin/simplefin/connections/{connection_id}", dependencies=[ADMIN])
def delete_connection(connection_id: int, request: Request, user: dict = Depends(current_user),
                      conn=Depends(get_db_connection)):
    """Forget a connection here. Transactions already imported stay. The
    Access URL stays valid until revoked on the SimpleFIN Bridge site."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        row = _connection(cur, connection_id)
        cur.execute("DELETE FROM simplefin_connections WHERE id = %s", (connection_id,))
        audit.record(cur, "simplefin.connection_deleted", request=request, actor_id=user["id"],
                     target_type="simplefin_connection", target_id=connection_id,
                     detail={"server": row["server"]})
    conn.commit()
    return {"deleted": connection_id}


@router.get("/admin/simplefin/connections/{connection_id}/preview", dependencies=[ADMIN])
def preview_account(connection_id: int, account: str = Query(min_length=1, max_length=200),
                    conn=Depends(get_db_connection)):
    """Recent transactions as SimpleFIN reports them, to confirm the sign and
    the vendor text before enabling the import. Nothing is stored but the
    balances. Costs one of the day's requests."""
    _no_demo()
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        row = _connection(cur, connection_id)
        cur.execute("SELECT 1 FROM simplefin_accounts WHERE connection_id = %s AND id = %s", (connection_id, account))
        if not cur.fetchone():
            raise HTTPException(404, detail="No such account")
    conn.commit()
    end = sf_sync.today() + timedelta(days=1)
    try:
        with _make_client(sf_sync.access_url(row)) as client:
            body = sf_sync.fetch(conn, client, connection_id, start=end - timedelta(days=PREVIEW_DAYS + 1),
                                 end=end, account_ids=[account])
    except (sf_sync.OverDailyLimit, sf_client.SimpleFinError) as exc:
        raise _error(exc)
    txns = next((a.get("transactions") or [] for a in body["accounts"] if str(a.get("id")) == account), [])
    txns = sorted(txns, key=lambda t: int(t.get("transacted_at") or t.get("posted") or 0), reverse=True)
    return {
        "account": account,
        "transactions": [
            {
                "date": d.isoformat() if (d := sf_sync.txn_date(t)) else None,
                "description": t.get("description"),
                "memo": t.get("memo"),
                "vendor": sf_sync.vendor_of(t),
                "amount": t.get("amount"),
                "posted": sf_sync.is_posted(t),
            }
            for t in txns[:PREVIEW_ROWS]
        ],
    }


@router.put("/admin/simplefin/accounts", dependencies=[ADMIN])
def save_account(data: AccountIn, request: Request, user: dict = Depends(current_user),
                 conn=Depends(get_db_connection)):
    try:
        import_from = date.fromisoformat(data.import_from) if data.import_from else None
    except ValueError:
        raise HTTPException(400, detail="The first date must be YYYY-MM-DD")
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT 1 FROM simplefin_accounts WHERE connection_id = %s AND id = %s",
                    (data.connection_id, data.account_id))
        if not cur.fetchone():
            raise HTTPException(404, detail="No such account")
        if data.card_issuer and data.card_issuer not in card_options(cur):
            raise HTTPException(400, detail="Unknown card")
    if data.enabled and not (data.card_issuer and import_from):
        raise HTTPException(400, detail="Choose a card and a first date before enabling the import")
    if data.enabled:
        # SimpleFIN must start after the card's statements end, or the days in
        # between would be imported twice (the two never match row for row).
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            latest = latest_statement_date(cur, card_family(data.card_issuer))
        if latest and import_from <= latest:
            raise HTTPException(
                400,
                detail=f"Statements for this card already reach {latest.isoformat()}; start on "
                       f"{(latest + timedelta(days=1)).isoformat()} or later so they do not overlap",
            )
    # Cards of one family share one first date. Statement uploads skip a
    # family's rows from its earliest SimpleFIN date (statements cannot tell
    # the family's cards apart), so a card starting later would lose the days
    # in between: neither source would bring them in.
    siblings = []
    if data.enabled:
        family = card_family(data.card_issuer)
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT connection_id, id, name, card_issuer, import_from FROM simplefin_accounts "
                "WHERE enabled AND NOT (connection_id = %s AND id = %s)",
                (data.connection_id, data.account_id),
            )
            siblings = [r for r in cur.fetchall() if card_family(r["card_issuer"]) == family]
        differing = [s for s in siblings if s["import_from"] != import_from]
        if differing and not data.apply_to_family:
            others = ", ".join(sorted({s["card_issuer"] for s in differing}))
            raise HTTPException(
                409,
                detail=f"{others} already imports from {differing[0]['import_from'].isoformat()}. Cards of one "
                       f"family share a first date: use that date, or move them all to "
                       f"{import_from.isoformat()}.",
            )
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE simplefin_accounts
            SET card_issuer = %s, import_from = %s, invert_amount = %s, enabled = %s,
                -- An earlier first date needs those days fetched: forget the
                -- sync position so the next sync starts from import_from.
                last_synced_at = CASE WHEN %s::date < import_from THEN NULL ELSE last_synced_at END
            WHERE connection_id = %s AND id = %s
            """,
            (data.card_issuer or None, import_from, data.invert_amount, data.enabled, import_from,
             data.connection_id, data.account_id),
        )
        moved = []
        if data.apply_to_family:
            for sib in siblings:
                if sib["import_from"] == import_from:
                    continue
                cur.execute(
                    """
                    UPDATE simplefin_accounts
                    SET import_from = %s,
                        last_synced_at = CASE WHEN %s::date < import_from THEN NULL ELSE last_synced_at END
                    WHERE connection_id = %s AND id = %s
                    """,
                    (import_from, import_from, sib["connection_id"], sib["id"]),
                )
                moved.append(sib["card_issuer"])
        audit.record(cur, "simplefin.account_saved", request=request, actor_id=user["id"],
                     target_type="simplefin_account", target_id=f"{data.connection_id}:{data.account_id}",
                     detail={"card": data.card_issuer, "import_from": data.import_from,
                             "invert_amount": data.invert_amount, "enabled": data.enabled,
                             "family_moved": moved})
    conn.commit()
    return {"saved": True, "family_moved": moved}


@router.post("/admin/simplefin/sync", dependencies=[ADMIN])
def sync_now(user: dict = Depends(current_user), conn=Depends(get_db_connection)):
    """Run the daily fetch now; new rows get suggestions like an upload's."""
    _no_demo()
    summary = sf_sync.sync_all(conn, client_factory=_make_client)
    if summary["inserted"]:
        from ai import suggestions

        try:
            summary["suggestions"] = suggestions.suggest_new(conn, user["id"])
        except Exception:
            log.exception("simplefin: suggestions after sync failed")
    return summary


@router.get("/admin/simplefin/duplicates", dependencies=[ADMIN])
def list_duplicates(conn=Depends(get_db_connection)):
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        return {"pairs": duplicate_pairs(cur)}


@router.delete("/admin/simplefin/duplicates/{transaction_id}", dependencies=[ADMIN])
def delete_duplicate(transaction_id: str, request: Request, user: dict = Depends(current_user),
                     conn=Depends(get_db_connection)):
    """Delete one side of a listed pair (only a row that is in one). A
    SimpleFIN row is remembered, so the next sync does not bring it back."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        if not duplicate_pairs(cur, only=transaction_id):
            raise HTTPException(404, detail="That transaction is not in a listed pair")
        cur.execute("SELECT date, amount, vendor, card_issuer, external_id FROM transactions WHERE id = %s",
                    (transaction_id,))
        row = cur.fetchone()
        if row["external_id"]:
            cur.execute(
                "INSERT INTO simplefin_deleted (external_id, deleted_by) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                (row["external_id"], user["id"]),
            )
        cur.execute("DELETE FROM transactions WHERE id = %s", (transaction_id,))
        audit.record(cur, "simplefin.duplicate_deleted", request=request, actor_id=user["id"],
                     target_type="transaction", target_id=transaction_id,
                     detail={"date": row["date"].isoformat(), "amount": float(row["amount"]),
                             "vendor": row["vendor"], "card": row["card_issuer"],
                             "source": "simplefin" if row["external_id"] else "statement"})
    conn.commit()
    return {"deleted": transaction_id}


@router.post("/admin/simplefin/duplicates/dismiss", dependencies=[ADMIN])
def dismiss_duplicate(data: PairIn, request: Request, user: dict = Depends(current_user),
                      conn=Depends(get_db_connection)):
    """Mark a listed pair as two real transactions."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        if not duplicate_pairs(cur, only=data.a, other=data.b) or data.a == data.b:
            raise HTTPException(404, detail="Those two are not a listed pair")
        a, b = sorted((data.a, data.b))
        cur.execute("INSERT INTO duplicate_dismissals (a, b) VALUES (%s, %s) ON CONFLICT DO NOTHING", (a, b))
        audit.record(cur, "simplefin.duplicate_dismissed", request=request, actor_id=user["id"],
                     target_type="transaction", target_id=a, detail={"other": b})
    conn.commit()
    return {"dismissed": [a, b]}

"""Transactions: categorize, import statements, fix misformatted rows."""

from __future__ import annotations

import logging
import os
import re
import string
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

import config
from ai import suggestions
from scripts.db import get_db_connection
from security import audit
from security.deps import MEMBER, VIEWER, current_user

log = logging.getLogger("finances.transactions")
router = APIRouter()

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # matches the web nginx client_max_body_size
ALLOWED_UPLOAD_EXTENSIONS = (".csv", ".txt")
# Canonical card types the dropdown may send; anything else is ignored and the
# card is detected from the file's content.
VALID_CARD_TYPES = {
    "discover", "amex_blue", "amex_delta", "capone_venture", "capone_venture_x",
    "citi_custom", "citi_double", "wells_fargo", "bilt",
}
COLUMNS = "id, card_issuer, card_family, date, month, day, year, amount, vendor, category, line_id, category_rule_id"


def _statement_parser():
    """(card_detector, transaction_parser), imported on first use: they bring
    in pandas, about 50 MB that an API nobody uploads to need not hold. The
    first import takes a second or so, so keep it off the event loop."""
    from scripts import card_detector
    from scripts import transaction_parser_v2 as transaction_parser

    return card_detector, transaction_parser


class CategoryUpdate(BaseModel):
    id: str = Field(max_length=64)
    category: str = Field(min_length=1, max_length=80)

    model_config = {"extra": "ignore"}


@router.get("/transactions/uncategorized", dependencies=[VIEWER])
def get_uncategorized_transactions(conn=Depends(get_db_connection)):
    """Uncategorized and misformatted rows, with any suggestions for each.

    Reading never parses: statements are parsed when uploaded, or by
    POST /transactions/scan.
    """
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            f"SELECT {COLUMNS} FROM transactions WHERE category = '' OR category IS NULL ORDER BY date DESC"
        )
        uncategorized = cur.fetchall()
        cur.execute("SELECT id, data FROM misformatted_transactions ORDER BY id")
        misformatted = [row["data"] for row in cur.fetchall()]
        by_id = suggestions.for_transactions(cur, [t["id"] for t in uncategorized])
    for t in uncategorized:
        t["suggestions"] = by_id.get(t["id"], {})
    return {"transactions": uncategorized, "misformatted_transactions": misformatted}


@router.get("/transactions", dependencies=[VIEWER])
def get_all_transactions(conn=Depends(get_db_connection)):
    """The whole ledger, newest first.

    Returned as a finished response with plain JSON types from SQL: FastAPI's
    encoder walks every value of every row in Python, on the event loop, and
    holds up every other request while it does.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, card_issuer, card_family, to_char(date, 'YYYY-MM-DD') AS date, month, day, year,
                   amount::float8 AS amount, vendor, category, line_id, category_rule_id
            FROM transactions ORDER BY transactions.date DESC
            """
        )
        names = [c.name for c in cur.description]
        return JSONResponse({"transactions": [dict(zip(names, row)) for row in cur]})


@router.post("/transactions", dependencies=[MEMBER])
def update_transaction_category(
    data: CategoryUpdate, user: dict = Depends(current_user), conn=Depends(get_db_connection)
):
    category = data.category.strip()
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT category, category_rule_id FROM transactions WHERE id = %s FOR UPDATE", (data.id,))
        before = cur.fetchone()
        if before is None:
            raise HTTPException(status_code=404, detail="Transaction not found")
        if before["category_rule_id"] is not None and before["category"] != category:
            # A person overrode a rule: count it against the rule, and the
            # category is now theirs.
            cur.execute("UPDATE category_rules SET times_corrected = times_corrected + 1 WHERE id = %s",
                        (before["category_rule_id"],))
            cur.execute("UPDATE transactions SET category = %s, category_rule_id = NULL WHERE id = %s",
                        (category, data.id))
        else:
            cur.execute("UPDATE transactions SET category = %s WHERE id = %s", (category, data.id))
        suggestions.record_label(cur, data.id, category, user["id"])
        conn.commit()
    return {"status": "success", "message": "Transaction category updated"}


@router.post("/transactions/add", dependencies=[MEMBER])
def add_transaction(data: dict, conn=Depends(get_db_connection)):
    """Turn a misformatted row into a transaction the person typed in."""
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if "reference_data" not in data or "index" not in data:
                raise ValueError("missing reference")
            cur.execute("SELECT data FROM misformatted_transactions WHERE id = %s", (data["index"],))
            row = cur.fetchone()
            if row is None or row["data"] != data["reference_data"]:
                raise HTTPException(status_code=417, detail="Reference data does not match misformatted transaction")
            cur.execute("DELETE FROM misformatted_transactions WHERE id = %s", (data["index"],))
            day, month, year = data["date"].split("-")
            date_obj = datetime(int(year), int(month), int(day))
            cur.execute(
                """
                INSERT INTO transactions (id, card_issuer, date, month, day, year, amount, vendor, category, line_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    str(uuid.uuid4()), "misformatted", date_obj, int(month), int(day), int(year),
                    float(data["amount"]), string.capwords(str(data["vendor"])[:200]), str(data["category"])[:80], -1,
                ),
            )
            conn.commit()
            cur.execute("SELECT id, data FROM misformatted_transactions ORDER BY id")
            return [r["data"] for r in cur.fetchall()]
    except HTTPException:
        raise
    except Exception:
        log.exception("add transaction failed")
        raise HTTPException(status_code=417, detail="Failed to add transaction")


def _counts(conn) -> tuple[int, int]:
    # End any open transaction first so the counts see rows the parser's own
    # connection committed.
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute("SELECT (SELECT count(*) FROM transactions), (SELECT count(*) FROM misformatted_transactions)")
        return cur.fetchone()


def _after_import(conn, user_id: int) -> None:
    """Suggest categories for what just arrived. Never fails the import."""
    try:
        suggestions.suggest_new(conn, user_id)
    except Exception:
        log.exception("suggestions after import failed")


@router.post("/transactions/upload", dependencies=[MEMBER])
async def upload_transactions(
    request: Request,
    file: UploadFile = File(...),
    card: str | None = Form(None),
    user: dict = Depends(current_user),
    conn=Depends(get_db_connection),
):
    """Save one statement under its card's canonical name, then parse it."""
    filename = file.filename or "upload.csv"
    if not filename.lower().endswith(ALLOWED_UPLOAD_EXTENSIONS):
        raise HTTPException(status_code=422, detail="Only .csv or .txt files are supported.")
    contents = await file.read(MAX_UPLOAD_BYTES + 1)
    if not contents:
        raise HTTPException(status_code=422, detail="The uploaded file is empty.")
    if len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File too large (max 10 MB).")
    if b"\x00" in contents[:4096]:
        raise HTTPException(status_code=422, detail="That does not look like a CSV file.")

    card_detector, transaction_parser = await run_in_threadpool(_statement_parser)
    card_type = card if card in VALID_CARD_TYPES else None
    if card_type is None:
        card_type = card_detector.detect_card_family(contents)
    if card_type:
        target = card_detector.canonical_filename(card_type)
    else:
        stem = re.sub(r"[^A-Za-z0-9_-]", "_", os.path.splitext(os.path.basename(filename))[0])[:60] or "upload"
        target = f"generic_{stem}.csv"

    directory = config.settings.imports_dir
    try:
        os.makedirs(directory, exist_ok=True)
        final_path = os.path.join(directory, target)
        tmp_path = os.path.join(directory, f".{target}.part")
        with open(tmp_path, "wb") as f:
            f.write(contents)
        os.replace(tmp_path, final_path)
    except OSError:
        log.exception("saving upload failed")
        raise HTTPException(status_code=500, detail="Failed to save the uploaded file")

    pre_count, pre_mis = await run_in_threadpool(_counts, conn)
    overrides = {target: card} if card in VALID_CARD_TYPES else None
    # force: an explicit upload means "parse this now"; the unique index already
    # prevents duplicate rows.
    totals = await run_in_threadpool(
        transaction_parser.parse_transactions, card_overrides=overrides, force=True, only={target}
    ) or {}
    post_count, post_mis = await run_in_threadpool(_counts, conn)
    added, misformatted = post_count - pre_count, post_mis - pre_mis

    with conn.cursor() as cur:
        audit.record(cur, "transactions.uploaded", request=request, actor_id=user["id"],
                     detail={"card": card_type, "added": added, "misformatted": misformatted})
        conn.commit()
    if added:
        await run_in_threadpool(_after_import, conn, user["id"])

    parsed, skipped = totals.get("parsed"), totals.get("skipped_duplicate")
    linked = totals.get("skipped_linked") or 0
    if added:
        detail = f"added {added} transaction(s)."
    elif parsed:
        detail = f"added 0 ({parsed} parsed, {skipped} already present)."
    elif linked:
        detail = "added 0 transaction(s)."
    else:
        detail = "added 0 transaction(s) (no new rows found to parse)."
    if linked:
        detail += f" Skipped {linked} dated in this card's SimpleFIN range (they arrive from SimpleFIN)."
    return {
        "status": "parsed",
        "card_type": card_type,
        "filename": target,
        "added": added,
        "parsed": parsed,
        "skipped_duplicate": skipped,
        "skipped_linked": linked,
        "misformatted": misformatted,
        "message": f"Detected {card_type}; {detail}" if card_type else f"Card not detected; {detail}",
    }


@router.post("/transactions/scan", dependencies=[MEMBER])
def scan_imports(request: Request, user: dict = Depends(current_user), conn=Depends(get_db_connection)):
    """Parse any new or changed statement in the imports folder."""
    _, transaction_parser = _statement_parser()
    pre_count, pre_mis = _counts(conn)
    totals = transaction_parser.parse_transactions() or {}
    post_count, post_mis = _counts(conn)
    with conn.cursor() as cur:
        audit.record(cur, "transactions.scanned", request=request, actor_id=user["id"],
                     detail={"added": post_count - pre_count})
        conn.commit()
    if post_count > pre_count:
        _after_import(conn, user["id"])
    return {"added": post_count - pre_count, "misformatted": post_mis - pre_mis,
            "skipped_linked": totals.get("skipped_linked") or 0}

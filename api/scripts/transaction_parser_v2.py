"""
Transaction Parser v2 - Refactored with generalized framework

This module provides a simplified transaction parsing interface using the
configuration-driven parser framework.
"""

import hashlib
import json
import logging
import os
from datetime import datetime

import psycopg2
from psycopg2.extras import execute_values

import config
from scripts import db
from scripts.parser_framework import ParserRegistry

log = logging.getLogger("finances.parser")


def get_db_connection():
    try:
        return db.connect()
    except psycopg2.Error:
        log.exception("parser: no database connection")
        return None


def _file_hash(file_path: str) -> str:
    """MD5 of a file's contents (used to skip re-parsing unchanged files)."""
    hasher = hashlib.md5()
    with open(file_path, "rb") as f:
        hasher.update(f.read())
    return hasher.hexdigest()


def _ensure_parsed_files_table(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS parsed_files (
            filename TEXT PRIMARY KEY,
            content_hash TEXT NOT NULL
        );
        """
    )


def _load_parsed_hashes(cur) -> dict:
    cur.execute("SELECT filename, content_hash FROM parsed_files")
    return {row[0]: row[1] for row in cur.fetchall()}


def _record_parsed_hash(conn, cur, filename: str, content_hash: str):
    cur.execute(
        """
        INSERT INTO parsed_files (filename, content_hash) VALUES (%s, %s)
        ON CONFLICT (filename) DO UPDATE SET content_hash = EXCLUDED.content_hash
        """,
        (filename, content_hash),
    )
    conn.commit()


def parse_transactions(card_overrides: dict = None, force: bool = False, only: set | None = None):
    """
    Parse transactions from files using the generalized parser framework.

    This is the main entry point called by the API. It:
    1. Connects to the database
    2. Loads parser configurations
    3. Processes each (changed) CSV in the transaction data directory, selecting
       a parser by the file's content
    4. Inserts transactions into the database

    Args:
        card_overrides: optional {filename: card_type} map. When a file matches,
            that exact card's parser is used (the authoritative UI dropdown choice)
            instead of content-based family detection.
        force: re-parse every file even if its content is unchanged since the
            last run (otherwise unchanged files are skipped — incremental parsing).
    """
    card_overrides = card_overrides or {}
    # Database connection
    conn = get_db_connection()
    if not conn:
        log.info("Failed to connect to database. Cannot process transactions.")
        return None

    cur = conn.cursor()

    # Get transaction data directory
    directory = config.settings.imports_dir
    abs_directory = os.path.abspath(directory)

    # Check if directory exists
    if not os.path.exists(abs_directory):
        log.info(f"WARNING: Directory does not exist: {abs_directory}")
        try:
            os.makedirs(abs_directory, exist_ok=True)
            log.info(f"Created directory: {abs_directory}")
        except Exception as e:
            log.info(f"Failed to create directory: {str(e)}")
            cur.close()
            conn.close()
            return

    # Load parser registry from configuration
    config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "parser_config.yaml")

    try:
        registry = ParserRegistry(config_path)
    except Exception as e:
        log.info(f"Failed to load parser configuration: {str(e)}")
        import traceback
        log.info(traceback.format_exc())
        cur.close()
        conn.close()
        return

    # Incremental parsing: skip files whose content is unchanged since last run.
    _ensure_parsed_files_table(cur)
    conn.commit()
    parsed_hashes = _load_parsed_hashes(cur)

    # Cards whose newer transactions come from SimpleFIN: their statement rows
    # from the cutover on are skipped, or each purchase would appear twice.
    from simplefin.sync import linked_cutovers

    cutovers = linked_cutovers(cur)
    conn.commit()

    # Process all files
    all_misformatted = []
    totals = {"parsed": 0, "inserted": 0, "skipped_duplicate": 0, "skipped_linked": 0}

    for filename in os.listdir(abs_directory):
        file_path = os.path.join(abs_directory, filename)
        log.info(f"\n=== PROCESSING FILE: {file_path} ===")

        if not os.path.isfile(file_path):
            log.info(f"Skipping non-file: {file_path}")
            continue

        # Only parse CSV-style files; skip docs/other artifacts (e.g. README.md)
        # that may share the transaction data directory.
        if not filename.lower().endswith((".csv", ".txt")):
            log.info(f"Skipping non-CSV file: {filename}")
            continue

        # Skip unchanged files unless a re-parse is forced.
        try:
            content_hash = _file_hash(file_path)
        except Exception as e:
            log.info(f"Could not hash {filename}: {str(e)}")
            content_hash = None

        if not force and content_hash and parsed_hashes.get(filename) == content_hash:
            log.info(f"Skipping unchanged file: {filename}")
            continue

        # Use parser registry to process the file (content-based selection, with
        # an optional authoritative card override from the UI dropdown).
        try:
            trans, mis_trans = registry.parse_file(file_path, card_override=card_overrides.get(filename))

            if mis_trans:
                log.info(f"Found {len(mis_trans)} misformatted transactions")
                all_misformatted.extend(mis_trans)

            if trans:
                trans, linked = split_linked(trans, cutovers)
                totals["skipped_linked"] += len(linked)
                if linked:
                    log.info(f"{filename}: skipped {len(linked)} row(s) dated in a card's SimpleFIN range")
            if trans:
                summary = _insert_transactions(conn, cur, trans)
                for k in totals:
                    totals[k] += summary.get(k, 0)
                log.info(f"{filename}: parsed {summary['parsed']}, "
                      f"inserted {summary['inserted']}, "
                      f"skipped {summary['skipped_duplicate']} (already present)")
            elif trans is None:
                log.info(f"No parser available for: {filename}")

            # Record the hash so an unchanged file is skipped next time.
            if content_hash:
                _record_parsed_hash(conn, cur, filename, content_hash)

        except Exception as e:
            log.info(f"Error processing file {filename}: {str(e)}")
            import traceback
            log.info(traceback.format_exc())

    # Insert misformatted transactions into the database
    if all_misformatted:
        _insert_misformatted(conn, cur, all_misformatted)

    # Commit changes and close connection
    conn.commit()
    cur.close()
    conn.close()
    log.info(f"\nTransaction processing completed. "
          f"parsed={totals['parsed']}, inserted={totals['inserted']}, "
          f"skipped_duplicate={totals['skipped_duplicate']}.")
    return totals


def split_linked(trans, cutovers: dict) -> tuple[list, list]:
    """(rows to import, rows left to SimpleFIN): a row is SimpleFIN's when its
    card family is linked and it is dated on or after the family's cutover."""
    keep, linked = [], []
    for t in trans:
        start = cutovers.get(t.card_family)
        day = t.date.date() if isinstance(t.date, datetime) else t.date
        (linked if start and day >= start else keep).append(t)
    return keep, linked


def _insert_transactions(conn, cur, trans):
    """Insert transactions into the database.

    Returns a summary {parsed, inserted, skipped_duplicate} so callers can tell
    a genuine no-op from "every row already present". ``ON CONFLICT DO NOTHING``
    silently skips duplicates, so without this an all-duplicate insert is
    indistinguishable from a successful one — the cause of confusing
    "added 0 transactions" reports.
    """
    transaction_tuples = [
        (
            t.id,
            t.card_issuer,
            t.card_family,
            t.date,
            t.month,
            t.day,
            t.year,
            t.amount,
            t.vendor,
            t.category,
            t.line_id
        )
        for t in trans
    ]

    parsed = len(transaction_tuples)
    inserted = 0

    try:
        log.info(f"Attempting to insert {parsed} transactions")

        # Try batch INSERT with ON CONFLICT DO NOTHING. RETURNING yields only the
        # rows actually inserted (conflicts are skipped), so counting them gives
        # the true new-row count. execute_values is used (not execute_batch)
        # because it preserves RETURNING output.
        try:
            returned = execute_values(cur, """
                INSERT INTO transactions
                (id, card_issuer, card_family, date, month, day, year, amount, vendor, category, line_id)
                VALUES %s
                ON CONFLICT DO NOTHING
                RETURNING id
            """, transaction_tuples, fetch=True)
            inserted = len(returned)
            conn.commit()
            log.info(f"Batch insert: {inserted} inserted, {parsed - inserted} skipped as duplicates")

        except psycopg2.errors.UniqueViolation:
            # Shouldn't happen with ON CONFLICT DO NOTHING, but if a non-dedup
            # constraint trips, fall back to per-row inserts so one bad row
            # doesn't drop the whole batch.
            conn.rollback()
            log.info(f"Batch insert failed, processing transactions individually")

            inserted = 0
            for tup in transaction_tuples:
                try:
                    cur.execute("""
                        INSERT INTO transactions
                        (id, card_issuer, card_family, date, month, day, year, amount, vendor, category, line_id)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT DO NOTHING
                        RETURNING id
                    """, tup)
                    if cur.fetchone():
                        inserted += 1
                    conn.commit()
                except Exception as e:
                    conn.rollback()
                    log.info(f"Error inserting transaction: {str(e)}")
                    continue

            log.info(f"Individually inserted {inserted} out of {parsed} transactions")

    except Exception as e:
        log.info(f"Error inserting transactions: {str(e)}")
        conn.rollback()

    return {"parsed": parsed, "inserted": inserted, "skipped_duplicate": parsed - inserted}


def _insert_misformatted(conn, cur, misformatted):
    """Insert misformatted transactions into the database.

    The id is left to the SERIAL default — forcing an enumerate index caused
    rows from different files/runs to collide and silently drop each other.
    """
    log.info(f"Inserting {len(misformatted)} misformatted transactions")
    for mis in misformatted:
        try:
            cur.execute(
                "INSERT INTO misformatted_transactions (data) VALUES (%s)",
                (json.dumps(mis),),
            )
            conn.commit()
        except Exception as e:
            conn.rollback()
            log.info(f"Error inserting misformatted transaction: {str(e)}")
    conn.commit()




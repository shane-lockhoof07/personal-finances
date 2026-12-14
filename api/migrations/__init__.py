"""Versioned schema migrations.

Each migration runs once, in order, inside its own transaction, and is
recorded in `schema_migrations`. A Postgres advisory lock makes concurrent
starts (two pods, a CLI run beside the API) wait instead of racing.

- 0001 is the pre-versioning schema script (scripts/schema.py). It is
  idempotent and upgrades a database from any earlier app version, which is
  what lets an old backup be restored and brought forward.
- Later migrations are `NNNN_name.sql` files in this directory.

Versions it doesn't know are ignored: after a failed update the previous
version runs on a database the new one has changed. So a migration must leave
the previous release working: add first, and remove or rename in a later
release. .github/older-version.sh checks it before every release.
"""

from __future__ import annotations

import logging
import os
import re

log = logging.getLogger("finances.migrations")

LOCK_ID = 0x66696E616E6365  # "finance"
_DIR = os.path.dirname(os.path.abspath(__file__))
_SQL = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")


def _legacy(cur) -> None:
    from scripts.schema import initialize_schema

    initialize_schema(cur.connection, commit=False)


def available() -> list[tuple[str, object]]:
    found: list[tuple[str, object]] = [("0001_legacy_schema", _legacy)]
    for name in sorted(os.listdir(_DIR)):
        if _SQL.match(name):
            found.append((name[:-4], os.path.join(_DIR, name)))
    return found


def applied(cur) -> set[str]:
    cur.execute("SELECT to_regclass('public.schema_migrations')")
    if cur.fetchone()[0] is None:
        return set()
    cur.execute("SELECT version FROM schema_migrations")
    return {row[0] for row in cur.fetchall()}


def pending(conn) -> list[str]:
    with conn.cursor() as cur:
        done = applied(cur)
    conn.rollback()
    return [v for v, _ in available() if v not in done]


def migrate(conn) -> list[str]:
    """Apply every pending migration. Returns the versions applied."""
    conn.autocommit = False
    ran: list[str] = []
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_lock(%s)", (LOCK_ID,))
        conn.commit()
        try:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )
            conn.commit()
            done = applied(cur)
            for version, step in available():
                if version in done:
                    continue
                try:
                    if callable(step):
                        step(cur)
                    else:
                        with open(step, encoding="utf-8") as f:
                            cur.execute(f.read())
                    cur.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))
                    conn.commit()
                except Exception:
                    conn.rollback()
                    log.error("migration %s failed; nothing from it was applied", version)
                    raise
                log.info("applied migration %s", version)
                ran.append(version)
        finally:
            cur.execute("SELECT pg_advisory_unlock(%s)", (LOCK_ID,))
            conn.commit()
    return ran

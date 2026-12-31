"""Database connections: one small pool for the process.

Routes take a connection with `Depends(get_db_connection)`. It comes from the
pool and goes back to it when the request ends, rolled back if the route did
not commit, so a failed request never leaves a transaction open.
"""

from __future__ import annotations

import logging
import select
import threading
import time
from contextlib import contextmanager

import psycopg2
from fastapi import HTTPException
from psycopg2.pool import ThreadedConnectionPool

import config

log = logging.getLogger("finances.db")

# Categories whose budget item_type is "Ignore" are excluded from every
# spending aggregation and chart. Defined once here so all queries apply the
# exact same rule. Two forms because queries reference the category column
# under different names:
#   - IGNORED_CATEGORY_SUBQUERY filters a transactions/income `category` column.
#   - IGNORED_CATEGORY_SUBQUERY_NAME filters a categories `c.name` column.
# A subquery (rather than `b.item_type != 'Ignore'`) is used deliberately: with
# a LEFT JOIN, `item_type` is NULL for categories that have no budget row, and
# `NULL != 'Ignore'` is NULL (i.e. excluded) in SQL; that would silently drop
# legitimate categories. The subquery only excludes categories explicitly set
# to "Ignore".
IGNORED_CATEGORY_SUBQUERY = (
    "category NOT IN (SELECT category FROM budget WHERE item_type = 'Ignore')"
)
IGNORED_CATEGORY_SUBQUERY_NAME = (
    "c.name NOT IN (SELECT category FROM budget WHERE item_type = 'Ignore')"
)

_pool: ThreadedConnectionPool | None = None
_pool_lock = threading.Lock()


def _pool_get() -> ThreadedConnectionPool:
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                # The first number is also how many stay open between
                # requests: psycopg2 closes any others as they come back. A
                # page asks for several things at once, and with one kept, each
                # of the rest waited for a new connection.
                _pool = ThreadedConnectionPool(4, 10, dsn=config.settings.database_url)
    return _pool


def reset_pool() -> None:
    """Close every pooled connection (tests, and after a restore)."""
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.closeall()
        _pool = None


def connect(retries: int = 0, url: str | None = None):
    """A new connection outside the pool (CLI, migrations, scheduled jobs).

    Retries cover a database still starting, and a NetworkPolicy that a new
    pod's first seconds do not have yet."""
    attempt = 0
    while True:
        try:
            return psycopg2.connect(url or config.settings.database_url)
        except psycopg2.OperationalError as exc:
            attempt += 1
            if attempt > retries:
                raise
            log.warning("db: not ready (%s); retrying in 2s", str(exc).strip().splitlines()[0])
            time.sleep(2)


def _checkout(pool: ThreadedConnectionPool):
    """A connection the server has not closed. After a database restart every
    kept one is dead; an idle connection has something to read only then."""
    while True:
        conn = pool.getconn()
        if not select.select([conn], [], [], 0)[0]:
            return conn
        pool.putconn(conn, close=True)


@contextmanager
def pooled():
    pool = _pool_get()
    conn = _checkout(pool)
    broken = False
    try:
        yield conn
    except psycopg2.InterfaceError:
        broken = True
        raise
    finally:
        try:
            if not conn.closed:
                conn.rollback()
        except psycopg2.Error:
            broken = True
        if pool.closed:
            # The pool was replaced while this connection was out (a restore
            # resets it): just close it.
            if not conn.closed:
                conn.close()
        else:
            pool.putconn(conn, close=broken or bool(conn.closed))


def get_db_connection():
    """FastAPI dependency: a pooled connection for the request."""
    try:
        cm = pooled()
        conn = cm.__enter__()
    except psycopg2.Error:
        log.exception("db: no connection")
        raise HTTPException(status_code=503, detail="Database unavailable")
    try:
        yield conn
    except BaseException as exc:
        cm.__exit__(type(exc), exc, exc.__traceback__)
        raise
    else:
        cm.__exit__(None, None, None)


def get_db_connection_direct():
    """A connection outside the pool; the caller closes it."""
    return connect()

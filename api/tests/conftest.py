"""Fixtures. The tests need a throwaway Postgres: TEST_DATABASE_URL.

    docker run -d --name fin-test-pg -e POSTGRES_PASSWORD=test -e POSTGRES_USER=dev \
        -e POSTGRES_DB=finances -p 55433:5432 postgres:17-alpine
    TEST_DATABASE_URL=postgresql://dev:test@localhost:55433/finances pytest -q

The database's public schema is dropped and rebuilt by the migrations at the
start of the run, and every table is emptied before each test.
"""

from __future__ import annotations

import base64
import os
import secrets
import tempfile
from datetime import datetime, timedelta, timezone

import pytest

TEST_URL = os.environ.get("TEST_DATABASE_URL")
if not TEST_URL:
    pytest.skip("TEST_DATABASE_URL is not set", allow_module_level=True)

_tmp = tempfile.mkdtemp(prefix="fin-tests-")
os.environ.update(
    {
        "DATABASE_URL": TEST_URL,
        "SCHEDULER_ENABLED": "false",
        "COOKIE_SECURE": "false",
        "IMPORTS_DIR": os.path.join(_tmp, "imports"),
        "BACKUP_DIR": os.path.join(_tmp, "backups"),
        "FIN_MASTER_KEYS": "1:" + base64.b64encode(b"k" * 32).decode(),
        "DEMO": "false",
    }
)

import psycopg2  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import config  # noqa: E402

config.reload()

from scripts import db  # noqa: E402
from security import crypto, passwords, ratelimit, sessions  # noqa: E402

PASSWORD = "correct horse battery"
ROLES = ("viewer", "member", "admin")


def _raw():
    conn = psycopg2.connect(TEST_URL)
    conn.autocommit = True
    return conn


@pytest.fixture(scope="session")
def password_hash():
    return passwords.hash_password(PASSWORD)


@pytest.fixture(scope="session")
def app():
    conn = _raw()
    with conn.cursor() as cur:
        cur.execute("DROP SCHEMA public CASCADE")
        cur.execute("CREATE SCHEMA public")
    conn.close()
    db.reset_pool()
    crypto.reset_cache()
    import main

    with TestClient(main.app) as client:  # runs the migrations
        yield main.app


@pytest.fixture()
def conn(app, password_hash):
    """An empty ledger with one user per role, all with PASSWORD."""
    c = _raw()
    with c.cursor() as cur:
        cur.execute(
            "SELECT string_agg(format('%I', tablename), ', ') FROM pg_tables "
            "WHERE schemaname = 'public' AND tablename <> 'schema_migrations'"
        )
        tables = cur.fetchone()[0]
        cur.execute(f"TRUNCATE {tables} RESTART IDENTITY CASCADE")
        for role in ROLES:
            cur.execute(
                "INSERT INTO users (username, display_name, role, password_hash) VALUES (%s, %s, %s, %s)",
                (role, role.title(), role, password_hash),
            )
    ratelimit.attempts_by_ip.clear()
    ratelimit.failed_by_username.clear()
    yield c
    c.close()


def session_cookie(c, username: str) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    with c.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE username = %s", (username,))
        uid = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
            (sessions.hash_token(token), uid, now + timedelta(days=1)),
        )
    return token


class Client(TestClient):
    """A TestClient that sends the CSRF header unless told not to."""

    def request(self, method, url, **kwargs):
        headers = dict(kwargs.pop("headers", None) or {})
        if kwargs.pop("csrf", True):
            headers.setdefault("X-Requested-With", "fetch")
        return super().request(method, url, headers=headers, **kwargs)


@pytest.fixture()
def client_for(app, conn):
    def make(role: str | None) -> Client:
        c = Client(app, raise_server_exceptions=False)
        if role:
            c.cookies.set(sessions.COOKIE_NAME, session_cookie(conn, role))
        return c

    return make


@pytest.fixture()
def admin(client_for):
    return client_for("admin")


@pytest.fixture()
def member(client_for):
    return client_for("member")


@pytest.fixture()
def viewer(client_for):
    return client_for("viewer")


def add_transaction(c, tid: str, vendor: str, amount: float, category: str = "", date: str = "2026-11-03",
                    family: str = "discover") -> None:
    y, m, d = (int(x) for x in date.split("-"))
    with c.cursor() as cur:
        cur.execute(
            "INSERT INTO transactions (id, card_issuer, card_family, date, month, day, year, amount, vendor, category, line_id) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0)",
            (tid, family, family, date, m, d, y, amount, vendor, category),
        )

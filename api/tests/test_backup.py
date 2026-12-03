"""Backups and restore, end to end with the real pg_dump/pg_restore.

Skipped where the Postgres client is not installed; CI runs it in the API
image, which has it.
"""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest

import config
from conftest import TEST_URL, add_transaction

pytestmark = pytest.mark.skipif(shutil.which("pg_restore") is None, reason="pg_restore not installed")


def _count(conn, sql):
    with conn.cursor() as cur:
        cur.execute(sql)
        return cur.fetchone()[0]


def test_backup_then_restore_brings_the_data_back(admin, conn):
    add_transaction(conn, "keep", "CORNER CAFE", 5, "coffee")
    made = admin.post("/backup/create").json()
    assert made["status"] == "created"
    add_transaction(conn, "later", "AFTER THE BACKUP", 7)
    with open(os.path.join(config.settings.backup_dir, made["filename"]), "rb") as f:
        dump = f.read()
    # Wrong password: refused, nothing changes.
    r = admin.post("/backup/restore", files={"file": ("b.dump", dump)}, data={"current_password": "nope nope nope"})
    assert r.status_code == 403
    r = admin.post("/backup/restore", files={"file": ("b.dump", dump)}, data={"current_password": "correct horse battery"})
    assert r.status_code == 200, r.text
    assert r.json()["reauth_required"] is True
    assert _count(conn, "SELECT count(*) FROM transactions WHERE id = 'keep'") == 1
    assert _count(conn, "SELECT count(*) FROM transactions WHERE id = 'later'") == 0


def test_plain_sql_is_refused(admin, conn):
    shell_escape = b"\\! id\nSELECT 1;"  # psql would run "id" in a shell
    r = admin.post("/backup/restore", files={"file": ("x.sql", shell_escape)},
                   data={"current_password": "correct horse battery"})
    assert r.status_code == 422


def test_an_old_app_dump_is_brought_forward(admin, conn, tmp_path):
    """A dump from before versioned migrations: bcrypt-era users, no
    schema_migrations. After restore the migrations run and the admin who
    restored it can still sign in."""
    old = tmp_path / "old.sql"
    old.write_text(
        "CREATE TABLE users (id SERIAL PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,"
        " role TEXT NOT NULL DEFAULT 'viewer', created_at TIMESTAMPTZ DEFAULT now());"
        "INSERT INTO users (username, password_hash, role) VALUES ('legacy', '$2b$12$abcdefghijklmnopqrstuv', 'admin');"
        "CREATE TABLE auth_config (key TEXT PRIMARY KEY, value TEXT);"
        "CREATE TABLE transactions (id TEXT PRIMARY KEY, card_issuer TEXT, date DATE, month INT, day INT, year INT,"
        " amount NUMERIC(10,2), vendor TEXT, category TEXT, line_id INT);"
        "INSERT INTO transactions VALUES ('o1', 'discover', '2025-01-02', 1, 2, 2025, 9.5, 'OLD VENDOR', 'coffee', 0);"
    )
    scratch = TEST_URL.rsplit("/", 1)[0] + "/postgres"
    subprocess.run(["psql", scratch, "-qc", "DROP DATABASE IF EXISTS oldapp"], check=True)
    subprocess.run(["psql", scratch, "-qc", "CREATE DATABASE oldapp"], check=True)
    old_url = TEST_URL.rsplit("/", 1)[0] + "/oldapp"
    subprocess.run(["psql", old_url, "-q", "-f", str(old)], check=True)
    dump = tmp_path / "old.dump"
    subprocess.run(["pg_dump", "-Fc", "--no-owner", "-f", str(dump), old_url], check=True)
    r = admin.post("/backup/restore", files={"file": ("old.dump", dump.read_bytes())},
                   data={"current_password": "correct horse battery"})
    assert r.status_code == 200, r.text
    assert "0002_auth" in r.json()["migrations"] and r.json()["operator_reseeded"]
    assert _count(conn, "SELECT card_family FROM transactions WHERE id = 'o1'") == "discover"
    assert _count(conn, "SELECT password_hash FROM users WHERE username = 'legacy'") == ""
    assert _count(conn, "SELECT role FROM users WHERE username = 'admin'") == "admin"
    from conftest import Client

    c = Client(admin.app)
    assert c.post("/auth/login", json={"username": "admin", "password": "correct horse battery"}).status_code == 200

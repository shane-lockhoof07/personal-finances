"""Sign-in, sessions, account changes, user administration, the CLI claim."""

from __future__ import annotations

import io
import sys

import pytest

from conftest import PASSWORD, Client
from security import sessions


def login(app, username, password=PASSWORD):
    c = Client(app, raise_server_exceptions=False)
    return c, c.post("/auth/login", json={"username": username, "password": password})


def test_login_sets_an_httponly_cookie_and_me_works(app, conn):
    c, r = login(app, "member")
    assert r.status_code == 200
    assert r.json()["role"] == "member"
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert c.get("/auth/me").json()["username"] == "member"
    # The database holds only the token's hash.
    token = c.cookies.get(sessions.COOKIE_NAME)
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM sessions WHERE token_hash = %s", (token,))
        assert cur.fetchone()[0] == 0
        cur.execute("SELECT count(*) FROM sessions WHERE token_hash = %s", (sessions.hash_token(token),))
        assert cur.fetchone()[0] == 1


def test_wrong_password_unknown_user_and_empty_hash_all_fail_the_same(app, conn):
    with conn.cursor() as cur:
        cur.execute("UPDATE users SET password_hash = '' WHERE username = 'viewer'")
    for username, password in (("member", "wrong password!"), ("nobody", PASSWORD), ("viewer", PASSWORD), ("viewer", "")):
        _, r = login(app, username, password)
        assert r.status_code == 401
        assert r.json()["detail"] == "Wrong username or password"


def test_login_is_rate_limited_per_username(app, conn):
    for _ in range(5):
        login(app, "admin", "wrong password!")
    _, r = login(app, "admin", PASSWORD)
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) > 0


def test_logout_revokes_the_session(app, conn):
    c, _ = login(app, "viewer")
    assert c.post("/auth/logout", headers={"X-Requested-With": "fetch"}).status_code == 200
    c2 = Client(app, raise_server_exceptions=False)
    c2.cookies.set(sessions.COOKIE_NAME, c.cookies.get(sessions.COOKIE_NAME) or "x")
    assert c2.get("/auth/me").status_code == 401


def test_disabling_a_user_ends_their_sessions_at_once(admin, viewer, conn):
    assert viewer.get("/auth/me").status_code == 200
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE username = 'viewer'")
        vid = cur.fetchone()[0]
    assert admin.patch(f"/admin/users/{vid}", json={"is_active": False}).status_code == 200
    assert viewer.get("/auth/me").status_code == 401


def test_password_change_needs_the_current_one_and_ends_other_sessions(app, member, conn):
    other, _ = login(app, "member")
    bad = member.patch("/auth/account", json={"current_password": "nope nope nope", "new_password": "x" * 12})
    assert bad.status_code == 400
    weak = member.patch("/auth/account", json={"current_password": PASSWORD, "new_password": "short"})
    assert weak.status_code == 400
    ok = member.patch("/auth/account", json={"current_password": PASSWORD, "new_password": "a new long password"})
    assert ok.status_code == 200
    assert member.get("/auth/me").status_code == 200  # this session stays
    assert other.get("/auth/me").status_code == 401  # the other one ended
    _, r = login(app, "member", "a new long password")
    assert r.status_code == 200


def test_admin_creates_users_and_cannot_remove_the_last_admin(admin, conn):
    r = admin.post("/admin/users", json={"username": "Partner", "role": "member", "password": "long enough pw"})
    assert r.status_code == 201 and r.json()["username"] == "partner"
    assert admin.post("/admin/users", json={"username": "partner", "role": "member", "password": "long enough pw"}).status_code == 409
    assert admin.post("/admin/users", json={"username": "x", "role": "member", "password": "long enough pw"}).status_code == 400
    assert admin.post("/admin/users", json={"username": "boss", "role": "owner", "password": "long enough pw"}).status_code == 400
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE username = 'admin'")
        aid = cur.fetchone()[0]
    assert admin.patch(f"/admin/users/{aid}", json={"role": "member"}).status_code == 400
    assert admin.delete(f"/admin/users/{aid}").status_code == 400
    events = admin.get("/admin/audit").json()["events"]
    assert any(e["action"] == "user.created" for e in events)


def test_demoting_ends_sessions(admin, member, conn):
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE username = 'member'")
        mid = cur.fetchone()[0]
    assert admin.patch(f"/admin/users/{mid}", json={"role": "viewer"}).status_code == 200
    assert member.get("/auth/me").status_code == 401


def test_migration_empties_old_bcrypt_hashes(conn):
    """0002 drops bcrypt hashes; the claim is set-password."""
    import migrations

    sql = open(migrations._DIR + "/0002_auth.sql", encoding="utf-8").read()
    assert "password_hash NOT LIKE '$argon2id$%'" in sql


def test_cli_set_password_claims_an_account(app, conn, monkeypatch, capsys):
    import cli

    with conn.cursor() as cur:
        cur.execute("INSERT INTO users (username, display_name, role, password_hash) VALUES ('owner.name', 'Owner', 'admin', '')")
    _, r = login(app, "owner.name", "the claimed password")
    assert r.status_code == 401
    monkeypatch.setattr(sys, "stdin", io.StringIO("the claimed password\n"))
    cli.main(["set-password", "--username", "Owner.Name", "--password-stdin"])
    assert "password set for owner.name (admin)" in capsys.readouterr().out
    _, r = login(app, "owner.name", "the claimed password")
    assert r.status_code == 200 and r.json()["role"] == "admin"


def test_cli_refuses_a_short_password(conn, monkeypatch):
    import cli

    monkeypatch.setattr(sys, "stdin", io.StringIO("short\n"))
    with pytest.raises(SystemExit):
        cli.main(["set-password", "--username", "admin", "--password-stdin"])

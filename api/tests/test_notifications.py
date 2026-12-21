"""Phone notifications (ntfy): who gets one, when, and what it says."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
import pytest

import config
import notify
from conftest import add_transaction
from security import crypto, logscrub


@pytest.fixture()
def sent(monkeypatch):
    """What would have gone to ntfy: (url, body, headers)."""
    out = []

    def post(url, body, headers):
        out.append((url, body, headers))
        return httpx.Response(200)

    monkeypatch.setattr(notify, "_post", post)
    monkeypatch.setattr(config.settings, "timezone", "UTC")
    return out


def _uid(conn, username):
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE username = %s", (username,))
        return cur.fetchone()[0]


def _age_subscription(conn, username, days=1):
    """As if the subscription were made a while ago, before the transactions."""
    with conn.cursor() as cur:
        cur.execute("UPDATE notification_subscriptions SET created_at = now() - %s * interval '1 day' "
                    "WHERE user_id = %s", (days, _uid(conn, username)))


def _at(hour, day=21):
    return datetime(2026, 12, day, hour, 45, tzinfo=timezone.utc)


def test_a_member_turns_notifications_on_and_sees_the_topic_once(member, conn):
    assert member.get("/notifications").json()["enabled"] is False
    r = member.post("/notifications/ntfy", json={"hour": 7})
    assert r.status_code == 200
    body = r.json()
    assert body["enabled"] and body["hour"] == 7
    assert body["topic"].startswith("fin-") and len(body["topic"]) == 28
    # Stored sealed, bound to this user, and never returned again.
    with conn.cursor() as cur:
        cur.execute("SELECT topic_ciphertext FROM notification_subscriptions")
        sealed = cur.fetchone()[0]
    assert body["topic"] not in sealed
    assert crypto.decrypt(sealed, context=notify.topic_context(_uid(conn, "member"))) == body["topic"]
    assert "topic" not in member.get("/notifications").json()
    # A new topic replaces the old one.
    again = member.post("/notifications/ntfy", json={"hour": 7}).json()["topic"]
    assert again != body["topic"]


def test_hour_change_and_turning_off(member):
    assert member.patch("/notifications", json={"hour": 9}).status_code == 409
    member.post("/notifications/ntfy", json={})
    assert member.patch("/notifications", json={"hour": 24}).status_code == 422
    assert member.patch("/notifications", json={"hour": 21}).json()["hour"] == 21
    assert member.delete("/notifications").json()["enabled"] is False
    assert member.get("/notifications").json()["enabled"] is False


def test_viewers_cannot_subscribe(viewer):
    assert viewer.post("/notifications/ntfy", json={}).status_code == 403


def test_the_daily_notice_counts_only_new_uncategorized_rows(member, admin, conn, sent):
    member.post("/notifications/ntfy", json={"hour": 8})
    _age_subscription(conn, "member")
    add_transaction(conn, "a", "CORNER CAFE", 5)
    add_transaction(conn, "b", "GREENLEAF", 30)
    add_transaction(conn, "done", "HILLTOP", 7, "groceries")
    with conn.cursor() as cur:  # from before added_at existed: waiting, never new
        cur.execute("UPDATE transactions SET added_at = NULL WHERE id = 'b'")

    # Not this person's hour: nothing.
    assert notify.run_due(conn, now=_at(7))["sent"] == 0
    summary = notify.run_due(conn, now=_at(8))
    assert summary == {"sent": 1, "nothing_new": 0, "errors": 0}
    url, body, headers = sent[0]
    assert url.startswith("https://ntfy.sh/fin-")
    assert headers["Title"] == "1 new transaction to categorize"
    assert body == "2 waiting in all."
    # Counts only: no vendors, no amounts.
    assert "CAFE" not in body + headers["Title"] and "5" not in body

    # Once a day, even if the job runs again within the hour.
    assert notify.run_due(conn, now=_at(8))["sent"] == 0
    # The next day, nothing new since: no notice.
    assert notify.run_due(conn, now=_at(8, day=22)) == {"sent": 0, "nothing_new": 1, "errors": 0}
    add_transaction(conn, "c", "CORNER CAFE", 6)
    assert notify.run_due(conn, now=_at(8, day=23))["sent"] == 1
    assert sent[-1][2]["Title"] == "1 new transaction to categorize"
    assert len(sent) == 2


def test_the_hour_is_in_the_app_time_zone(member, conn, sent, monkeypatch):
    monkeypatch.setattr(config.settings, "timezone", "America/Denver")
    member.post("/notifications/ntfy", json={"hour": 8})
    _age_subscription(conn, "member")
    add_transaction(conn, "a", "CORNER CAFE", 5)
    assert notify.run_due(conn, now=_at(8))["sent"] == 0  # 01:45 in Denver
    denver_8 = datetime(2026, 12, 21, 8, 45, tzinfo=ZoneInfo("America/Denver"))
    assert notify.run_due(conn, now=denver_8)["sent"] == 1


def test_someone_demoted_to_viewer_gets_nothing(member, conn, sent):
    member.post("/notifications/ntfy", json={"hour": 8})
    _age_subscription(conn, "member")
    add_transaction(conn, "a", "CORNER CAFE", 5)
    with conn.cursor() as cur:
        cur.execute("UPDATE users SET role = 'viewer' WHERE username = 'member'")
    assert notify.run_due(conn, now=_at(8))["sent"] == 0
    assert sent == []


def test_a_failed_send_is_logged_without_the_topic(member, conn, monkeypatch, caplog):
    monkeypatch.setattr(config.settings, "timezone", "UTC")
    topic = member.post("/notifications/ntfy", json={"hour": 8}).json()["topic"]
    _age_subscription(conn, "member")
    add_transaction(conn, "a", "CORNER CAFE", 5)

    def down(url, body, headers):
        raise httpx.ConnectError(f"cannot connect to {url}")

    monkeypatch.setattr(notify, "_post", down)
    assert notify.run_due(conn, now=_at(8))["errors"] == 1
    assert topic not in caplog.text
    # And the scrubber would catch it anyway.
    assert topic not in logscrub.scrub(f"POST https://ntfy.sh/{topic} failed")


def test_send_test_and_the_click_link(member, conn, sent, monkeypatch):
    monkeypatch.setattr(config.settings, "finances_link", "https://home.example/finances/")
    assert member.post("/notifications/test").status_code == 409
    member.post("/notifications/ntfy", json={})
    assert member.post("/notifications/test").status_code == 200
    _, body, headers = sent[0]
    assert headers["Title"] == "Notifications are working"
    assert headers["Click"] == "https://home.example/finances/catTransactions"


def test_notifications_are_off_in_the_demo(member, monkeypatch):
    monkeypatch.setattr(config.settings, "demo", True)
    assert member.post("/notifications/ntfy", json={}).status_code == 403


def test_reencrypt_covers_topics(member, conn, monkeypatch):
    import base64

    import cli

    topic = member.post("/notifications/ntfy", json={}).json()["topic"]
    old = crypto.current_version()
    keys = "1:" + base64.b64encode(b"k" * 32).decode() + ",2:" + base64.b64encode(b"n" * 32).decode()
    monkeypatch.setenv("FIN_MASTER_KEYS", keys)
    crypto.reset_cache()
    try:
        cli.main(["reencrypt"])
        with conn.cursor() as cur:
            cur.execute("SELECT topic_ciphertext FROM notification_subscriptions")
            sealed = cur.fetchone()[0]
        assert crypto.version_of(sealed) == 2 != old
        assert crypto.decrypt(sealed, context=notify.topic_context(_uid(conn, "member"))) == topic
    finally:
        monkeypatch.undo()
        crypto.reset_cache()


def test_new_rows_get_added_at(conn):
    add_transaction(conn, "a", "CORNER CAFE", 5)
    with conn.cursor() as cur:
        cur.execute("SELECT added_at FROM transactions WHERE id = 'a'")
        added = cur.fetchone()[0]
    assert added is not None and datetime.now(timezone.utc) - added < timedelta(minutes=1)

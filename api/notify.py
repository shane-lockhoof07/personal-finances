"""Phone notifications through ntfy (https://ntfy.sh).

Once a day, at the hour each person chose, the scheduler checks for
transactions that arrived since that person's last notice and are still
uncategorized. If there are any, it sends "3 new transactions to categorize
(12 waiting)". Nothing is sent on a day with nothing new.

The topic name is the secret: whoever knows it can read and post to it.
Topics are long and random, stored sealed with the master key, shown once,
and only counts are ever sent, never vendors or amounts.

    NTFY_URL       the ntfy server (default https://ntfy.sh)
    FINANCES_LINK  the app as a phone reaches it, e.g. https://host/finances/;
                   tapping a notification opens its Categorize page (optional)
"""

from __future__ import annotations

import logging
import secrets
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from psycopg2.extras import RealDictCursor

import config
from security import crypto

log = logging.getLogger("finances.notify")

TOPIC_PREFIX = "fin-"
TOPIC_LENGTH = 24
_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"
TIMEOUT = httpx.Timeout(15.0, connect=10.0)
DEFAULT_HOUR = 8


class NotifyError(RuntimeError):
    pass


def topic_context(user_id: int) -> str:
    return f"user:{user_id}:ntfy_topic"


def new_topic() -> str:
    """"fin-" and 24 characters from a-z0-9 (about 124 bits): easy enough to
    type on a phone, impossible to guess."""
    return TOPIC_PREFIX + "".join(secrets.choice(_ALPHABET) for _ in range(TOPIC_LENGTH))


def server() -> str:
    return config.settings.ntfy_url.rstrip("/")


def categorize_link() -> str:
    base = config.settings.finances_link.strip()
    return base.rstrip("/") + "/catTransactions" if base else ""


def send(topic: str, title: str, message: str, *, click: str = "") -> None:
    """Post one notification. The error never carries the topic (it would
    end up in a log)."""
    headers = {"Title": title, "Tags": "receipt"}
    if click:
        headers["Click"] = click
    try:
        r = _post(f"{server()}/{topic}", message, headers)
    except httpx.HTTPError as exc:
        raise NotifyError(f"ntfy unreachable ({type(exc).__name__})") from None
    if r.status_code >= 300:
        raise NotifyError(f"ntfy refused the message (HTTP {r.status_code})")


def _post(url: str, body: str, headers: dict) -> httpx.Response:
    """Indirection so tests can capture what would be sent."""
    with httpx.Client(timeout=TIMEOUT, follow_redirects=False) as client:
        return client.post(url, content=body.encode(), headers=headers)


# --- Subscriptions (the API and the CLI) --------------------------------------------


def subscription(cur, user_id: int) -> dict | None:
    cur.execute(
        "SELECT user_id, topic_ciphertext, hour, checked_on, last_sent_at, created_at "
        "FROM notification_subscriptions WHERE user_id = %s",
        (user_id,),
    )
    row = cur.fetchone()
    if row is None or isinstance(row, dict):
        return row
    keys = ("user_id", "topic_ciphertext", "hour", "checked_on", "last_sent_at", "created_at")
    return dict(zip(keys, row))


def subscribe(cur, user_id: int, hour: int) -> str:
    """A new topic for this person (any old one stops working). Returns it:
    the only time it is ever shown. Raises crypto.CryptoUnavailable."""
    topic = new_topic()
    sealed = crypto.encrypt(topic, context=topic_context(user_id))
    cur.execute(
        """
        INSERT INTO notification_subscriptions (user_id, topic_ciphertext, hour) VALUES (%s, %s, %s)
        ON CONFLICT (user_id) DO UPDATE SET topic_ciphertext = EXCLUDED.topic_ciphertext, hour = EXCLUDED.hour
        """,
        (user_id, sealed, hour),
    )
    return topic


def unsubscribe(cur, user_id: int) -> bool:
    cur.execute("DELETE FROM notification_subscriptions WHERE user_id = %s", (user_id,))
    return cur.rowcount > 0


def send_test(cur, sub: dict) -> None:
    """Today's counts to one person, now. Doesn't count as their daily notice."""
    new, waiting, _ = counts(cur, sub["last_sent_at"] or sub["created_at"])
    topic = crypto.decrypt(sub["topic_ciphertext"], context=topic_context(sub["user_id"]))
    if new:
        title, body = message(new, waiting)
    else:
        title = "Notifications are working"
        body = f"Nothing new to categorize ({waiting} waiting in all)." if waiting else "Nothing to categorize."
    send(topic, title, body, click=categorize_link())


# --- What to say -------------------------------------------------------------------


def counts(cur, since) -> tuple[int, int, object]:
    """(new since `since`, waiting in all, as of) among uncategorized
    transactions. "As of" is the database's clock when counted: the next
    notice's "since". Rows from before added_at existed are never new."""
    cur.execute(
        """
        SELECT count(*) FILTER (WHERE added_at > %s) AS new, count(*) AS waiting, now() AS as_of
        FROM transactions WHERE category IS NULL OR category = ''
        """,
        (since,),
    )
    row = cur.fetchone()
    return (row["new"], row["waiting"], row["as_of"]) if isinstance(row, dict) else tuple(row)


def message(new: int, waiting: int) -> tuple[str, str]:
    """(title, body)."""
    noun = "transaction" if new == 1 else "transactions"
    title = f"{new} new {noun} to categorize"
    body = f"{waiting} waiting in all." if waiting != new else "Open Categorize to sort them."
    return title, body


# --- The daily job -----------------------------------------------------------------


def _subscribers(cur, hour: int | None = None) -> list[dict]:
    """Active people who can categorize (member or admin) with a topic."""
    cur.execute(
        """
        SELECT s.user_id, s.topic_ciphertext, s.hour, s.checked_on, s.last_sent_at, s.created_at
        FROM notification_subscriptions s JOIN users u ON u.id = s.user_id
        WHERE u.is_active AND u.role IN ('member', 'admin') AND (%s::int IS NULL OR s.hour = %s::int)
        ORDER BY s.user_id
        """,
        (hour, hour),
    )
    return cur.fetchall()


def run_due(conn, *, now: datetime | None = None) -> dict:
    """Notify everyone whose hour it is and who hasn't been checked today.
    Returns {"sent", "nothing_new", "errors"}."""
    tz = ZoneInfo(config.settings.timezone)
    now = (now or datetime.now(tz)).astimezone(tz)
    today = now.date()
    summary = {"sent": 0, "nothing_new": 0, "errors": 0}
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        due = [s for s in _subscribers(cur, now.hour) if s["checked_on"] is None or s["checked_on"] < today]
    conn.commit()
    for sub in due:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            new, waiting, as_of = counts(cur, sub["last_sent_at"] or sub["created_at"])
            sent_at = None
            if new:
                try:
                    topic = crypto.decrypt(sub["topic_ciphertext"], context=topic_context(sub["user_id"]))
                    send(topic, *message(new, waiting), click=categorize_link())
                    sent_at = as_of
                    summary["sent"] += 1
                except (NotifyError, crypto.CryptoUnavailable, crypto.DecryptionFailed) as exc:
                    # Not marked checked: the next hour's run won't match, so
                    # this person simply hears tomorrow. Logged without the topic.
                    log.warning("notification to user %s failed: %s", sub["user_id"], exc)
                    summary["errors"] += 1
                    conn.rollback()
                    continue
            else:
                summary["nothing_new"] += 1
            cur.execute(
                "UPDATE notification_subscriptions SET checked_on = %s, last_sent_at = coalesce(%s, last_sent_at) "
                "WHERE user_id = %s",
                (today, sent_at, sub["user_id"]),
            )
        conn.commit()
    return summary

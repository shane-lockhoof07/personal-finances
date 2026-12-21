"""Operator commands. In the container: `python cli.py <command>`.

    migrate                      apply pending schema migrations
    create-user --username U [--display-name N] [--role admin|member|viewer]
    set-password --username U    asks twice, without echo (or --password-stdin)
    list-users
    new-master-key               a key for FIN_MASTER_KEYS
    reencrypt                    re-seal stored secrets (AI keys, SimpleFIN URLs, ntfy topics) with the newest master key
    ntfy-topic --username U [--hour H]   a new private ntfy topic for U; shown once
    ntfy-off --username U        stop U's notifications
    ntfy-test --username U       send U today's counts now
    export-labels [--out FILE]   category labels as JSON lines
    verify                       compare SOURCE_DATABASE_URL with DATABASE_URL, table by table
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys

import psycopg2
from psycopg2.extras import RealDictCursor

from scripts import db
from security import crypto, passwords


def _read_password(args) -> str:
    if args.password_stdin:
        password = sys.stdin.readline().rstrip("\n")
    else:
        if not sys.stdin.isatty():
            sys.exit("No terminal for the password prompt: run with -it, or pass --password-stdin")
        password = getpass.getpass("New password: ")
        if getpass.getpass("Again: ") != password:
            sys.exit("The two passwords differ; nothing changed.")
    try:
        passwords.check_strength(password)
    except passwords.WeakPassword as exc:
        sys.exit(str(exc))
    return password


def cmd_migrate(args) -> None:
    from migrations import migrate

    conn = db.connect(retries=30)
    try:
        ran = migrate(conn)
        print("applied: " + ", ".join(ran) if ran else "up to date")
    finally:
        conn.close()


def cmd_create_user(args) -> None:
    from security.deps import ROLES

    if args.role not in ROLES:
        sys.exit(f"--role must be one of {', '.join(ROLES)}")
    username = args.username.strip().lower()
    password = _read_password(args)
    conn = db.connect()
    with conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM users WHERE lower(username) = %s", (username,))
        if cur.fetchone():
            sys.exit(f"{username} exists; use set-password")
        cur.execute(
            "INSERT INTO users (username, display_name, role, password_hash, password_changed_at) "
            "VALUES (%s, %s, %s, %s, now())",
            (username, args.display_name or username, args.role, passwords.hash_password(password)),
        )
        cur.execute(
            "INSERT INTO audit_events (action, target_type, target_id, detail) VALUES ('user.created_cli', 'user', %s, %s)",
            (username, json.dumps({"role": args.role})),
        )
    print(f"created {username} ({args.role})")


def cmd_set_password(args) -> None:
    username = args.username.strip().lower()
    conn = db.connect()
    with conn.cursor() as cur:
        cur.execute("SELECT id, role FROM users WHERE lower(username) = %s", (username,))
        row = cur.fetchone()
    if row is None:
        sys.exit(f"No user {username}. list-users shows who exists.")
    password = _read_password(args)
    with conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE users SET password_hash = %s, password_changed_at = now(), is_active = TRUE WHERE id = %s",
            (passwords.hash_password(password), row[0]),
        )
        cur.execute("DELETE FROM sessions WHERE user_id = %s", (row[0],))
        cur.execute(
            "INSERT INTO audit_events (action, target_type, target_id) VALUES ('user.password_set_cli', 'user', %s)",
            (str(row[0]),),
        )
    print(f"password set for {username} ({row[1]}); sign in at /finances/")


def cmd_list_users(args) -> None:
    conn = db.connect()
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT username, role, is_active, password_hash <> '' AS has_password, last_login_at FROM users ORDER BY id"
        )
        for r in cur.fetchall():
            state = "active" if r["is_active"] else "disabled"
            pw = "password set" if r["has_password"] else "NO PASSWORD (run set-password)"
            print(f"{r['username']:24} {r['role']:7} {state:8} {pw}")


def cmd_new_master_key(args) -> None:
    print(crypto.new_key_b64())


def cmd_reencrypt(args) -> None:
    from ai.config import key_context
    from notify import topic_context
    from simplefin.sync import url_context

    # (table, key column, column, context for a row key): every secret the app stores.
    sealed_columns = [
        ("ai_providers", "id", "api_key_ciphertext", key_context),
        ("simplefin_connections", "id", "access_url_ciphertext", url_context),
        ("notification_subscriptions", "user_id", "topic_ciphertext", topic_context),
    ]
    conn = db.connect()
    n = 0
    with conn, conn.cursor() as cur:
        for table, key, column, context in sealed_columns:
            cur.execute(f"SELECT {key}, {column} FROM {table} WHERE {column} IS NOT NULL")
            for row_id, sealed in cur.fetchall():
                if crypto.version_of(sealed) == crypto.current_version():
                    continue
                plain = crypto.decrypt(sealed, context=context(row_id))
                cur.execute(f"UPDATE {table} SET {column} = %s WHERE {key} = %s",
                            (crypto.encrypt(plain, context=context(row_id)), row_id))
                n += 1
    print(f"re-encrypted {n} secret(s)")


def _notify_user(cur, username: str) -> tuple[int, str]:
    cur.execute("SELECT id, role FROM users WHERE lower(username) = %s", (username.strip().lower(),))
    row = cur.fetchone()
    if row is None:
        sys.exit(f"No user {username}. list-users shows who exists.")
    if row[1] == "viewer":
        sys.exit(f"{username} is a viewer and can't categorize; notifications are for members and admins.")
    return row[0], username.strip().lower()


def cmd_ntfy_topic(args) -> None:
    import notify

    if not 0 <= args.hour <= 23:
        sys.exit("--hour is 0-23")
    conn = db.connect()
    with conn, conn.cursor() as cur:
        user_id, name = _notify_user(cur, args.username)
        topic = notify.subscribe(cur, user_id, args.hour)
        cur.execute(
            "INSERT INTO audit_events (action, actor_id, detail) VALUES ('notifications.topic_created_cli', %s, %s)",
            (user_id, json.dumps({"hour": args.hour})),
        )
    print(f"Subscribe to this topic in the ntfy app on {name}'s phone (server {notify.server()}):\n\n"
          f"  {topic}\n\nIt is shown only now. Whoever knows it can read the notifications.\n"
          f"Then: python cli.py ntfy-test --username {name}")


def cmd_ntfy_off(args) -> None:
    import notify

    conn = db.connect()
    with conn, conn.cursor() as cur:
        user_id, name = _notify_user(cur, args.username)
        print(f"notifications off for {name}" if notify.unsubscribe(cur, user_id) else f"{name} had none")


def cmd_ntfy_test(args) -> None:
    import notify

    conn = db.connect()
    with conn, conn.cursor() as cur:
        user_id, name = _notify_user(cur, args.username)
        sub = notify.subscription(cur, user_id)
        if sub is None:
            sys.exit(f"{name} has no topic: python cli.py ntfy-topic --username {name}")
        try:
            notify.send_test(cur, sub)
        except notify.NotifyError as exc:
            sys.exit(str(exc))
    print("Sent. It doesn't count as today's notice.")


def cmd_export_labels(args) -> None:
    conn = db.connect()
    out = open(args.out, "w", encoding="utf-8") if args.out else sys.stdout
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT l.vendor, l.amount, t.date, t.card_family, l.final_category, l.history, l.fast, l.strong, l.outcome "
            "FROM category_labels l JOIN transactions t ON t.id = l.transaction_id ORDER BY l.decided_at"
        )
        for r in cur.fetchall():
            r["amount"] = float(r["amount"]) if r["amount"] is not None else None
            r["date"] = r["date"].isoformat() if r["date"] else None
            out.write(json.dumps(r) + "\n")
    if args.out:
        out.close()


def _table_digest(cur, table: str) -> tuple[int, str]:
    cur.execute(
        f'SELECT count(*), md5(coalesce(string_agg(md5(x::text), \'\' ORDER BY md5(x::text)), \'\')) FROM "{table}" x'
    )
    return cur.fetchone()


def cmd_verify(args) -> None:
    """Every table in the source, compared by row count and an md5 over all rows."""
    source_url = os.environ.get("SOURCE_DATABASE_URL")
    if not source_url:
        sys.exit("SOURCE_DATABASE_URL is not set")
    src = db.connect(retries=30, url=source_url)
    dst = db.connect(retries=30)
    with src.cursor() as s, dst.cursor() as d:
        s.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' "
                  "AND table_type = 'BASE TABLE' ORDER BY 1")
        tables = [r[0] for r in s.fetchall()]
        bad, rows = 0, 0
        print(f"{'table':32} {'source':>8} {'target':>8}  result")
        for t in tables:
            sn, sh = _table_digest(s, t)
            try:
                dn, dh = _table_digest(d, t)
            except psycopg2.Error:
                dst.rollback()
                dn, dh = -1, ""
            same = sn == dn and sh == dh
            bad += not same
            rows += sn
            print(f"{t:32} {sn:>8} {dn:>8}  {'identical' if same else 'DIFFERENT'}")
    if bad:
        sys.exit(f"{bad} of {len(tables)} tables differ")
    print(f"all {len(tables)} tables identical ({rows} rows)")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="cli.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate")
    p = sub.add_parser("create-user")
    p.add_argument("--username", required=True)
    p.add_argument("--display-name")
    p.add_argument("--role", default="viewer")
    p.add_argument("--password-stdin", action="store_true")
    p = sub.add_parser("set-password")
    p.add_argument("--username", required=True)
    p.add_argument("--password-stdin", action="store_true")
    sub.add_parser("list-users")
    sub.add_parser("new-master-key")
    sub.add_parser("reencrypt")
    p = sub.add_parser("ntfy-topic")
    p.add_argument("--username", required=True)
    p.add_argument("--hour", type=int, default=8)
    p = sub.add_parser("ntfy-off")
    p.add_argument("--username", required=True)
    p = sub.add_parser("ntfy-test")
    p.add_argument("--username", required=True)
    p = sub.add_parser("export-labels")
    p.add_argument("--out")
    sub.add_parser("verify")
    args = parser.parse_args(argv)
    {
        "migrate": cmd_migrate,
        "create-user": cmd_create_user,
        "set-password": cmd_set_password,
        "list-users": cmd_list_users,
        "new-master-key": cmd_new_master_key,
        "reencrypt": cmd_reencrypt,
        "ntfy-topic": cmd_ntfy_topic,
        "ntfy-off": cmd_ntfy_off,
        "ntfy-test": cmd_ntfy_test,
        "export-labels": cmd_export_labels,
        "verify": cmd_verify,
    }[args.command](args)


if __name__ == "__main__":
    main()

r"""Database backup and restore.

Dumps are pg_dump's custom format (compressed, restorable with pg_restore).
The client tools must match the server's major version; the API image ships
the Postgres 17 client.

Restore accepts **only custom-format dumps** and runs them with pg_restore
inside one transaction. Plain SQL is refused: feeding uploaded text to psql
would let a file run psql meta-commands, including `\!`, a shell.
"""

from __future__ import annotations

import os
import re
import subprocess
import uuid
from datetime import datetime, timezone

from psycopg2.extensions import parse_dsn

import config

# Custom-format pg_dump files start with this magic marker.
_PGDMP_MAGIC = b"PGDMP"

# Filenames we generate / accept. Locked down so a label can't smuggle path
# separators or other surprises into a filename.
_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_LABEL_RE = re.compile(r"[^A-Za-z0-9-]+")


def backup_dir() -> str:
    return config.settings.backup_dir


def _dsn() -> dict:
    return parse_dsn(config.settings.database_url)


def _env_with_password():
    """Subprocess env carrying the password via PGPASSWORD (never argv)."""
    env = dict(os.environ)
    env.pop("DATABASE_URL", None)
    password = _dsn().get("password")
    if password:
        env["PGPASSWORD"] = password
    return env


def _conn_args():
    d = _dsn()
    args = ["-h", d.get("host", "localhost"), "-p", str(d.get("port", "5432")), "-U", d.get("user", "finances")]
    return args


def _dbname() -> str:
    return _dsn().get("dbname", "finances")


def ensure_backup_dir():
    """Create the backup directory if it does not yet exist. Returns its path."""
    os.makedirs(backup_dir(), exist_ok=True)
    return backup_dir()


def _resolve_in_backup_dir(filename):
    """Resolve ``filename`` to an absolute path that MUST live inside backup_dir().

    Guards against path traversal (``../``, absolute paths, etc.). Raises
    ValueError if the name is unsafe or escapes the backup directory.
    """
    if not filename or not _SAFE_NAME_RE.match(filename):
        raise ValueError("Invalid backup filename")

    base = os.path.abspath(backup_dir())
    target = os.path.abspath(os.path.join(base, filename))
    # commonpath raises on differing drives; guard with prefix check too.
    if os.path.commonpath([base, target]) != base:
        raise ValueError("Backup filename escapes backup directory")
    return target


def _timestamp():
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def create_backup(label=None):
    """Create a custom-format pg_dump in backup_dir().

    ``label`` (e.g. "auto", "pre-restore") is sanitized and embedded in the
    filename. Writes to a ``.tmp`` file then atomically renames into place so a
    crashed/partial dump never appears in the backups list.

    Returns ``{filename, size_bytes, created_at}``.
    """
    ensure_backup_dir()

    clean_label = ""
    if label:
        clean_label = _LABEL_RE.sub("-", label).strip("-")

    # Short random suffix so two backups taken in the same second (e.g. a manual
    # backup right after a scheduled one) don't collide on filename and silently
    # overwrite each other.
    suffix = uuid.uuid4().hex[:6]
    name = f"finances_{_timestamp()}"
    if clean_label:
        name += f"_{clean_label}"
    name += f"_{suffix}.dump"

    final_path = _resolve_in_backup_dir(name)
    tmp_path = final_path + ".tmp"

    cmd = [
        "pg_dump",
        *_conn_args(),
        "-d", _dbname(),
        "-Fc",            # custom (compressed, restorable with pg_restore)
        "--no-owner",
        "--no-privileges",
        "-f", tmp_path,
    ]

    try:
        subprocess.run(cmd, env=_env_with_password(), check=True, capture_output=True, timeout=600)
    except subprocess.CalledProcessError as e:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        stderr = e.stderr.decode("utf-8", "replace") if e.stderr else ""
        raise RuntimeError(f"pg_dump failed: {stderr.strip() or e}") from e

    os.replace(tmp_path, final_path)

    stat = os.stat(final_path)
    return {
        "filename": name,
        "size_bytes": stat.st_size,
        "created_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
    }


def is_custom_dump(path) -> bool:
    with open(path, "rb") as f:
        return f.read(5).startswith(_PGDMP_MAGIC)


def _pg_restore(path):
    cmd = [
        "pg_restore",
        *_conn_args(),
        "-d", _dbname(),
        "--no-owner",
        "--no-privileges",
        "--single-transaction",
        "--exit-on-error",
        path,
    ]
    try:
        subprocess.run(cmd, env=_env_with_password(), check=True, capture_output=True, timeout=600)
    except subprocess.CalledProcessError as e:
        stderr = e.stderr.decode("utf-8", "replace") if e.stderr else ""
        raise RuntimeError(f"pg_restore failed: {stderr.strip()[:2000] or e}") from e


def _empty_schema():
    from scripts import db

    db.reset_pool()  # idle pooled connections would only be in the way
    conn = db.connect()
    try:
        with conn.cursor() as cur:
            cur.execute("DROP SCHEMA public CASCADE")
            cur.execute("CREATE SCHEMA public")
        conn.commit()
    finally:
        conn.close()


def restore_backup(path, *, safety_path=None):
    """Replace the whole database with a custom-format dump.

    The public schema is emptied first, so nothing of the current version
    survives next to an older dump's tables; the migrations then bring the
    restored data forward to this version. If pg_restore fails, the safety
    dump taken just before is restored the same way.
    """
    if not os.path.isfile(path):
        raise ValueError("Restore file does not exist")
    if not is_custom_dump(path):
        raise ValueError("Only custom-format dumps (pg_dump -Fc, .dump) can be restored")
    _empty_schema()
    try:
        _pg_restore(path)
    except Exception:
        if safety_path:
            _empty_schema()
            _pg_restore(safety_path)
        raise
    return {"status": "restored", "format": "custom"}


def list_backups():
    """List server-side backups, newest first.

    Returns list of ``{filename, size_bytes, created_at, is_auto}``.
    """
    ensure_backup_dir()
    entries = []
    for name in os.listdir(backup_dir()):
        full = os.path.join(backup_dir(), name)
        if not os.path.isfile(full):
            continue
        if name.endswith(".tmp"):
            continue
        if not name.endswith(".dump"):
            continue
        stat = os.stat(full)
        entries.append({
            "filename": name,
            "size_bytes": stat.st_size,
            "created_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
            "is_auto": "_auto" in name,
        })
    entries.sort(key=lambda e: e["created_at"], reverse=True)
    return entries


def get_backup_path(filename):
    """Validate ``filename`` and return its absolute path if it exists.

    Raises ValueError for unsafe names; FileNotFoundError if missing.
    """
    path = _resolve_in_backup_dir(filename)
    if not os.path.isfile(path):
        raise FileNotFoundError(filename)
    return path


def delete_backup(filename):
    """Delete a server-side backup by name. Returns True if removed."""
    path = _resolve_in_backup_dir(filename)
    if os.path.isfile(path):
        os.remove(path)
        return True
    return False


def prune_backups(keep_n):
    """Keep the ``keep_n`` newest backups, deleting older ones.

    Returns the list of deleted filenames. A non-positive ``keep_n`` is treated
    as "keep everything" (no pruning).
    """
    try:
        keep_n = int(keep_n)
    except (TypeError, ValueError):
        return []
    if keep_n <= 0:
        return []

    backups = list_backups()  # newest first
    deleted = []
    for entry in backups[keep_n:]:
        if delete_backup(entry["filename"]):
            deleted.append(entry["filename"])
    return deleted

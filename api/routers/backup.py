"""Backups for admins: list, create, download, delete, restore.

A dump holds everything, the users table included, so every route here is
admin-only. Restore additionally asks for the admin's current password: a
stolen session alone cannot replace the database.
"""

from __future__ import annotations

import logging
import os
import tempfile

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from psycopg2.extras import RealDictCursor
from starlette.concurrency import run_in_threadpool

import config
from scripts import backup as backup_engine
from scripts import db
from scripts.db import get_db_connection
from security import audit, passwords
from security.deps import ADMIN, current_user

log = logging.getLogger("finances.backup")
router = APIRouter()

MAX_RESTORE_BYTES = 500 * 1024 * 1024


def _backup_retention():
    from routers.settings import get_setting

    conn = db.connect()
    try:
        with conn.cursor() as cur:
            return get_setting(cur, "backup.retention", 14)
    finally:
        conn.close()


def _audit(action: str, request: Request, user: dict, detail: dict | None = None, success: bool = True):
    conn = db.connect()
    try:
        with conn.cursor() as cur:
            audit.record(cur, action, request=request, actor_id=user["id"], detail=detail, success=success)
        conn.commit()
    finally:
        conn.close()


@router.get("/backup/list", dependencies=[ADMIN])
def list_backups():
    try:
        return {"backups": backup_engine.list_backups()}
    except OSError:
        log.exception("listing backups failed")
        raise HTTPException(status_code=500, detail="Failed to list backups")


@router.post("/backup/create", dependencies=[ADMIN])
def create_backup(request: Request, user: dict = Depends(current_user)):
    try:
        meta = backup_engine.create_backup(label="manual")
    except Exception:
        log.exception("backup failed")
        raise HTTPException(status_code=500, detail="Backup failed; see the API log")
    try:
        backup_engine.prune_backups(_backup_retention())
    except Exception:
        log.exception("backup created but prune failed")
    _audit("backup.created", request, user, {"filename": meta["filename"]})
    return {"status": "created", **meta}


@router.get("/backup/download/{filename}", dependencies=[ADMIN])
def download_backup(filename: str, request: Request, user: dict = Depends(current_user)):
    try:
        path = backup_engine.get_backup_path(filename)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid backup filename")
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Backup not found")
    _audit("backup.downloaded", request, user, {"filename": filename})
    return FileResponse(path, media_type="application/octet-stream", filename=filename)


@router.get("/backup/export", dependencies=[ADMIN])
def export_backup(request: Request, user: dict = Depends(current_user)):
    """A fresh dump, kept on the server and sent to the browser."""
    try:
        meta = backup_engine.create_backup(label="export")
        path = backup_engine.get_backup_path(meta["filename"])
    except Exception:
        log.exception("export failed")
        raise HTTPException(status_code=500, detail="Export failed; see the API log")
    try:
        backup_engine.prune_backups(_backup_retention())
    except Exception:
        log.exception("export created but prune failed")
    _audit("backup.exported", request, user, {"filename": meta["filename"]})
    return FileResponse(path, media_type="application/octet-stream", filename=meta["filename"])


def _restore(tmp_path: str, safety_path: str, operator: dict) -> dict:
    """Restore, migrate, and make sure the operator can still sign in."""
    from migrations import migrate

    backup_engine.restore_backup(tmp_path, safety_path=safety_path)
    conn = db.connect()
    try:
        ran = migrate(conn)
        operator_reseeded = False
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # An older dump may not know this admin, or (from before argon2id)
            # may hold no usable password for them: put them back as an admin
            # with the password they have now, so they are not locked out.
            cur.execute("SELECT id, password_hash FROM users WHERE lower(username) = lower(%s)", (operator["username"],))
            row = cur.fetchone()
            if row is None:
                cur.execute(
                    "INSERT INTO users (username, display_name, role, password_hash, password_changed_at) "
                    "VALUES (%s, %s, 'admin', %s, now())",
                    (operator["username"], operator["display_name"], operator["password_hash"]),
                )
                operator_reseeded = True
            elif not row["password_hash"]:
                cur.execute(
                    "UPDATE users SET password_hash = %s, role = 'admin', is_active = TRUE WHERE id = %s",
                    (operator["password_hash"], row["id"]),
                )
                operator_reseeded = True
            # The restored data numbers users its own way: find them again.
            cur.execute("SELECT id FROM users WHERE lower(username) = lower(%s)", (operator["username"],))
            operator_id = cur.fetchone()["id"]
        conn.commit()
        # The restored settings may place the jobs elsewhere.
        from routers.settings import apply_schedule_and_reschedule

        apply_schedule_and_reschedule(conn)
        return {"migrations": ran, "operator_reseeded": operator_reseeded, "operator_id": operator_id}
    finally:
        conn.close()


@router.post("/backup/restore", dependencies=[ADMIN])
async def restore_backup(
    request: Request,
    file: UploadFile = File(...),
    current_password: str = Form(..., max_length=passwords.MAX_LENGTH + 1),
    user: dict = Depends(current_user),
    conn=Depends(get_db_connection),
):
    """Replace the database with an uploaded custom-format dump.

    A safety dump of the current state is taken first; if the restore fails it
    is put back automatically, and its name is returned either way.
    """
    if config.settings.demo:
        raise HTTPException(status_code=403, detail="Restore is disabled in the demo")
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT username, display_name, password_hash FROM users WHERE id = %s", (user["id"],))
        operator = cur.fetchone()
    conn.rollback()
    if not operator or not passwords.verify_password(operator["password_hash"], current_password):
        _audit("backup.restore_denied", request, user, success=False)
        raise HTTPException(status_code=403, detail="Current password is incorrect")

    contents = await file.read(MAX_RESTORE_BYTES + 1)
    if not contents:
        raise HTTPException(status_code=422, detail="The uploaded file is empty.")
    if len(contents) > MAX_RESTORE_BYTES:
        raise HTTPException(status_code=413, detail="File too large (max 500 MB).")
    if not contents.startswith(b"PGDMP"):
        raise HTTPException(
            status_code=422,
            detail="Only custom-format dumps (.dump, made by this app or pg_dump -Fc) can be restored.",
        )

    try:
        safety = await run_in_threadpool(backup_engine.create_backup, "pre-restore")
    except Exception:
        log.exception("pre-restore safety backup failed")
        raise HTTPException(status_code=500, detail="Aborted: the safety backup of the current data failed")

    backup_engine.ensure_backup_dir()
    fd, tmp_path = tempfile.mkstemp(suffix=".dump", dir=backup_engine.backup_dir())
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(contents)
        safety_path = backup_engine.get_backup_path(safety["filename"])
        try:
            result = await run_in_threadpool(_restore, tmp_path, safety_path, operator)
        except Exception:
            log.exception("restore failed")
            _audit("backup.restore_failed", request, user, {"safety_backup": safety["filename"]}, success=False)
            raise HTTPException(
                status_code=500,
                detail=f"Restore failed; your data was put back from the safety backup '{safety['filename']}'.",
            )
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    _audit("backup.restored", request, {"id": result["operator_id"]},
           {"from": (file.filename or "")[:120], "safety_backup": safety["filename"]})
    return {
        "status": "restored",
        "format": "custom",
        "migrations": result["migrations"],
        "safety_backup": safety["filename"],
        "reauth_required": True,
        "operator_reseeded": result["operator_reseeded"],
        "message": (
            f"Database restored from '{file.filename}'. A safety backup of the previous state was saved as "
            f"'{safety['filename']}'. You'll be signed out; sign in again to continue."
        ),
    }


@router.delete("/backup/{filename}", dependencies=[ADMIN])
def delete_backup(filename: str, request: Request, user: dict = Depends(current_user)):
    try:
        removed = backup_engine.delete_backup(filename)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid backup filename")
    if not removed:
        raise HTTPException(status_code=404, detail="Backup not found")
    _audit("backup.deleted", request, user, {"filename": filename})
    return {"status": "deleted", "filename": filename}


@router.post("/backup/reschedule", dependencies=[ADMIN])
def reschedule_backup():
    """Re-read the backup.* settings and reschedule the job."""
    try:
        from scheduler import reschedule_backup_job

        reschedule_backup_job()
        return {"status": "rescheduled"}
    except Exception:
        log.exception("rescheduling backups failed")
        return {"status": "error", "detail": "Rescheduling failed; see the API log"}

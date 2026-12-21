"""Background jobs inside the API process (one replica).

- Scheduled database backups, as configured in Settings (backup.*).
- The overnight AI pass: every 15 minutes, it runs if inside the window.
- Expired sessions are pruned hourly.
- Card transactions are fetched from SimpleFIN daily (a no-op with no connection).
- Hourly, phone notifications for whoever chose that hour (notify.py).

The monthly email report is not here: it is a CronJob (report_job.py) with
its own image, because it needs a headless browser.
"""

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

import config
from scripts import db
from scripts.db import get_db_connection_direct

log = logging.getLogger("finances.scheduler")

# Create scheduler instance
scheduler = BackgroundScheduler(timezone=config.settings.timezone)


def _cron(**fields) -> CronTrigger:
    """A CronTrigger in the app's TIMEZONE. APScheduler 3 gives a trigger
    built on its own the machine's zone (UTC in the container), not the
    scheduler's, so every cron trigger is made here."""
    return CronTrigger(timezone=config.settings.timezone, **fields)

# Map "0..6" (Mon..Sun, as stored in settings) to APScheduler day_of_week tokens.
_WEEKDAY_TOKENS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']


def _read_backup_settings():
    """Read the backup.* schedule presets from the settings table.

    Returns a dict with enabled/frequency/hour/dayOfWeek/retention, falling back
    to the registered defaults. Uses a direct connection (non-FastAPI context).
    """
    from routers.settings import get_setting

    conn = get_db_connection_direct()
    try:
        with conn.cursor() as cur:
            return {
                "enabled": get_setting(cur, "backup.enabled"),
                "frequency": get_setting(cur, "backup.frequency"),
                "hour": get_setting(cur, "backup.hour"),
                "dayOfWeek": get_setting(cur, "backup.dayOfWeek"),
                "retention": get_setting(cur, "backup.retention"),
            }
    finally:
        conn.close()


def run_scheduled_backup():
    """Create an automatic database backup, then prune to the retention count.

    Re-reads settings on each run so an enable/disable toggle takes effect even
    between reschedules. Safe to call from APScheduler (synchronous).
    """
    from scripts import backup as backup_engine

    try:
        cfg = _read_backup_settings()
    except Exception as e:
        log.info(f"Scheduled backup skipped - could not read settings: {str(e)}")
        return

    if not cfg.get("enabled"):
        log.info("Scheduled backup skipped - backups disabled in settings")
        return

    try:
        meta = backup_engine.create_backup(label="auto")
        log.info(f"Scheduled backup created: {meta['filename']} ({meta['size_bytes']} bytes)")
    except Exception as e:
        log.info(f"Scheduled backup failed: {str(e)}")
        return

    try:
        deleted = backup_engine.prune_backups(cfg.get("retention", 14))
        if deleted:
            log.info(f"Pruned {len(deleted)} old backup(s): {', '.join(deleted)}")
    except Exception as e:
        log.info(f"Backup prune failed: {str(e)}")


def _backup_cron_trigger(cfg):
    """Build a CronTrigger from backup settings (daily or weekly at the hour)."""
    try:
        hour = int(cfg.get("hour", 3))
    except (TypeError, ValueError):
        hour = 3

    if cfg.get("frequency") == "weekly":
        try:
            dow = int(cfg.get("dayOfWeek", 0))
        except (TypeError, ValueError):
            dow = 0
        dow = max(0, min(6, dow))
        return _cron(day_of_week=_WEEKDAY_TOKENS[dow], hour=hour, minute=0)
    # Default: daily
    return _cron(hour=hour, minute=0)


def _schedule_backup_job():
    """(Re)register the scheduled-backup job from current settings.

    Removes any existing job first; only re-adds it when backups are enabled.
    Assumes the scheduler has been started.
    """
    # Drop any existing job so a disabled/changed schedule is reflected.
    existing = scheduler.get_job('scheduled_backup')
    if existing:
        scheduler.remove_job('scheduled_backup')

    try:
        cfg = _read_backup_settings()
    except Exception as e:
        log.info(f"Could not schedule backup job - settings unavailable: {str(e)}")
        return

    if not cfg.get("enabled"):
        log.info("Scheduled backups disabled in settings - no backup job registered")
        return

    scheduler.add_job(
        run_scheduled_backup,
        _backup_cron_trigger(cfg),
        id='scheduled_backup',
        name='Automated Database Backup',
        replace_existing=True,
    )
    log.info(
        f"Scheduled backup job registered: {cfg.get('frequency')} "
        f"at {cfg.get('hour')}:00 (retention {cfg.get('retention')})"
    )


def reschedule_backup_job():
    """Re-read backup settings and reschedule the job live.

    Called from the settings PATCH handler and POST /backup/reschedule.
    """
    if not config.settings.scheduler_enabled or config.settings.demo or not scheduler.running:
        return
    _schedule_backup_job()


def run_ai_refine():
    """The overnight category pass; a no-op outside its window."""
    from ai import suggestions

    conn = db.connect()
    try:
        result = suggestions.refine(conn)
        if result.get("model"):
            log.info("overnight categorize: %s suggestion(s)", result["model"])
    except Exception:
        log.exception("overnight categorize failed")
    finally:
        conn.close()


def prune_sessions():
    from security import sessions

    conn = db.connect()
    try:
        with conn.cursor() as cur:
            sessions.prune(cur)
        conn.commit()
    except Exception:
        log.exception("pruning sessions failed")
    finally:
        conn.close()


def run_simplefin_sync():
    """The daily fetch of posted card transactions."""
    from simplefin import sync

    conn = db.connect()
    try:
        summary = sync.run_scheduled(conn)
        log.info(
            "simplefin sync: %s new transaction(s), %s error(s)%s",
            summary["inserted"], len(summary["errors"]),
            f", skipped: {summary['skipped']}" if summary["skipped"] else "",
        )
    except Exception:
        log.exception("simplefin sync failed")
    finally:
        conn.close()


def run_notifications():
    """Each person's daily "new transactions to categorize", at their hour."""
    import notify

    conn = db.connect()
    try:
        summary = notify.run_due(conn)
        if summary["sent"] or summary["errors"]:
            log.info("notifications: %s sent, %s failed", summary["sent"], summary["errors"])
    except Exception:
        log.exception("notifications failed")
    finally:
        conn.close()


def _schedule_notifications_job():
    # Minute 45: after the SimpleFIN fetch (minute 20 by default) and its
    # category rules, so a notice counts only what still needs a person.
    scheduler.add_job(run_notifications, _cron(minute=45), id="notifications",
                      name="run_notifications", replace_existing=True)


def start_scheduler():
    if config.settings.demo:
        log.info("scheduler: demo mode, only the nightly reset runs")
        import demo

        scheduler.add_job(demo.reset, _cron(hour=4, minute=0), id="demo_reset", replace_existing=True)
        scheduler.start()
        return
    scheduler.add_job(run_ai_refine, IntervalTrigger(minutes=15), id="ai_refine", replace_existing=True)
    scheduler.add_job(prune_sessions, IntervalTrigger(hours=1), id="prune_sessions", replace_existing=True)
    hour = max(0, min(23, config.settings.simplefin_sync_hour))
    scheduler.start()
    _schedule_simplefin_job()
    _schedule_backup_job()
    _schedule_notifications_job()


def _schedule_simplefin_job():
    s = config.settings
    hour = max(0, min(23, s.simplefin_sync_hour))
    minute = max(0, min(59, s.simplefin_sync_minute))
    scheduler.add_job(run_simplefin_sync, _cron(hour=hour, minute=minute), id="simplefin_sync",
                      name="run_simplefin_sync", replace_existing=True)
    log.info("SimpleFIN sync registered: daily at %02d:%02d %s", hour, minute, s.timezone)


def reschedule_all():
    """Re-place every cron job after the time zone or the sync time changed."""
    if not config.settings.scheduler_enabled or config.settings.demo or not scheduler.running:
        return
    _schedule_simplefin_job()
    _schedule_backup_job()
    _schedule_notifications_job()


def stop_scheduler():
    try:
        scheduler.shutdown(wait=False)
    except Exception:
        log.exception("stopping the scheduler failed")

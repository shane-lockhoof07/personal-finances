"""Scheduled jobs run at the configured hour in TIMEZONE, not the machine's."""

from datetime import datetime
from zoneinfo import ZoneInfo

import config
import scheduler


def test_cron_triggers_use_the_app_time_zone(monkeypatch):
    monkeypatch.setattr(config.settings, "timezone", "America/Denver")
    denver = ZoneInfo("America/Denver")
    after = datetime(2026, 12, 9, 0, 0, tzinfo=denver)

    sync = scheduler._cron(hour=5, minute=20)
    assert sync.get_next_fire_time(None, after) == datetime(2026, 12, 9, 5, 20, tzinfo=denver)

    backup = scheduler._backup_cron_trigger({"frequency": "weekly", "dayOfWeek": 0, "hour": 3})
    assert str(backup.timezone) == "America/Denver"

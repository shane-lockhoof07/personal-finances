"""Scheduled jobs run at the configured hour in TIMEZONE, not the machine's."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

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


@pytest.fixture()
def schedule(monkeypatch):
    """The running schedule values, put back afterwards; reschedules recorded."""
    s = config.settings
    for name in ("timezone", "simplefin_sync_hour", "simplefin_sync_minute"):
        monkeypatch.setattr(s, name, getattr(s, name))
    calls = []
    monkeypatch.setattr(scheduler, "reschedule_all", lambda: calls.append(True))
    return calls


def test_an_admin_sets_the_time_zone_and_sync_time(admin, schedule):
    r = admin.patch("/settings", json={"general.timezone": "America/Denver",
                                       "simplefin.syncHour": 6, "simplefin.syncMinute": 45})
    assert r.status_code == 200
    assert (config.settings.timezone, config.settings.simplefin_sync_hour,
            config.settings.simplefin_sync_minute) == ("America/Denver", 6, 45)
    assert schedule == [True]
    page = admin.get("/admin/simplefin").json()
    assert (page["timezone"], page["sync_hour"], page["sync_minute"]) == ("America/Denver", 6, 45)

    # Cleared, they fall back to the deployment's settings.
    r = admin.patch("/settings", json={"general.timezone": None, "simplefin.syncHour": None,
                                       "simplefin.syncMinute": None})
    assert r.status_code == 200
    s = config.settings
    assert (s.timezone, s.simplefin_sync_hour, s.simplefin_sync_minute) == \
        (s.deploy_timezone, s.deploy_sync_hour, s.deploy_sync_minute)


@pytest.mark.parametrize("body", [
    {"general.timezone": "Mars/Olympus"},
    {"general.timezone": 5},
    {"simplefin.syncHour": 24},
    {"simplefin.syncHour": "5"},
    {"simplefin.syncMinute": -1},
    {"simplefin.syncMinute": True},
])
def test_unusable_schedule_values_are_refused(admin, schedule, body):
    before = config.settings.timezone
    assert admin.patch("/settings", json=body).status_code == 400
    assert config.settings.timezone == before and schedule == []


def test_only_an_admin_moves_the_schedule(member, schedule):
    assert member.patch("/settings", json={"simplefin.syncHour": 6}).status_code == 403
    assert member.patch("/settings", json={"general.timezone": "UTC"}).status_code == 403

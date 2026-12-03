"""Demo mode builds a usable household and refuses the dangerous routes."""

from __future__ import annotations

import config
import demo
from conftest import Client


def test_demo_household(app, conn, monkeypatch):
    monkeypatch.setattr(config.settings, "demo", True)
    monkeypatch.setattr(config.settings, "demo_password", "try-the-demo")
    demo.reset()
    c = Client(app, raise_server_exceptions=False)
    status = c.get("/auth/status").json()
    assert status["demo"] and {a["username"] for a in status["demo_accounts"]} == {"jordan", "alex", "guest"}
    assert c.post("/auth/login", json={"username": "jordan", "password": "try-the-demo"}).status_code == 200
    for path in ("/budget", "/spending/thismonth", "/networth", "/moneyschedule", "/networth/stockvesting",
                 "/balance-sheet", "/income", "/rent", "/moneytransfers", "/spending/yeartodate"):
        assert c.get(path).status_code == 200, path
    pending = c.get("/transactions/uncategorized").json()["transactions"]
    assert pending, "the newest week is left to categorize"
    assert any(t["suggestions"].get("best") for t in pending)
    assert any(not t["suggestions"] for t in pending)  # new vendors: only a model could help
    # Dangerous routes are off.
    assert c.patch("/auth/account", json={"current_password": "try-the-demo", "new_password": "x" * 12}).status_code == 403
    r = c.post("/backup/restore", files={"file": ("x.dump", b"PGDMP", "application/octet-stream")},
               data={"current_password": "try-the-demo"})
    assert r.status_code == 403
    r = c.post("/admin/ai/providers", json={"name": "x", "kind": "anthropic", "api_key": "k" * 20})
    assert r.status_code == 403


def test_monthly_report_on_demo_data(app, conn, monkeypatch):
    monkeypatch.setattr(config.settings, "demo", True)
    monkeypatch.setattr(config.settings, "demo_password", "try-the-demo")
    demo.reset()
    c = Client(app, raise_server_exceptions=False)
    c.post("/auth/login", json={"username": "guest", "password": "try-the-demo"})
    import calendar
    from datetime import date

    last = date.today().replace(day=1).toordinal() - 1
    d = date.fromordinal(last)
    r = c.get(f"/reports/monthly/{calendar.month_name[d.month]}/{d.year}")
    assert r.status_code == 200, r.text
    assert r.json()["coast_fire"]["nest_egg_needed"]

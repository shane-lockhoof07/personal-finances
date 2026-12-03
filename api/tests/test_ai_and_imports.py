"""Statement imports and category suggestions (history, a fake model)."""

from __future__ import annotations

import os

import pytest

import config
from ai import config as ai_config
from ai.providers import ProviderError, Result, Usage
from conftest import add_transaction

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "discover.csv")
FAKE_KEY = "sk-ant-api-test-key-000000000000wxyz"  # gitleaks:allow (fake)


def _categories(conn, *names):
    with conn.cursor() as cur:
        for i, n in enumerate(names, 1):
            cur.execute("INSERT INTO categories (name, rank) VALUES (%s, %s)", (n, i))


def test_upload_parses_only_that_file_and_reading_never_parses(member, conn):
    os.makedirs(config.settings.imports_dir, exist_ok=True)
    # A file dropped in the folder is not parsed by a GET...
    with open(os.path.join(config.settings.imports_dir, "discover.csv"), "w") as f:
        f.write(open(FIXTURE).read())
    assert member.get("/transactions/uncategorized").json()["transactions"] == []
    # ...but by an explicit scan.
    assert member.post("/transactions/scan").json()["added"] == 3
    # Uploading the same statement again adds nothing.
    with open(FIXTURE, "rb") as f:
        r = member.post("/transactions/upload", files={"file": ("statement.csv", f, "text/csv")})
    assert r.status_code == 200, r.text
    assert r.json()["card_type"] == "discover" and r.json()["added"] == 0


def test_upload_rejects_binary_and_other_types(member):
    r = member.post("/transactions/upload", files={"file": ("x.csv", b"\x00\x01\x02PK", "text/csv")})
    assert r.status_code == 422
    r = member.post("/transactions/upload", files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 422


def test_viewer_cannot_categorize(viewer, conn):
    add_transaction(conn, "t1", "CORNER CAFE", 5)
    assert viewer.post("/transactions", json={"id": "t1", "category": "coffee"}).status_code == 403


def test_history_suggests_the_vendors_last_category_and_labels_record_the_outcome(member, conn):
    _categories(conn, "coffee", "groceries")
    add_transaction(conn, "old", "CORNER CAFE #1042 SPRINGFIELD", 5, "coffee", "2026-10-01")
    add_transaction(conn, "new", "CORNER CAFE #77 SHELBYVILLE", 6, "", "2026-11-02")
    add_transaction(conn, "unknown", "SOMETHING NEW", 9, "", "2026-11-02")
    member.post("/transactions/suggest")
    rows = {t["id"]: t for t in member.get("/transactions/uncategorized").json()["transactions"]}
    assert rows["new"]["suggestions"]["best"]["category"] == "coffee"
    assert rows["new"]["suggestions"]["history"]["reason"] == "similar vendor as before"
    assert rows["unknown"]["suggestions"] == {}  # AI is off: no model ran
    assert member.post("/transactions", json={"id": "new", "category": "groceries"}).status_code == 200
    with conn.cursor() as cur:
        cur.execute("SELECT history, final_category, outcome FROM category_labels WHERE transaction_id = 'new'")
        assert cur.fetchone() == ("coffee", "groceries", "corrected")


class FakeProvider:
    calls = 0

    def __init__(self, answer):
        self.answer = answer

    def call(self, model, request):
        FakeProvider.calls += 1
        assert "CORNER" not in request.system
        # The model sees vendor, amount, date and card, and the category list.
        assert "SOMETHING NEW" in request.prompt and "- groceries" in request.prompt
        return Result(data=self.answer, usage=Usage(100_000, 50_000), model=model)

    def test(self, model):
        return None


@pytest.fixture()
def ai_on(admin, conn, monkeypatch):
    r = admin.post("/admin/ai/providers", json={"name": "Anthropic", "kind": "anthropic", "api_key": FAKE_KEY})
    assert r.status_code == 201
    pid = r.json()["id"]
    r = admin.put("/admin/ai/routes/categorize", json={
        "enabled": True, "policy": "fast_then_refine", "fast_provider_id": pid, "fast_model": "claude-haiku-5-5",
        "strong_provider_id": pid, "strong_model": "claude-sonnet-5-5", "refine_window": "01:00-05:00",
        "default_user_monthly_usd": 1, "overnight_monthly_usd": 1,
    })
    assert r.status_code == 200, r.text
    FakeProvider.calls = 0
    return pid


def test_keys_are_stored_sealed_and_never_returned(admin, conn, ai_on):
    with conn.cursor() as cur:
        cur.execute("SELECT api_key_ciphertext, key_last4 FROM ai_providers")
        sealed, last4 = cur.fetchone()
    assert FAKE_KEY not in sealed and sealed.startswith("v1.") and last4 == "wxyz"
    body = admin.get("/admin/ai").text
    assert FAKE_KEY not in body and "v1." not in body
    events = admin.get("/admin/audit").text
    assert FAKE_KEY not in events


def test_a_private_base_url_is_refused(admin):
    r = admin.post("/admin/ai/providers", json={"name": "Local", "kind": "openai_compatible",
                                                "base_url": "http://192.168.1.5:11434/v1"})
    assert r.status_code == 400


def test_fast_model_suggests_only_known_categories_and_spend_stops_it(member, conn, ai_on, monkeypatch):
    _categories(conn, "coffee", "groceries")
    add_transaction(conn, "a", "SOMETHING NEW", 9)
    add_transaction(conn, "b", "ANOTHER NEW", 3)
    answer = {"suggestions": [
        {"index": 0, "category": "groceries", "confidence": 0.9, "reason": "food"},
        {"index": 1, "category": "made-up", "confidence": 0.9, "reason": "?"},
    ]}
    monkeypatch.setattr(ai_config, "provider_for", lambda *a: FakeProvider(answer))
    out = member.post("/transactions/suggest").json()
    assert out["model"] == 1 and out["error"] is None
    rows = {t["id"]: t for t in member.get("/transactions/uncategorized").json()["transactions"]}
    assert rows["a"]["suggestions"]["fast"]["category"] == "groceries"
    assert "fast" not in rows["b"]["suggestions"]  # a category the ledger lacks is dropped
    # 100k in + 50k out on Haiku 5.5 is $0.035; push the user over $1 and the next call never happens.
    with conn.cursor() as cur:
        cur.execute("UPDATE ai_calls SET est_cost_usd = 2")
    calls = FakeProvider.calls
    out = member.post("/transactions/suggest").json()
    assert out["error"] == "over_limit" and FakeProvider.calls == calls
    assert member.get("/ai/usage").json()["spent_usd"] == 2.0


def test_overnight_pass_rechecks_fast_suggestions(admin, member, conn, ai_on, monkeypatch):
    _categories(conn, "coffee", "groceries")
    add_transaction(conn, "a", "SOMETHING NEW", 9)
    monkeypatch.setattr(ai_config, "provider_for", lambda *a: FakeProvider(
        {"suggestions": [{"index": 0, "category": "groceries", "confidence": 0.6, "reason": "x"}]}))
    member.post("/transactions/suggest")
    monkeypatch.setattr(ai_config, "provider_for", lambda *a: FakeProvider(
        {"suggestions": [{"index": 0, "category": "coffee", "confidence": 0.8, "reason": "y"}]}))
    assert admin.post("/admin/ai/refine-now").json()["model"] == 1
    best = member.get("/transactions/uncategorized").json()["transactions"][0]["suggestions"]["best"]
    assert best["category"] == "coffee" and best["source"] == "strong"
    with conn.cursor() as cur:
        cur.execute("SELECT user_id, tier FROM ai_calls ORDER BY id")
        assert [r[1] for r in cur.fetchall()] == ["fast", "strong"]


def test_provider_errors_are_recorded_not_raised(member, conn, ai_on, monkeypatch):
    _categories(conn, "coffee")
    add_transaction(conn, "a", "SOMETHING NEW", 9)

    class Broken:
        def call(self, model, request):
            raise ProviderError("auth")

    monkeypatch.setattr(ai_config, "provider_for", lambda *a: Broken())
    assert member.post("/transactions/suggest").json()["error"] == "auth"
    with conn.cursor() as cur:
        cur.execute("SELECT ok, error_class FROM ai_calls")
        assert cur.fetchone() == (False, "auth")

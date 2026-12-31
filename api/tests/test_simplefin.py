"""SimpleFIN linking and sync, against a fake SimpleFIN server
(httpx.MockTransport).

The response shapes follow the SimpleFIN protocol (version 2) and what the
SimpleFIN Bridge demo returns: top-level errlist/connections/accounts,
transactions with posted/transacted_at epochs, signed amounts (positive is
money in), the bank's own text in `memo` beside a cleaned-up `description`.
"""

from __future__ import annotations

import base64
from datetime import date, datetime, time, timedelta, timezone

import httpx
import pytest

import config
from routers import simplefin_admin
from security import crypto, logscrub
from simplefin import client as sf_client
from simplefin import sync as sf_sync

from conftest import add_transaction

HOST = "bridge.test"
USER, PASSWORD = "user1", "s3cretpass"
ACCESS_URL = f"https://{USER}:{PASSWORD}@{HOST}/simplefin"
CLAIM_URL = f"https://{HOST}/simplefin/claim/TOKEN1"
SETUP_TOKEN = base64.b64encode(CLAIM_URL.encode()).decode()
CARD, CHECKING = "ACT-card-1", "ACT-chk-1"
CONN = {CARD: "CON-amex", CHECKING: "CON-other"}  # two bank logins


def ago(days: int) -> date:
    return sf_sync.today() - timedelta(days=days)


def epoch(d: date, hour: int = 12) -> int:
    return int(datetime.combine(d, time(hour), tzinfo=timezone.utc).timestamp())


def txn(tid, days_ago, amount, memo, description=None, pending=False):
    d = ago(days_ago)
    return {
        "id": tid, "posted": 0 if pending else epoch(d) + 86400, "transacted_at": epoch(d),
        "amount": amount, "description": description or memo.title(), "payee": description or memo.title(),
        "memo": memo, "pending": pending,
    }


class FakeSimpleFin:
    def __init__(self):
        self.claimed = False
        self.claims = 0
        self.status = 200
        self.errlist: list = []
        self.down: set = set()  # accounts whose bank login is broken
        self.history_days = None  # how far back the bank's history goes
        self.requests: list[httpx.Request] = []
        self.transactions = {
            CARD: [
                txn("T1", 8, "-12.50", "BLUE BOTTLE COFFEE 0042", "Blue Bottle"),
                txn("T2", 6, "-40.00", "TRADER JOE'S #123", "Trader Joe's"),
                txn("T3", 6, "-40.00", "TRADER JOE'S #123", "Trader Joe's"),  # a second, identical purchase
                txn("T4", 4, "100.00", "PAYMENT THANK YOU", "Payment"),
                txn("T5", 2, "-7.25", "CORNER STORE", "Corner Store", pending=True),
                txn("T0", 30, "-99.00", "BEFORE THE CUTOVER"),
                txn("T9", 80, "-5.00", "LONG AGO"),
            ],
            CHECKING: [txn("C1", 3, "-100.00", "AMEX EPAYMENT")],
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.method == "POST" and str(request.url) == CLAIM_URL:
            self.claims += 1
            if self.claimed:
                return httpx.Response(403, text="Forbidden")
            self.claimed = True
            return httpx.Response(200, text=ACCESS_URL + "\n", headers={"content-type": "text/plain"})
        expected = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
        if request.headers.get("authorization") != expected:
            return httpx.Response(403, text="Forbidden")
        if self.status != 200:
            return httpx.Response(self.status, text="nope")
        assert request.url.path == "/simplefin/accounts"
        q = request.url.params
        assert q.get("version") == "2" and "pending" not in q
        start = int(q.get("start-date", 0))
        end = int(q.get("end-date", 10**12))
        wanted = q.get_list("account")
        if self.history_days is not None:
            start = max(start, epoch(ago(self.history_days), 0))
        errlist = list(self.errlist)
        accounts = []
        for aid, name in ((CARD, "Blue Cash"), (CHECKING, "Checking")):
            if wanted and aid not in wanted:
                continue
            a = {"id": aid, "name": name, "conn_id": CONN[aid], "currency": "USD", "balance": "-512.25",
                 "available-balance": "1000.00", "balance-date": epoch(sf_sync.today())}
            if q.get("balances-only") != "1":
                # Like the real server: filtered by when it posted, pending always in range.
                a["transactions"] = [t for t in self.transactions[aid]
                                     if t["posted"] == 0 or start <= t["posted"] < end]
            if aid in self.down:
                a["transactions"] = []
                errlist.append({"code": "con.auth", "msg": "Authentication required", "conn_id": CONN[aid]})
            accounts.append(a)
        return httpx.Response(200, json={
            "errlist": errlist,
            "connections": [{"conn_id": c, "name": "Amex - me", "org_id": "amex", "org_name": "American Express",
                             "org_url": "https://americanexpress.com", "sfin_url": f"https://{HOST}/simplefin"}
                            for c in CONN.values()],
            "accounts": accounts,
        })

    def account_requests(self):
        return [r for r in self.requests if r.url.path.endswith("/accounts")]


@pytest.fixture()
def fake(monkeypatch):
    server = FakeSimpleFin()
    transport = httpx.MockTransport(server)
    monkeypatch.setattr(sf_client, "check_url", lambda url: url.rstrip("/"))
    monkeypatch.setattr(simplefin_admin, "_make_client",
                        lambda url: sf_client.SimpleFinClient(url, transport=transport))
    monkeypatch.setattr(simplefin_admin, "_claim", lambda token: sf_client.claim(token, transport=transport))
    return server


def link(admin, token=SETUP_TOKEN):
    return admin.post("/admin/simplefin/connections", json={"setup_token": token, "label": "Household"})


def enable(admin, cid=1, **overrides):
    body = {"connection_id": cid, "account_id": CARD, "card_issuer": "amex_blue",
            "import_from": ago(8).isoformat(), "invert_amount": True, "enabled": True}
    body.update(overrides)
    return admin.put("/admin/simplefin/accounts", json=body)


def ledger(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT date::text, amount::text, vendor, card_issuer, card_family, line_id, external_id "
                    "FROM transactions ORDER BY date, external_id NULLS FIRST")
        return cur.fetchall()


def settings(admin):
    return admin.get("/admin/simplefin").json()


def test_settings_before_linking(admin):
    body = settings(admin)
    assert body["connections"] == [] and body["tokens_storable"] is True
    assert "amex_blue" in body["cards"] and "generic" not in body["cards"]


def test_link_claims_once_and_stores_the_url_encrypted(admin, conn, fake):
    r = link(admin)
    assert r.status_code == 201, r.text
    assert r.json() == {"id": 1, "server": f"https://{HOST}/simplefin", "accounts": 2, "error": None}
    with conn.cursor() as cur:
        cur.execute("SELECT access_url_ciphertext, server, request_count FROM simplefin_connections")
        sealed, server, used = cur.fetchone()
        cur.execute("SELECT action FROM audit_events WHERE action LIKE 'simplefin.%'")
        actions = [a for (a,) in cur.fetchall()]
    assert PASSWORD not in sealed and PASSWORD not in server
    assert crypto.decrypt(sealed, context=sf_sync.url_context(1)) == ACCESS_URL
    assert used == 1  # the account listing
    assert actions == ["simplefin.connection_added"]

    conn_out = settings(admin)["connections"][0]
    assert conn_out["requests_left_today"] == sf_sync.DAILY_REQUEST_LIMIT - 1
    assert {a["id"]: (a["org_name"], a["balance"]) for a in conn_out["accounts"]} == {
        CARD: ("American Express", -512.25), CHECKING: ("American Express", -512.25)}
    assert all(a["invert_amount"] and not a["enabled"] for a in conn_out["accounts"])
    assert PASSWORD not in str(settings(admin))

    # A setup token works once.
    r = link(admin)
    assert r.status_code == 400 and "already used" in r.json()["detail"]


@pytest.mark.parametrize("token", [
    "this is not base64 at all!",
    base64.b64encode(b"http://bridge.test/simplefin/claim/x").decode(),  # not https
    base64.b64encode(b"just some text, not a url").decode(),
])
def test_bad_tokens_are_refused(admin, fake, token):
    assert link(admin, token).status_code == 400
    assert fake.claims == 0


def test_tokens_pointing_inside_the_network_are_refused():
    for url in (b"https://10.1.2.3/simplefin/claim/x", b"https://169.254.169.254/claim/x", b"https://127.0.0.1/c"):
        with pytest.raises(sf_client.InvalidToken):
            sf_client.decode_setup_token(base64.b64encode(url).decode())


def test_no_claim_without_a_master_key(admin, fake, monkeypatch):
    monkeypatch.setattr(crypto, "available", lambda: False)
    assert link(admin).status_code == 503
    assert fake.claims == 0  # the one-time token is not spent


def test_demo_mode_refuses(admin, fake, monkeypatch):
    monkeypatch.setattr(config.settings, "demo", True)
    assert link(admin).status_code == 403
    assert admin.post("/admin/simplefin/sync").status_code == 403


def test_account_validation(admin, fake):
    link(admin)
    assert enable(admin, card_issuer=None).status_code == 400
    assert enable(admin, card_issuer="not_a_card").status_code == 400
    assert enable(admin, import_from=None).status_code == 400
    assert enable(admin, import_from="12/01/2026").status_code == 400
    assert enable(admin, enabled=False, import_from=None).status_code == 200
    assert enable(admin, account_id="ACT-nope").status_code == 404


def test_preview_shows_amounts_as_reported(admin, fake):
    link(admin)
    r = admin.get("/admin/simplefin/connections/1/preview", params={"account": CARD})
    assert r.status_code == 200, r.text
    rows = r.json()["transactions"]
    assert [(t["amount"], t["posted"]) for t in rows[:2]] == [("-7.25", False), ("100.00", True)]
    assert rows[1]["vendor"] == "Payment Thank You" and rows[1]["description"] == "Payment"
    assert fake.account_requests()[-1].url.params.get_list("account") == [CARD]


def test_sync_imports_posted_rows_from_the_cutover(admin, conn, fake):
    link(admin)
    assert enable(admin).status_code == 200
    before = len(fake.account_requests())
    r = admin.post("/admin/simplefin/sync").json()
    assert r["errors"] == [] and r["inserted"] == 4
    assert len(fake.account_requests()) == before + 1  # one request for the whole connection
    assert ledger(conn) == [
        (ago(8).isoformat(), "12.50", "Blue Bottle Coffee 0042", "amex_blue", "amex", 0, f"simplefin:{CARD}:T1"),
        (ago(6).isoformat(), "40.00", "Trader Joe's #123", "amex_blue", "amex", 0, f"simplefin:{CARD}:T2"),
        (ago(6).isoformat(), "40.00", "Trader Joe's #123", "amex_blue", "amex", 1, f"simplefin:{CARD}:T3"),
        (ago(4).isoformat(), "-100.00", "Payment Thank You", "amex_blue", "amex", 0, f"simplefin:{CARD}:T4"),
    ]
    # Again: nothing new. The pending purchase comes in once it posts.
    assert admin.post("/admin/simplefin/sync").json()["inserted"] == 0
    t5 = fake.transactions[CARD][4]
    t5.update(pending=False, posted=epoch(sf_sync.today()))
    assert admin.post("/admin/simplefin/sync").json()["inserted"] == 1


def test_import_from_must_follow_the_cards_statements(admin, conn, fake):
    # Statements for the Amex family reach 8 days ago.
    add_transaction(conn, "csv-1", "Blue Bottle Coffee 0042", 12.50, date=ago(8).isoformat(), family="amex")
    link(admin)
    r = enable(admin)  # from 8 days ago: overlaps
    assert r.status_code == 400 and ago(7).isoformat() in r.json()["detail"]
    assert enable(admin, enabled=False).status_code == 200  # a draft may overlap
    assert enable(admin, import_from=ago(7).isoformat()).status_code == 200
    body = settings(admin)
    assert body["latest_statement_dates"]["amex"] == ago(8).isoformat()
    assert body["card_families"]["amex_delta"] == "amex"
    assert body["linked_cutovers"] == {"amex": ago(7).isoformat()}
    assert admin.post("/admin/simplefin/sync").json()["inserted"] == 3


def test_statement_rows_in_the_simplefin_range_are_skipped(admin, member, conn, fake):
    """The CSV side of the cutover, through the real upload path."""
    import os

    link(admin)
    assert enable(admin, card_issuer="Discover", import_from="2026-11-04").status_code == 200
    fixture = os.path.join(os.path.dirname(__file__), "fixtures", "discover.csv")
    with open(fixture, "rb") as f:
        r = member.post("/transactions/upload", files={"file": ("statement.csv", f, "text/csv")}, data={"card": "discover"})
    body = r.json()
    assert (body["added"], body["skipped_linked"]) == (1, 2), body
    assert "SimpleFIN range" in body["message"]
    assert [row[:3] for row in ledger(conn)] == [("2026-11-02", "6.25", "Corner Cafe #1042 Springfield")]


def test_reissued_ids_rekey_rows_instead_of_copying_them(admin, conn, fake):
    link(admin)
    enable(admin)
    admin.post("/admin/simplefin/sync")
    before = ledger(conn)
    # The bank re-issues every id (as Capital One did for whole date blocks).
    for t in fake.transactions[CARD]:
        t["id"] = "NEW-" + t["id"]
    r = admin.post("/admin/simplefin/sync").json()
    assert r["inserted"] == 0 and r["accounts"][0]["reissued"] == 4
    after = ledger(conn)
    assert [row[:6] for row in after] == [row[:6] for row in before]  # same rows, line_ids kept
    assert {row[6] for row in after} == {f"simplefin:{CARD}:NEW-T{i}" for i in (1, 2, 3, 4)}


def test_a_new_identical_purchase_is_not_mistaken_for_a_reissue(admin, conn, fake):
    link(admin)
    enable(admin)
    admin.post("/admin/simplefin/sync")
    # A third Trader Joe's purchase, same day and amount, while T2 and T3 keep their ids.
    fake.transactions[CARD].append(txn("T6", 6, "-40.00", "TRADER JOE'S #123", "Trader Joe's"))
    r = admin.post("/admin/simplefin/sync").json()
    assert r["inserted"] == 1 and r["accounts"][0]["reissued"] == 0
    joes = [row for row in ledger(conn) if row[2] == "Trader Joe's #123"]
    assert [row[5] for row in joes] == [0, 1, 2]


def test_duplicate_check_lists_deletes_and_dismisses(admin, conn, fake):
    link(admin)
    enable(admin)
    admin.post("/admin/simplefin/sync")
    # A statement row for the same coffee, dated a day apart, slipped in.
    add_transaction(conn, "csv-1", "BLUE BOTTLE #42", 12.50, date=ago(7).isoformat(), family="amex")
    pairs = admin.get("/admin/simplefin/duplicates").json()["pairs"]
    kinds = sorted(p["kind"] for p in pairs)
    assert kinds == ["simplefin_twice", "statement_and_simplefin"]  # the two Trader Joe's too
    mixed = next(p for p in pairs if p["kind"] == "statement_and_simplefin")
    assert (mixed["a"]["source"], mixed["b"]["source"]) == ("statement", "simplefin")
    twins = next(p for p in pairs if p["kind"] == "simplefin_twice")

    # Two real identical purchases: dismiss, and they stop being listed.
    r = admin.post("/admin/simplefin/duplicates/dismiss", json={"a": twins["b"]["id"], "b": twins["a"]["id"]})
    assert r.status_code == 200
    # Delete the SimpleFIN side of the real duplicate; the next sync must not bring it back.
    sf_id = mixed["b"]["id"]
    assert admin.delete(f"/admin/simplefin/duplicates/{sf_id}").status_code == 200
    assert admin.get("/admin/simplefin/duplicates").json()["pairs"] == []
    assert admin.post("/admin/simplefin/sync").json()["inserted"] == 0
    assert len(ledger(conn)) == 4  # 3 SimpleFIN + the statement row

    # Only rows in a listed pair can be deleted or dismissed here.
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM transactions WHERE external_id IS NOT NULL LIMIT 1")
        lone = cur.fetchone()[0]
    assert admin.delete(f"/admin/simplefin/duplicates/{lone}").status_code == 404
    assert admin.post("/admin/simplefin/duplicates/dismiss", json={"a": lone, "b": "csv-1"}).status_code == 404
    with conn.cursor() as cur:
        cur.execute("SELECT action FROM audit_events WHERE action LIKE 'simplefin.duplicate%' ORDER BY id")
        assert [a for (a,) in cur.fetchall()] == ["simplefin.duplicate_dismissed", "simplefin.duplicate_deleted"]


def test_a_long_first_import_is_split_into_45_day_requests(admin, conn, fake):
    link(admin)
    enable(admin, import_from=ago(100).isoformat())
    before = len(fake.account_requests())
    r = admin.post("/admin/simplefin/sync").json()
    assert r["inserted"] == 6  # T9 and T0 too
    reqs = fake.account_requests()[before:]
    assert len(reqs) == 3
    for q in reqs:
        span = int(q.url.params["end-date"]) - int(q.url.params["start-date"])
        assert 0 < span <= 45 * 86400 + 3600


def test_the_daily_request_allowance_is_kept(admin, conn, fake):
    link(admin)
    enable(admin)
    with conn.cursor() as cur:
        cur.execute("UPDATE simplefin_connections SET request_day = %s, request_count = %s",
                    (sf_sync.today(), sf_sync.DAILY_REQUEST_LIMIT))
    before = len(fake.account_requests())
    r = admin.post("/admin/simplefin/sync").json()
    assert r["errors"] == [{"connection": 1, "error": "daily_limit"}] and r["inserted"] == 0
    assert admin.get("/admin/simplefin/connections/1/preview", params={"account": CARD}).status_code == 429
    assert len(fake.account_requests()) == before
    # An incomplete import does not move the lookback window.
    assert settings(admin)["connections"][0]["accounts"][0]["last_synced_at"] is None


def test_errlist_is_kept_for_the_page(admin, fake):
    link(admin)
    enable(admin)
    fake.errlist = [{"code": "con.auth", "msg": "Authentication required", "conn_id": "CON-amex"}]
    r = admin.post("/admin/simplefin/sync").json()
    assert r["warnings"] == [{"connection": 1, "code": "con.auth", "msg": "Authentication required"}]
    assert settings(admin)["connections"][0]["last_errors"] == fake.errlist


def test_revoked_and_unpaid_connections(admin, conn, fake):
    link(admin)
    enable(admin)
    fake.status = 402
    r = admin.post("/admin/simplefin/sync").json()
    assert r["errors"] == [{"connection": 1, "error": "payment_required"}]
    assert settings(admin)["connections"][0]["status"] == "payment_required"
    assert admin.post("/admin/simplefin/sync").json()["errors"] == []  # skipped until refreshed
    fake.status = 200
    assert admin.post("/admin/simplefin/connections/1/refresh").status_code == 200
    assert settings(admin)["connections"][0]["status"] == "active"

    fake.status = 403
    admin.post("/admin/simplefin/sync")
    assert settings(admin)["connections"][0]["status"] == "revoked"


def test_delete_keeps_imported_transactions(admin, conn, fake):
    link(admin)
    enable(admin)
    admin.post("/admin/simplefin/sync")
    assert admin.delete("/admin/simplefin/connections/1").json() == {"deleted": 1}
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM simplefin_accounts")
        assert cur.fetchone()[0] == 0
    assert len(ledger(conn)) == 4


def test_windows_and_chunks():
    acct = {"import_from": date(2026, 1, 1), "last_synced_at": None}
    assert sf_sync.window_start(acct, on=date(2026, 12, 8)) == date(2026, 1, 1)
    acct.update(last_synced_at=datetime(2026, 12, 7, 12, tzinfo=timezone.utc), last_sync_result={"gaps_checked": True})
    assert sf_sync.window_start(acct, on=date(2026, 12, 8)) == date(2026, 11, 27)
    parts = sf_sync.chunks(date(2026, 9, 1), date(2026, 12, 9))
    assert parts[0][1] == date(2026, 12, 9) and parts[-1][0] == date(2026, 9, 1)
    assert all((hi - lo).days <= 45 for lo, hi in parts)
    assert all(parts[i][0] == parts[i + 1][1] for i in range(len(parts) - 1))


def test_vendor_prefers_the_banks_own_text():
    assert sf_sync.vendor_of({"memo": "LOCAL GROCER #1133", "description": "Grocery store"}) == "Local Grocer #1133"
    assert sf_sync.vendor_of({"memo": "", "description": "Grocery store"}) == "Grocery Store"
    assert sf_sync.vendor_of({"payee": "John's"}) == "John's"


def test_account_names_drop_replacement_marks():
    assert sf_sync.clean_name("CHOICE PRIVILEGES\ufffd\ufffd MASTERCARD\ufffd\ufffd ...4690") == \
        "CHOICE PRIVILEGES MASTERCARD ...4690"
    assert sf_sync.clean_name("Blue Cash Preferred\u00ae") == "Blue Cash Preferred\u00ae"
    assert sf_sync.clean_name("\ufffd\t ") is None
    assert sf_sync.clean_name(None) is None


def test_reencrypt_covers_access_urls(admin, conn, fake, monkeypatch):
    import os

    import cli

    link(admin)
    old = os.environ["FIN_MASTER_KEYS"]
    monkeypatch.setenv("FIN_MASTER_KEYS", f"{old},2:" + base64.b64encode(b"n" * 32).decode())
    crypto.reset_cache()
    try:
        cli.cmd_reencrypt(None)
        with conn.cursor() as cur:
            cur.execute("SELECT access_url_ciphertext FROM simplefin_connections")
            sealed = cur.fetchone()[0]
        assert crypto.version_of(sealed) == 2
        assert crypto.decrypt(sealed, context=sf_sync.url_context(1)) == ACCESS_URL
    finally:
        monkeypatch.setenv("FIN_MASTER_KEYS", old)
        crypto.reset_cache()


def test_logs_scrub_access_urls_and_basic_auth():
    line = f"GET {ACCESS_URL}/accounts auth=Basic {base64.b64encode(f'{USER}:{PASSWORD}'.encode()).decode()}"
    cleaned = logscrub.scrub(line)
    assert PASSWORD not in cleaned and USER not in cleaned and f"https://[redacted]{HOST}" in cleaned


def test_errors_never_carry_the_credentials(monkeypatch):
    monkeypatch.setattr(sf_client, "check_url", lambda url: url)

    def boom(request):
        raise httpx.ConnectError(f"cannot reach {request.url}", request=request)

    with sf_client.SimpleFinClient(ACCESS_URL, transport=httpx.MockTransport(boom)) as c:
        with pytest.raises(sf_client.SimpleFinError) as info:
            c.accounts(balances_only=True)
    assert PASSWORD not in str(info.value) and info.value.code == "network"


def test_cards_of_one_family_share_a_first_date(admin, conn, fake):
    link(admin)
    assert enable(admin).status_code == 200  # Blue from 8 days ago
    # The second Amex card may not start later: Delta's days in between
    # would be skipped from statements and not fetched either.
    delta = {"account_id": CHECKING, "card_issuer": "amex_delta"}
    r = enable(admin, **delta, import_from=ago(6).isoformat())
    assert r.status_code == 409 and ago(8).isoformat() in r.json()["detail"]
    assert enable(admin, **delta).status_code == 200  # the same date is fine

    # Moving the family: both cards follow.
    r = enable(admin, **delta, import_from=ago(5).isoformat(), apply_to_family=True)
    assert r.status_code == 200 and r.json()["family_moved"] == ["amex_blue"]
    starts = {a["card_issuer"]: a["import_from"] for a in settings(admin)["connections"][0]["accounts"]}
    assert starts == {"amex_blue": ago(5).isoformat(), "amex_delta": ago(5).isoformat()}
    assert settings(admin)["linked_cutovers"] == {"amex": ago(5).isoformat()}

    # Other families and disabled cards are not tied to it.
    assert enable(admin, account_id=CHECKING, card_issuer="Discover", import_from=ago(3).isoformat()).status_code == 200
    assert enable(admin, enabled=False, import_from=ago(2).isoformat()).status_code == 200


def test_an_earlier_first_date_fetches_the_days_it_adds(admin, conn, fake):
    link(admin)
    enable(admin, import_from=ago(4).isoformat())
    assert admin.post("/admin/simplefin/sync").json()["inserted"] == 1  # the payment
    # Moving the start back: the next sync must reach back to it, not only
    # LOOKBACK_DAYS before the previous sync.
    enable(admin, import_from=ago(20).isoformat())
    assert settings(admin)["connections"][0]["accounts"][0]["last_synced_at"] is None
    assert admin.post("/admin/simplefin/sync").json()["inserted"] == 3


# --- a bank login that is broken for a while ---


@pytest.fixture()
def clock(monkeypatch):
    """Runs the sync as if it were `days` ago."""
    real = sf_sync.today()

    def at(days: int):
        day = real - timedelta(days=days)

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.combine(day, time(12), tzinfo=timezone.utc).astimezone(tz)

        monkeypatch.setattr(sf_sync, "datetime", Clock)

    yield at


def two_cards(admin, days=200):
    link(admin)
    for account, card in ((CARD, "amex_blue"), (CHECKING, "Discover")):
        assert enable(admin, account_id=account, card_issuer=card,
                      import_from=(real_today() - timedelta(days=days)).isoformat()).status_code == 200


def real_today() -> date:
    return datetime.now(timezone.utc).astimezone(sf_sync.ZoneInfo(config.settings.timezone)).date()


def purchase(tid, days_ago):
    """Like txn(), but counted from the real today, whatever the clock says."""
    d = real_today() - timedelta(days=days_ago)
    return {"id": tid, "posted": epoch(d), "transacted_at": epoch(d), "amount": "-10.00", "memo": f"SHOP {tid}"}


def run(admin, fake, clock, days_ago):
    """A sync `days_ago` days ago, when later purchases did not exist yet."""
    clock(days_ago)
    everything = {k: list(v) for k, v in fake.transactions.items()}
    cutoff = epoch(real_today() - timedelta(days=days_ago), 23)
    fake.transactions = {k: [t for t in v if t["posted"] <= cutoff] for k, v in everything.items()}
    try:
        r = admin.post("/admin/simplefin/sync").json()
    finally:
        fake.transactions = everything
    assert r["errors"] == []
    return r


def ids(conn, account=CARD):
    prefix = f"simplefin:{account}:"
    return [row[6][len(prefix):] for row in ledger(conn) if row[6].startswith(prefix)]


def account_row(admin, account=CARD):
    return next(a for a in settings(admin)["connections"][0]["accounts"] if a["id"] == account)


def test_a_repaired_login_gets_the_whole_outage(admin, conn, fake, clock):
    """One of two bank logins is broken from 30 days ago until yesterday."""
    fake.transactions = {
        CARD: [purchase(t, d) for t, d in (("A35", 35), ("A25", 25), ("A15", 15), ("A3", 3))],
        CHECKING: [purchase(t, d) for t, d in (("B35", 35), ("B25", 25), ("B15", 15), ("B3", 3))],
    }
    two_cards(admin, days=40)
    run(admin, fake, clock, 31)
    assert ids(conn) == ["A35"]
    with conn.cursor() as cur:  # a category set by a person
        cur.execute("UPDATE transactions SET category = 'Hobby' WHERE external_id = %s", (f"simplefin:{CARD}:A35",))
    good = account_row(admin)["last_synced_at"]

    fake.down = {CARD}
    before = len(fake.account_requests())
    for day in range(30, 0, -1):
        run(admin, fake, clock, day)
    assert len(fake.account_requests()) == before + 30  # still one request a day
    assert ids(conn) == ["A35"] and ids(conn, CHECKING) == ["B35", "B25", "B15", "B3"]
    row = account_row(admin)
    assert row["last_synced_at"] == good and row["last_sync_result"]["problem"] == "con.auth"
    assert account_row(admin, CHECKING)["last_synced_at"] > good
    assert "problem" not in account_row(admin, CHECKING)["last_sync_result"]

    fake.down = set()
    assert run(admin, fake, clock, 0)["inserted"] == 3
    assert ids(conn) == ["A35", "A25", "A15", "A3"] and len(ids(conn, CHECKING)) == 4
    row = account_row(admin)
    assert "problem" not in row["last_sync_result"] and "gaps" not in row["last_sync_result"]
    with conn.cursor() as cur:
        cur.execute("SELECT category FROM transactions WHERE external_id = %s", (f"simplefin:{CARD}:A35",))
        assert cur.fetchone()[0] == "Hobby"
    # Again: nothing twice.
    assert run(admin, fake, clock, 0)["inserted"] == 0


def test_an_outage_past_the_banks_history_is_reported(admin, conn, fake, clock):
    fake.transactions = {
        CARD: [purchase(t, d) for t, d in (("A155", 155), ("A120", 120), ("A70", 70), ("A3", 3))],
        CHECKING: [purchase("B3", 3)],
    }
    two_cards(admin)
    run(admin, fake, clock, 150)
    fake.down = {CARD}
    run(admin, fake, clock, 149)
    fake.down, fake.history_days = set(), 90
    before = len(fake.account_requests())
    run(admin, fake, clock, 0)
    assert len(fake.account_requests()) - before == 4  # 161 days in pieces of 45
    assert ids(conn) == ["A155", "A70", "A3"]
    day = lambda n: (real_today() - timedelta(days=n)).isoformat()  # noqa: E731
    gap = [{"from": day(150), "to": day(70), "found_on": day(0)}]
    assert account_row(admin)["last_sync_result"]["gaps"] == gap
    # Still there after the next sync, which is back to one request.
    run(admin, fake, clock, 0)
    assert account_row(admin)["last_sync_result"]["gaps"] == gap
    assert len(fake.account_requests()) - before == 5


def test_a_bank_with_little_history_is_noticed(admin, conn, fake, clock):
    """A 60-day outage, and a bank that keeps 30: the ledger has a purchase
    from before the outage that the bank no longer returns."""
    fake.transactions = {CARD: [purchase("A62", 62), purchase("A40", 40), purchase("A3", 3)], CHECKING: []}
    two_cards(admin)
    run(admin, fake, clock, 60)
    fake.history_days = 30
    run(admin, fake, clock, 0)
    assert ids(conn) == ["A62", "A3"]
    assert [g["from"] for g in account_row(admin)["last_sync_result"]["gaps"]] == [ago(60).isoformat()]


def test_a_quiet_card_is_not_reported_as_a_gap(admin, conn, fake, clock):
    fake.transactions = {CARD: [], CHECKING: []}
    two_cards(admin)
    run(admin, fake, clock, 60)
    run(admin, fake, clock, 0)
    assert "gaps" not in account_row(admin)["last_sync_result"]


def test_a_gap_left_by_an_earlier_version_is_filled_once(admin, conn, fake, clock):
    fake.transactions = {CARD: [purchase("A60", 60), purchase("A25", 25), purchase("A3", 3)], CHECKING: []}
    two_cards(admin, days=70)
    with conn.cursor() as cur:  # as that version left it: synced yesterday, no purchases
        cur.execute("UPDATE simplefin_accounts SET last_synced_at = now() - interval '1 day', "
                    "last_sync_result = '{\"inserted\": 0, \"pending_skipped\": 0, \"complete\": true}'")
    # While the login is broken the need to look back is remembered.
    fake.down = {CARD}
    assert run(admin, fake, clock, 0)["inserted"] == 0
    fake.down = set()
    assert run(admin, fake, clock, 0)["inserted"] == 3
    before = len(fake.account_requests())
    assert run(admin, fake, clock, 0)["inserted"] == 0
    assert len(fake.account_requests()) == before + 1


def test_which_errors_hold_an_account_back():
    acct = {"id": CARD, "conn_id": "CON-amex"}

    def problem(*errors, accounts=({"id": CARD, "conn_id": "CON-amex"},)):
        return sf_sync.account_problem(acct, {"accounts": list(accounts), "errlist": list(errors)})

    assert problem() is None
    assert problem(accounts=()) == "not_returned"
    assert problem({"code": "con.auth", "conn_id": "CON-amex"}) == "con.auth"
    assert problem({"code": "con.auth", "conn_id": "CON-other"}) is None
    assert problem({"code": "act.missingdata", "account_id": CARD}) == "act.missingdata"
    assert problem({"code": "act.failed", "account_id": CHECKING}) is None
    assert problem({"code": "gen.", "msg": "Too many requests"}) is None
    assert problem({"code": "gen.auth"}) == "gen.auth"
    assert problem({"code": "con."}) == "con."  # about some login, not said which

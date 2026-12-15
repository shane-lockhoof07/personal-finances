"""Category rules, and the rules the app learns to suggest."""

from __future__ import annotations

import os

import category_rules
from conftest import add_transaction

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "discover.csv")


def _categories(conn, *names):
    with conn.cursor() as cur:
        for i, n in enumerate(names, 1):
            cur.execute("INSERT INTO categories (name, rank) VALUES (%s, %s)", (n, i))
            cur.execute("INSERT INTO budget (category, amount, item_type) VALUES (%s, 100, 'expense')", (n,))


def _row(conn, tid):
    with conn.cursor() as cur:
        cur.execute("SELECT category, category_rule_id FROM transactions WHERE id = %s", (tid,))
        return cur.fetchone()


def _rule(conn, rule_id):
    with conn.cursor() as cur:
        cur.execute("SELECT times_applied, times_corrected FROM category_rules WHERE id = %s", (rule_id,))
        return cur.fetchone()


def test_matching_ignores_case_and_punctuation_and_respects_words():
    text = category_rules.normalize("SQ *Blue-Bottle  Coffee #12")
    assert text == "sq blue bottle coffee 12"
    assert category_rules.text_matches("starts_with", "sq blue", text)
    assert not category_rules.text_matches("starts_with", "sq blu", text)  # whole words only
    assert category_rules.text_matches("contains", "bottle cof", text)
    assert category_rules.text_matches("equals", "sq blue bottle coffee 12", text)
    assert not category_rules.text_matches("equals", "sq blue bottle coffee", text)


def test_rule_conditions_and_specificity():
    rules = sorted([
        category_rules.Rule(1, "contains", "cafe", "dining out"),
        category_rules.Rule(2, "starts_with", "corner cafe", "coffee"),
        category_rules.Rule(3, "starts_with", "corner cafe", "dining out", min_amount=30),
    ], key=category_rules.Rule.sort_key)
    assert category_rules.first_match(rules, "CORNER CAFE #1", 5, "discover").id == 2
    assert category_rules.first_match(rules, "CORNER CAFE #1", 45, "discover").id == 3  # has a condition
    assert category_rules.first_match(rules, "HILLTOP CAFE", 5, "discover").id == 1
    assert category_rules.first_match(rules, "GREENLEAF", 5, "discover") is None


def test_a_new_rule_categorizes_waiting_transactions_and_counts_them(member, conn):
    _categories(conn, "coffee", "groceries")
    add_transaction(conn, "a", "CORNER CAFE #1042 SPRINGFIELD", 5)
    add_transaction(conn, "b", "Corner Cafe #77", 6)
    add_transaction(conn, "done", "CORNER CAFE #9", 7, "groceries")
    add_transaction(conn, "other", "GREENLEAF MARKET", 30)

    preview = member.post("/rules/preview", json={"pattern": "corner cafe", "category": "coffee"}).json()
    assert (preview["uncategorized"], preview["same"], preview["different"]) == (2, 0, 1)
    assert preview["different_categories"] == {"groceries": 1}

    r = member.post("/rules", json={"pattern": "Corner Cafe", "category": "coffee"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["applied"] == 2 and body["recategorized"] == 0
    rule_id = body["rule"]["id"]
    assert body["rule"]["pattern"] == "corner cafe" and body["rule"]["times_applied"] == 2
    assert _row(conn, "a") == ("coffee", rule_id)
    assert _row(conn, "done") == ("groceries", None)  # a person's category stays
    assert _row(conn, "other") == ("", None)

    # The same rule again is refused; so is a category the ledger lacks.
    assert member.post("/rules", json={"pattern": "corner cafe", "category": "coffee"}).status_code == 409
    assert member.post("/rules", json={"pattern": "x y", "category": "nope"}).status_code == 422
    assert member.post("/rules", json={"pattern": "#", "category": "coffee"}).status_code == 422


def test_recategorize_changes_matching_categorized_transactions_when_asked(member, conn):
    _categories(conn, "coffee", "groceries")
    add_transaction(conn, "done", "CORNER CAFE #9", 7, "groceries")
    body = member.post("/rules", json={"pattern": "corner cafe", "category": "coffee", "recategorize": True}).json()
    assert body["recategorized"] == 1
    assert _row(conn, "done") == ("coffee", body["rule"]["id"])


def test_correcting_a_rules_category_counts_against_the_rule(member, conn):
    _categories(conn, "coffee", "groceries")
    add_transaction(conn, "a", "CORNER CAFE #1", 5)
    rule_id = member.post("/rules", json={"pattern": "corner cafe", "category": "coffee"}).json()["rule"]["id"]
    assert member.post("/transactions", json={"id": "a", "category": "groceries"}).status_code == 200
    assert _row(conn, "a") == ("groceries", None)
    assert _rule(conn, rule_id) == (1, 1)
    # Saving the same category again is not a correction.
    add_transaction(conn, "b", "CORNER CAFE #2", 5)
    member.post("/rules/apply")
    member.post("/transactions", json={"id": "b", "category": "coffee"})
    assert _rule(conn, rule_id) == (2, 1)


def test_disabled_and_deleted_rules(member, conn):
    _categories(conn, "coffee")
    rule = member.post("/rules", json={"pattern": "corner cafe", "category": "coffee"}).json()["rule"]
    add_transaction(conn, "a", "CORNER CAFE #1", 5)
    r = member.put(f"/rules/{rule['id']}", json={"pattern": "corner cafe", "category": "coffee", "enabled": False})
    assert r.status_code == 200 and r.json()["applied"] == 0
    assert member.post("/rules/apply").json()["applied"] == 0
    member.put(f"/rules/{rule['id']}", json={"pattern": "corner cafe", "category": "coffee", "enabled": True})
    assert _row(conn, "a")[0] == "coffee"
    assert member.delete(f"/rules/{rule['id']}").status_code == 200
    assert _row(conn, "a") == ("coffee", None)  # keeps its category
    assert member.get("/rules").json()["rules"] == []


def test_rules_run_when_statements_arrive(member, conn):
    _categories(conn, "coffee", "groceries")
    member.post("/rules", json={"pattern": "greenleaf market", "category": "groceries"})
    with open(FIXTURE, "rb") as f:
        r = member.post("/transactions/upload", files={"file": ("statement.csv", f, "text/csv")})
    assert r.status_code == 200, r.text
    assert r.json()["added"] == 3
    waiting = [category_rules.normalize(t["vendor"]) for t in member.get("/transactions/uncategorized").json()["transactions"]]
    assert len(waiting) == 2 and not any(v.startswith("greenleaf") for v in waiting)


def test_viewer_sees_rules_but_cannot_change_them(viewer, member, conn):
    _categories(conn, "coffee")
    assert viewer.get("/rules").status_code == 200
    assert viewer.get("/rules/suggestions").status_code == 200
    assert viewer.post("/rules", json={"pattern": "corner cafe", "category": "coffee"}).status_code == 403


def test_learns_rules_from_repeated_choices_without_overreaching(member, conn):
    _categories(conn, "coffee", "groceries", "dining out")
    for i in range(4):
        add_transaction(conn, f"cafe{i}", f"CORNER CAFE #{1000 + i}", 5, "coffee", f"2026-10-0{i + 1}")
        add_transaction(conn, f"bodega{i}", "CORNER BODEGA", 20, "groceries", f"2026-10-0{i + 1}")
    # Two visits are not enough to learn from.
    for i in range(2):
        add_transaction(conn, f"oven{i}", "THE BRICK OVEN", 40, "dining out", f"2026-10-0{i + 1}")
    # A vendor categorized both ways is not a rule.
    for i, cat in enumerate(["groceries", "dining out", "groceries", "dining out"]):
        add_transaction(conn, f"mixed{i}", "MEGASTORE ONLINE", 25, cat, f"2026-10-0{i + 1}")
    add_transaction(conn, "waiting", "CORNER CAFE #2001", 6)

    found = {(s["pattern"], s["category"]): s for s in member.get("/rules/suggestions").json()["suggestions"]}
    assert set(found) == {("corner cafe", "coffee"), ("corner bodega", "groceries")}
    cafe = found[("corner cafe", "coffee")]
    assert cafe["support"] == 4 and cafe["precision"] == 1.0 and cafe["uncategorized"] == 1
    assert found[("corner cafe", "coffee")]["examples"][0].startswith("CORNER CAFE")

    # Dismissed: not suggested again.
    member.post("/rules/suggestions/dismiss", json={"pattern": "corner bodega", "category": "groceries"})
    # Accepted: becomes a rule, categorizes what waits, and is no longer suggested.
    body = member.post("/rules", json={"pattern": "corner cafe", "category": "coffee", "origin": "suggested"}).json()
    assert body["applied"] == 1 and body["rule"]["origin"] == "suggested"
    assert member.get("/rules/suggestions").json()["suggestions"] == []


def test_learned_patterns_skip_filler_words(member, conn):
    _categories(conn, "dining out", "coffee")
    for i in range(3):
        add_transaction(conn, f"oven{i}", "THE BRICK OVEN", 40, "dining out", f"2026-10-0{i + 1}")
        add_transaction(conn, f"sq{i}", f"SQ *BLUE BOTTLE #{i}", 5, "coffee", f"2026-10-0{i + 1}")
    found = {s["pattern"] for s in member.get("/rules/suggestions").json()["suggestions"]}
    assert found == {"the brick oven", "sq blue bottle"}


def test_learning_ignores_a_rules_own_work_and_follows_a_change_of_mind(member, conn):
    _categories(conn, "coffee", "dining out")
    for i in range(3):
        add_transaction(conn, f"c{i}", "HILLTOP CAFE", 5, "coffee", f"2026-09-0{i + 1}")
    for i in range(3, 10):
        add_transaction(conn, f"c{i}", "HILLTOP CAFE", 5, "coffee", f"2026-09-1{i}")
    # The latest choice was different: the person changed their mind.
    add_transaction(conn, "latest", "HILLTOP CAFE", 5, "dining out", "2026-10-30")
    assert member.get("/rules/suggestions").json()["suggestions"] == []

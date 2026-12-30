"""Category rules, and the rules the app learns to suggest.

A rule says "a vendor that matches this text is that category", optionally
only within an amount range or on one card. Rules run on uncategorized
transactions when they arrive (upload, folder scan, SimpleFIN sync) and when
a person asks; they never change a category a person set.

When several rules match, the most specific wins: an exact match before a
prefix before "contains", a longer pattern before a shorter one, and a rule
with conditions (amount, card) before one without.

Learning: `suggest_rules` looks at what people categorized by hand and
proposes "starts with" rules for vendors that came up at least MIN_SUPPORT
times and were given the same category (nearly) every time. Every proposal
is checked against the whole history before it is shown, so a pattern that
would also catch a different vendor with another category is not proposed.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import cache

from psycopg2.extras import RealDictCursor

MATCH_TYPES = ("contains", "starts_with", "equals")
SPECIFICITY = {"equals": 3, "starts_with": 2, "contains": 1}

# Learning thresholds.
MIN_SUPPORT = 3          # transactions with the same category
MIN_PRECISION = 0.9      # share of the pattern's transactions in that category
MAX_SUGGESTIONS = 50
EXAMPLES = 3
# Words that don't tell vendors apart: articles, and card processors'
# prefixes ("SQ *BLUE BOTTLE", "TST* TACO GARAGE"). A learned pattern needs
# two other words, so "the brick" is not enough but "the brick oven" is.
FILLER_WORDS = {"the", "a", "an", "and", "of", "at", "sq", "tst", "pp", "paypal", "sp"}


def normalize(text: str | None) -> str:
    """Lower case, every run of non-letters/digits as one space."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())


def text_matches(match_type: str, pattern: str, text: str) -> bool:
    """`pattern` and `text` both normalized."""
    if not pattern:
        return False
    if match_type == "equals":
        return text == pattern
    if match_type == "starts_with":
        return text == pattern or text.startswith(pattern + " ")
    return pattern in text


@dataclass
class Rule:
    id: int | None
    match_type: str
    pattern: str
    category: str
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    card_family: str | None = None

    def matches(self, text: str, amount, card_family: str | None) -> bool:
        if not text_matches(self.match_type, self.pattern, text):
            return False
        if self.card_family and (card_family or "") != self.card_family:
            return False
        if amount is not None:
            amount = Decimal(str(amount))
            if self.min_amount is not None and amount < self.min_amount:
                return False
            if self.max_amount is not None and amount > self.max_amount:
                return False
        elif self.min_amount is not None or self.max_amount is not None:
            return False
        return True

    def sort_key(self):
        conditions = sum(x is not None for x in (self.min_amount, self.max_amount, self.card_family))
        # Most specific first; the oldest rule breaks a tie.
        return (-SPECIFICITY[self.match_type], -len(self.pattern), -conditions, self.id or 0)


def _rule(row) -> Rule:
    return Rule(
        id=row["id"], match_type=row["match_type"], pattern=row["pattern"], category=row["category"],
        min_amount=row["min_amount"], max_amount=row["max_amount"], card_family=row["card_family"],
    )


def load_rules(cur, *, enabled_only: bool = True) -> list[Rule]:
    cur.execute(
        "SELECT id, match_type, pattern, category, min_amount, max_amount, card_family FROM category_rules"
        + (" WHERE enabled" if enabled_only else "")
    )
    return sorted((_rule(r) for r in cur.fetchall()), key=Rule.sort_key)


def first_match(rules: list[Rule], vendor: str | None, amount, card_family: str | None) -> Rule | None:
    """`rules` sorted by Rule.sort_key."""
    text = normalize(vendor)
    return next((r for r in rules if r.matches(text, amount, card_family)), None)


def _uncategorized(cur) -> list[dict]:
    cur.execute(
        "SELECT id, vendor, amount, card_family FROM transactions WHERE category IS NULL OR category = ''"
    )
    return cur.fetchall()


def apply_to_uncategorized(conn, *, only_rule: int | None = None) -> int:
    """Categorize every uncategorized transaction a rule matches. Commits.

    With only_rule, only that rule's matches are categorized (a rule just
    created), though a more specific rule still wins a transaction both match.
    """
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        rules = load_rules(cur)
        if not rules:
            conn.rollback()
            return 0
        hits: dict[int, list[str]] = defaultdict(list)
        for t in _uncategorized(cur):
            rule = first_match(rules, t["vendor"], t["amount"], t["card_family"])
            if rule and (only_rule is None or rule.id == only_rule):
                hits[rule.id].append(t["id"])
        by_id = {r.id: r for r in rules}
        made = 0
        for rule_id, ids in hits.items():
            cur.execute(
                "UPDATE transactions SET category = %s, category_rule_id = %s "
                "WHERE id = ANY(%s) AND (category IS NULL OR category = '')",
                (by_id[rule_id].category, rule_id, ids),
            )
            applied = cur.rowcount
            cur.execute(
                "UPDATE category_rules SET times_applied = times_applied + %s, last_applied_at = now() WHERE id = %s",
                (applied, rule_id),
            )
            made += applied
    conn.commit()
    return made


def recategorize_matching(cur, rule: Rule) -> int:
    """Also give the rule's category to already-categorized transactions it
    matches (when a person asks for it). The caller commits."""
    if rule.id is None:
        return 0
    rules = load_rules(cur)
    cur.execute(
        "SELECT id, vendor, amount, card_family FROM transactions "
        "WHERE category IS NOT NULL AND category <> '' AND category <> %s",
        (rule.category,),
    )
    ids = []
    for t in cur.fetchall():
        # Only where this rule is the one that wins: a more specific rule
        # that also matches keeps its transaction.
        winner = first_match(rules, t["vendor"], t["amount"], t["card_family"])
        if winner is not None and winner.id == rule.id:
            ids.append(t["id"])
    if not ids:
        return 0
    cur.execute(
        "UPDATE transactions SET category = %s, category_rule_id = %s WHERE id = ANY(%s)",
        (rule.category, rule.id, ids),
    )
    changed = cur.rowcount
    cur.execute(
        "UPDATE category_rules SET times_applied = times_applied + %s, last_applied_at = now() WHERE id = %s",
        (changed, rule.id),
    )
    return changed


def preview(cur, rule: Rule, *, limit: int = 8) -> dict:
    """What a rule would match: uncategorized transactions it would
    categorize, and categorized ones already in its category or in another."""
    cur.execute(
        "SELECT id, date, vendor, amount, card_family, category FROM transactions ORDER BY date DESC, id"
    )
    out = {"uncategorized": 0, "same": 0, "different": 0, "different_categories": {}, "examples": []}
    different: Counter = Counter()
    for t in cur.fetchall():
        if not rule.matches(normalize(t["vendor"]), t["amount"], t["card_family"]):
            continue
        category = t["category"] or ""
        if not category:
            out["uncategorized"] += 1
        elif category == rule.category:
            out["same"] += 1
        else:
            out["different"] += 1
            different[category] += 1
        if len(out["examples"]) < limit:
            out["examples"].append({
                "date": t["date"].isoformat() if t["date"] else None, "vendor": t["vendor"],
                "amount": float(t["amount"]) if t["amount"] is not None else None, "category": category,
            })
    out["different_categories"] = dict(different.most_common())
    return out


# Learning --------------------------------------------------------------------

def _stem_words(text: str) -> list[str]:
    """The vendor text without trailing store numbers and the like
    ("fuel stop 118" -> fuel stop). Only trailing words are dropped, so
    every prefix of the result is still a prefix of the text."""
    words = text.split()
    while len(words) > 1 and any(c.isdigit() for c in words[-1]):
        words.pop()
    return words


def suggest_rules(cur) -> list[dict]:
    """Rules worth proposing, learned from categories people set by hand."""
    cur.execute(
        "SELECT vendor, category, date, category_rule_id FROM transactions "
        "WHERE category IS NOT NULL AND category <> '' ORDER BY date ASC, id ASC"
    )
    # Per distinct vendor text: category counts, and the latest category.
    by_text: dict[str, dict] = {}
    for row in cur.fetchall():
        if row["category_rule_id"] is not None:
            continue  # a rule's work is not a person's choice
        text = normalize(row["vendor"])
        if not text:
            continue
        entry = by_text.setdefault(text, {"counts": Counter(), "last": None, "last_date": None, "vendor": row["vendor"]})
        entry["counts"][row["category"]] += 1
        entry["last"], entry["last_date"], entry["vendor"] = row["category"], row["date"], row["vendor"]
    if not by_text:
        return []

    # Texts by first word: a "starts with" pattern only meets texts that
    # share its first word.
    by_first: dict[str, list[str]] = defaultdict(list)
    for text in by_text:
        by_first[text.split()[0]].append(text)

    # Cached: every store of a chain ("corner cafe 12", "corner cafe 47")
    # tries the same pattern, and each try reads all of the chain's texts.
    @cache
    def evaluate(pattern: str) -> dict | None:
        counts: Counter = Counter()
        latest = (None, None)  # (date, category)
        texts = []
        for text in by_first[pattern.split()[0]]:
            if not text_matches("starts_with", pattern, text):
                continue
            entry = by_text[text]
            counts.update(entry["counts"])
            texts.append(text)
            if entry["last_date"] is not None and (latest[0] is None or entry["last_date"] > latest[0]):
                latest = (entry["last_date"], entry["last"])
        if not counts:
            return None
        category, support = counts.most_common(1)[0]
        total = sum(counts.values())
        # Enough repeats, nearly always the same category, and the most
        # recent choice agrees (a person who changed their mind wins).
        if support < MIN_SUPPORT or support / total < MIN_PRECISION or latest[1] != category:
            return None
        return {"category": category, "support": support, "total": total, "texts": texts, "last_date": latest[0]}

    chosen: dict[tuple[str, str], dict] = {}
    for text in by_text:
        words = _stem_words(text)
        # At least two telling words (or the whole name if it has fewer):
        # "city" alone would catch every vendor that starts with "city".
        telling = [i for i, w in enumerate(words) if w not in FILLER_WORDS]
        shortest = telling[1] + 1 if len(telling) >= 2 else len(words)
        for k in range(shortest, len(words) + 1):
            pattern = " ".join(words[:k])
            if len(pattern) < 3:
                continue
            found = evaluate(pattern)
            if found:
                chosen.setdefault((pattern, found["category"]), found)
                break  # the shortest pattern that holds covers the most

    # Drop a pattern another chosen pattern (same category) already covers.
    patterns = sorted(chosen, key=lambda k: len(k[0]))
    kept: dict[tuple[str, str], dict] = {}
    for pattern, category in patterns:
        if any(c == category and text_matches("starts_with", p, pattern) for p, c in kept):
            continue
        kept[(pattern, category)] = chosen[(pattern, category)]

    rules = load_rules(cur, enabled_only=False)
    cur.execute("SELECT match_type, pattern, category FROM category_rule_dismissals")
    dismissed = {(r["match_type"], r["pattern"], r["category"]) for r in cur.fetchall()}
    pending = [(normalize(t["vendor"]), t["amount"], t["card_family"]) for t in _uncategorized(cur)]

    out = []
    for (pattern, category), found in kept.items():
        if ("starts_with", pattern, category) in dismissed:
            continue
        # Already handled: an existing rule (enabled or not) matches these vendors.
        if any(any(text_matches(r.match_type, r.pattern, t) for r in rules) for t in found["texts"]):
            continue
        candidate = Rule(None, "starts_with", pattern, category)
        waiting = sum(1 for text, amount, card in pending if candidate.matches(text, amount, card))
        out.append({
            "match_type": "starts_with",
            "pattern": pattern,
            "category": category,
            "support": found["support"],
            "total": found["total"],
            "precision": round(found["support"] / found["total"], 3),
            "uncategorized": waiting,
            "last_seen": found["last_date"].isoformat() if isinstance(found["last_date"], date) else None,
            "examples": [by_text[t]["vendor"] for t in sorted(found["texts"], key=lambda t: -sum(by_text[t]["counts"].values()))][:EXAMPLES],
        })
    out.sort(key=lambda s: (-s["uncategorized"], -s["support"], s["pattern"]))
    return out[:MAX_SUGGESTIONS]

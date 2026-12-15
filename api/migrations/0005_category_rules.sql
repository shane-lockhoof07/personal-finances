-- Category rules: "a vendor that starts with X is category Y", set by a
-- person (or accepted from a suggestion the app learned from their own
-- categorizing). Rules categorize uncategorized transactions as they arrive.
--
-- Additive only, so the previous release keeps working on this schema.

CREATE TABLE category_rules (
    id              SERIAL PRIMARY KEY,
    -- How pattern is compared with the vendor text. Both are normalized
    -- first: lower case, anything but letters and digits as one space.
    --   contains:    pattern appears anywhere in the vendor text
    --   starts_with: the vendor text begins with the pattern's whole words
    --   equals:      the vendor text is exactly the pattern
    match_type      TEXT NOT NULL CHECK (match_type IN ('contains', 'starts_with', 'equals')),
    pattern         TEXT NOT NULL CHECK (length(pattern) BETWEEN 2 AND 200),
    category        TEXT NOT NULL,
    -- Optional conditions; NULL means any.
    min_amount      NUMERIC(10, 2),
    max_amount      NUMERIC(10, 2),
    card_family     TEXT,
    enabled         BOOLEAN NOT NULL DEFAULT TRUE,
    -- user: typed in. suggested: accepted from a learned suggestion.
    origin          TEXT NOT NULL DEFAULT 'user' CHECK (origin IN ('user', 'suggested')),
    -- How often it categorized a transaction, and how often a person then
    -- changed that category: a rule that keeps being corrected is wrong.
    times_applied   INTEGER NOT NULL DEFAULT 0,
    times_corrected INTEGER NOT NULL DEFAULT 0,
    last_applied_at TIMESTAMPTZ,
    created_by      INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (min_amount IS NULL OR max_amount IS NULL OR min_amount <= max_amount)
);
CREATE UNIQUE INDEX category_rules_unique ON category_rules
    (match_type, pattern, category, coalesce(card_family, ''), coalesce(min_amount, -1e9), coalesce(max_amount, 1e9));

-- Which rule set a transaction's category, until a person changes it.
ALTER TABLE transactions ADD COLUMN category_rule_id INTEGER REFERENCES category_rules(id) ON DELETE SET NULL;

-- Learned suggestions a person said no to: not suggested again.
CREATE TABLE category_rule_dismissals (
    match_type   TEXT NOT NULL,
    pattern      TEXT NOT NULL,
    category     TEXT NOT NULL,
    dismissed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    dismissed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (match_type, pattern, category)
);

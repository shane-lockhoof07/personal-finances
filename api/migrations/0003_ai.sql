-- AI category suggestions: providers (keys encrypted), per-task model
-- policy, spend accounting and limits, suggestions, and labels.

CREATE TABLE ai_providers (
    id                 SERIAL PRIMARY KEY,
    name               TEXT NOT NULL UNIQUE,
    kind               TEXT NOT NULL CHECK (kind IN ('anthropic', 'openai_compatible')),
    base_url           TEXT,
    api_key_ciphertext TEXT,
    key_last4          TEXT,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row per AI task. There is one task today: "categorize".
CREATE TABLE ai_routes (
    route              TEXT PRIMARY KEY,
    enabled            BOOLEAN NOT NULL DEFAULT FALSE,
    policy             TEXT NOT NULL DEFAULT 'fast_then_refine'
                       CHECK (policy IN ('fast_then_refine', 'fast_only', 'strong_only')),
    fast_provider_id   INTEGER REFERENCES ai_providers(id) ON DELETE SET NULL,
    fast_model         TEXT,
    fast_effort        TEXT,
    strong_provider_id INTEGER REFERENCES ai_providers(id) ON DELETE SET NULL,
    strong_model       TEXT,
    strong_effort      TEXT,
    -- Local time (TIMEZONE) when the strong model re-checks, e.g. 01:00-05:00.
    refine_window      TEXT NOT NULL DEFAULT '01:00-05:00',
    -- Monthly spend limits in USD: each user's on-demand suggestions, unless
    -- user_ai_limits says otherwise, and the overnight pass for the household.
    default_user_monthly_usd NUMERIC(10, 2) NOT NULL DEFAULT 5 CHECK (default_user_monthly_usd >= 0),
    overnight_monthly_usd    NUMERIC(10, 2) NOT NULL DEFAULT 5 CHECK (overnight_monthly_usd >= 0),
    updated_by         INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE ai_calls (
    id            BIGSERIAL PRIMARY KEY,
    at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    user_id       INTEGER REFERENCES users(id) ON DELETE SET NULL,
    route         TEXT NOT NULL,
    tier          TEXT NOT NULL,
    provider_kind TEXT NOT NULL,
    model         TEXT NOT NULL,
    ok            BOOLEAN NOT NULL,
    error_class   TEXT,
    input_tokens  INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    est_cost_usd  NUMERIC(12, 6) NOT NULL DEFAULT 0,
    latency_ms    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX ai_calls_user_at ON ai_calls (user_id, at);

-- Absent row: ai_routes.default_user_monthly_usd applies.
CREATE TABLE user_ai_limits (
    user_id     INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    monthly_usd NUMERIC(10, 2) NOT NULL CHECK (monthly_usd >= 0)
);

-- The latest suggestion per transaction and source. "history" is the
-- category this vendor was given before (no model involved).
CREATE TABLE category_suggestions (
    transaction_id TEXT NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    source         TEXT NOT NULL CHECK (source IN ('history', 'fast', 'strong')),
    category       TEXT NOT NULL,
    confidence     REAL,
    reason         TEXT,
    model          TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (transaction_id, source)
);

-- What a person chose, next to what was suggested: training and evaluation
-- data. Written when a suggested transaction is categorized.
CREATE TABLE category_labels (
    transaction_id TEXT PRIMARY KEY REFERENCES transactions(id) ON DELETE CASCADE,
    vendor         TEXT,
    amount         NUMERIC(10, 2),
    final_category TEXT NOT NULL,
    history        TEXT,
    fast           TEXT,
    strong         TEXT,
    outcome        TEXT NOT NULL CHECK (outcome IN ('accepted', 'corrected')),
    decided_by     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    decided_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

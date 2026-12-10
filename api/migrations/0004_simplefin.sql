-- Automatic card transactions through SimpleFIN (simplefin.org).
--
-- A connection is one SimpleFIN Access URL, claimed from a setup token the
-- person creates on the SimpleFIN Bridge. One Access URL can cover several
-- bank logins (SimpleFIN "connections", conn_id) and their accounts. The URL
-- carries its own credentials, so it is stored encrypted with
-- FIN_MASTER_KEYS like the AI provider keys.
--
-- An account is imported only once an admin has mapped it to one of the
-- app's cards, chosen the first date to import and confirmed the amount sign
-- against a preview.

CREATE TABLE simplefin_connections (
    id                    SERIAL PRIMARY KEY,
    label                 TEXT NOT NULL,
    -- Scheme, host and path only, for display (no credentials).
    server                TEXT NOT NULL,
    access_url_ciphertext TEXT NOT NULL,
    -- revoked: the server answered 403 (access revoked or wrong credentials).
    -- payment_required: 402, the SimpleFIN Bridge subscription lapsed.
    status                TEXT NOT NULL DEFAULT 'active'
                          CHECK (status IN ('active', 'revoked', 'payment_required')),
    -- The server's errlist from the latest request: bank logins that need
    -- attention on the Bridge site, rate-limit warnings.
    last_errors           JSONB NOT NULL DEFAULT '[]',
    -- Requests made today (server-local date), to stay well inside SimpleFIN's
    -- expected 24 a day: past that, access tokens can be disabled.
    request_day           DATE,
    request_count         INTEGER NOT NULL DEFAULT 0,
    created_by            INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE simplefin_accounts (
    connection_id    INTEGER NOT NULL REFERENCES simplefin_connections(id) ON DELETE CASCADE,
    id               TEXT NOT NULL,                     -- the server's account id
    conn_id          TEXT,                              -- the bank login it belongs to
    org_name         TEXT,
    name             TEXT,
    currency         TEXT,
    balance          NUMERIC(14, 2),
    balance_date     TIMESTAMPTZ,
    -- The app's card this account feeds (a parser card_name, e.g. amex_blue).
    -- NULL: not imported.
    card_issuer      TEXT,
    -- Nothing dated before this is imported, so the CSV history and SimpleFIN
    -- never cover the same days for one card.
    import_from      DATE,
    -- SimpleFIN amounts are positive for money into the account, so a card
    -- purchase is negative; the app stores purchases as positive.
    invert_amount    BOOLEAN NOT NULL DEFAULT TRUE,
    enabled          BOOLEAN NOT NULL DEFAULT FALSE,
    last_synced_at   TIMESTAMPTZ,
    last_sync_result JSONB,
    PRIMARY KEY (connection_id, id),
    CHECK (NOT enabled OR (card_issuer IS NOT NULL AND import_from IS NOT NULL))
);

-- The source's own id for a transaction ("simplefin:<account>:<id>"); NULL
-- for rows from CSV statements. These rows are de-duplicated on this, not on
-- the vendor text, which differs from the statement's.
ALTER TABLE transactions ADD COLUMN external_id TEXT;
CREATE UNIQUE INDEX transactions_external_id ON transactions (external_id) WHERE external_id IS NOT NULL;

-- SimpleFIN rows a person deleted as duplicates: the sync must not bring
-- them back (they stay inside its look-back window for days).
CREATE TABLE simplefin_deleted (
    external_id TEXT PRIMARY KEY,
    deleted_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    deleted_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Pairs a person marked "not a duplicate" (two real, identical purchases),
-- so the duplicate check stops listing them. a < b.
CREATE TABLE duplicate_dismissals (
    a          TEXT NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    b          TEXT NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (a, b),
    CHECK (a < b)
);

-- Phone notifications through ntfy: once a day, at the hour a person chose,
-- "N new transactions to categorize" if any arrived since their last notice.
--
-- Additive only, so the previous release keeps working on this schema.

-- When a row was added to the ledger (by an upload, SimpleFIN or by hand).
-- Rows from before this migration stay NULL: they are never "new".
ALTER TABLE transactions ADD COLUMN added_at TIMESTAMPTZ;
ALTER TABLE transactions ALTER COLUMN added_at SET DEFAULT now();
CREATE INDEX transactions_uncategorized_added ON transactions (added_at)
    WHERE category IS NULL OR category = '';

CREATE TABLE notification_subscriptions (
    user_id          INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    -- The topic name is the secret (whoever knows it can read the topic);
    -- sealed with the master key, context "user:<id>:ntfy_topic".
    topic_ciphertext TEXT NOT NULL,
    -- Local hour (the app's time zone) of the daily check.
    hour             INTEGER NOT NULL DEFAULT 8 CHECK (hour BETWEEN 0 AND 23),
    -- The last local day checked, so a day sends at most once.
    checked_on       DATE,
    -- The last notice sent: transactions added after it are "new".
    last_sent_at     TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

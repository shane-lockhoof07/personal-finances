-- The spending pages and the monthly report read one month at a time, and
-- without an index each of those queries read the whole ledger.
--
-- An index only, so the previous release keeps working on this schema.
CREATE INDEX IF NOT EXISTS transactions_year_month ON transactions (year, month);

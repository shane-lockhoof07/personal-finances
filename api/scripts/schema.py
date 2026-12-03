"""
The schema as it stood before versioned migrations (migration 0001).

It is idempotent and upgrades a database from any earlier version of the app,
so it runs as the first migration: on a fresh database it creates the
tables, and on a restored older dump it brings it up to the 0001 baseline.
Later changes are numbered SQL files in ``migrations/``.

Every statement is idempotent (``CREATE TABLE/INDEX IF NOT EXISTS``, seed-only-
when-empty), so it is safe to run repeatedly and against a database at any prior
version. It never drops or overwrites existing data.
"""


def initialize_schema(conn, commit=True):
    """Create any missing tables/indexes and seed first-run reference data.

    ``conn`` is a psycopg2 connection. Uses its own cursor and commits at the
    end (works whether or not autocommit is set on the connection).
    """
    with conn.cursor() as cur:
        # Transactions table.
        #
        # card_issuer is the specific card (e.g. capone_venture_x) used for
        # display; card_family is the coarse identity used for de-duplication.
        # Variants that share an identical statement structure can't be told
        # apart by content, so dedup keys on the family — see scripts/card_family.
        cur.execute("""
        CREATE TABLE IF NOT EXISTS transactions (
            id TEXT PRIMARY KEY,
            card_issuer TEXT,
            card_family TEXT,
            date DATE,
            month INTEGER,
            day INTEGER,
            year INTEGER,
            amount NUMERIC(10,2),
            vendor TEXT,
            category TEXT,
            line_id INTEGER
        );
        """)

        # Upgrade older databases that predate card_family (idempotent).
        cur.execute("""
        ALTER TABLE transactions ADD COLUMN IF NOT EXISTS card_family TEXT;
        """)

        # Backfill card_family from card_issuer for any rows missing it. This
        # CASE must mirror scripts/card_family.py::card_family (kept in SQL so the
        # migration is self-contained). Unmatched cards fall back to the issuer.
        cur.execute("""
        UPDATE transactions SET card_family = CASE lower(coalesce(card_issuer, ''))
            WHEN 'capone_venture'   THEN 'capital_one'
            WHEN 'capone_venture_x' THEN 'capital_one'
            WHEN 'citi_custom'      THEN 'citi'
            WHEN 'citi_double'      THEN 'citi'
            WHEN 'amex_blue'        THEN 'amex'
            WHEN 'amex_delta'       THEN 'amex'
            ELSE lower(coalesce(card_issuer, ''))
        END
        WHERE card_family IS NULL OR card_family = '';
        """)

        # A transaction is logically identified by its FAMILY, date, amount,
        # vendor and line within the file — NOT by the random `id` and NOT by the
        # specific card (a Venture-vs-Venture-X relabel must not be a new row).
        # The parser's INSERT ... ON CONFLICT DO NOTHING relies on this unique key
        # to skip already-imported rows.
        #
        # Older databases enforced uniqueness on (card_issuer, line_id, date,
        # vendor) — and crucially it was a CONSTRAINT, not a bare index, so a plain
        # DROP INDEX silently leaves it in place. Drop the constraint first (if
        # present), then any same-named index, so this works from every prior state.
        cur.execute("ALTER TABLE transactions DROP CONSTRAINT IF EXISTS unique_transaction;")
        cur.execute("DROP INDEX IF EXISTS unique_transaction;")

        # Realign line_id with the parser's occurrence-index scheme. The parser now
        # assigns line_id = the 0-based occurrence index of a transaction within its
        # (card_family, date, amount, vendor) group (not a file-position value).
        # Existing rows carry the OLD positional line_ids, so without this a re-parse
        # would compute different line_ids, miss the unique index, and insert a
        # one-time phantom duplicate of every existing row. Recompute each row's
        # line_id as a dense rank within its group: the Kth row gets K-1, producing
        # the same {0..N-1} set a re-parse produces, so existing rows match.
        # Original file order is unrecoverable and irrelevant — only the set per
        # group must match. ORDER BY id makes it deterministic and idempotent.
        # Must run AFTER the index is dropped (intermediate states transiently
        # collide) and BEFORE the dedup-collapse below (which keys on line_id).
        cur.execute("""
        WITH ranked AS (
            SELECT id,
                   (row_number() OVER (
                       PARTITION BY card_family, date, amount, vendor
                       ORDER BY id
                   ) - 1) AS new_line_id
            FROM transactions
        )
        UPDATE transactions t
        SET line_id = ranked.new_line_id
        FROM ranked
        WHERE t.id = ranked.id;
        """)

        # Collapse duplicates under the new family key before creating the unique
        # index (otherwise CREATE would fail). Keep exactly ONE row per key,
        # preferring a categorized row so a categorization is never discarded.
        # This is robust for any collision count (2-way or N-way): it deletes every
        # row whose ctid is not the chosen keeper for its group.
        cur.execute("""
        DELETE FROM transactions
        WHERE ctid IN (
            SELECT ctid FROM (
                SELECT ctid,
                       row_number() OVER (
                           PARTITION BY card_family, date, amount, vendor, line_id
                           ORDER BY
                               -- categorized rows first (kept), blanks last
                               (CASE WHEN category IS NULL OR category = '' THEN 1 ELSE 0 END),
                               ctid
                       ) AS rn
                FROM transactions
            ) ranked
            WHERE rn > 1
        );
        """)
        cur.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS unique_transaction
        ON transactions (card_family, date, amount, vendor, line_id);
        """)

        # Categories table
        cur.execute("""
        CREATE TABLE IF NOT EXISTS categories (
            name TEXT PRIMARY KEY,
            rank INTEGER
        );
        """)

        # Budget table
        cur.execute("""
        CREATE TABLE IF NOT EXISTS budget (
            category TEXT PRIMARY KEY,
            amount NUMERIC(10,2),
            item_type TEXT
        );
        """)
        # item_type was added after the budget table first shipped. CREATE ... IF
        # NOT EXISTS never alters an existing table, so upgrade older databases
        # explicitly (idempotent — no-op once the column exists).
        cur.execute("""
        ALTER TABLE budget ADD COLUMN IF NOT EXISTS item_type TEXT;
        """)

        # Net worth table.
        #
        # Historically one row per (year, month) holding the month's totals.
        # Balances are now tracked per account, so the grain is
        # (year, month, account) and the monthly totals are derived with
        # SUM(...) GROUP BY year, month.
        cur.execute("""
        CREATE TABLE IF NOT EXISTS net_worth (
            year TEXT,
            month TEXT,
            savings NUMERIC(12,2),
            investments NUMERIC(12,2),
            PRIMARY KEY (year, month)
        );
        """)

        # Upgrade pre-account installs in place. Rows written before accounts
        # existed carry no attribution, so they collapse to a single
        # 'Unidentified' account per month -- which is exactly what they were.
        cur.execute("""
        ALTER TABLE net_worth ADD COLUMN IF NOT EXISTS account TEXT;
        """)
        cur.execute("""
        UPDATE net_worth SET account = 'Unidentified'
        WHERE account IS NULL OR btrim(account) = '';
        """)
        cur.execute("""
        ALTER TABLE net_worth ALTER COLUMN account SET DEFAULT 'Unidentified';
        """)
        cur.execute("""
        ALTER TABLE net_worth ALTER COLUMN account SET NOT NULL;
        """)
        # Repoint the primary key onto the new grain. Guarded on the current
        # column list so re-running against an already-migrated table is a
        # no-op rather than an error.
        cur.execute("""
        DO $$
        DECLARE
            pk_name TEXT;
            pk_cols TEXT;
        BEGIN
            SELECT con.conname,
                   string_agg(att.attname, ',' ORDER BY att.attname)
              INTO pk_name, pk_cols
              FROM pg_constraint con
              JOIN pg_attribute att
                ON att.attrelid = con.conrelid
               AND att.attnum = ANY (con.conkey)
             WHERE con.conrelid = 'net_worth'::regclass
               AND con.contype = 'p'
             GROUP BY con.conname;

            IF pk_name IS NOT NULL AND pk_cols = 'month,year' THEN
                EXECUTE format('ALTER TABLE net_worth DROP CONSTRAINT %I', pk_name);
                ALTER TABLE net_worth
                    ADD CONSTRAINT net_worth_pkey PRIMARY KEY (year, month, account);
            END IF;
        END $$;
        """)

        # Income table
        cur.execute("""
        CREATE TABLE IF NOT EXISTS income (
            year INTEGER,
            month TEXT,
            amount NUMERIC(10,2),
            PRIMARY KEY (year, month)
        );
        """)

        # Rent table
        cur.execute("""
        CREATE TABLE IF NOT EXISTS rent (
            year INTEGER,
            month TEXT,
            amount NUMERIC(10,2),
            PRIMARY KEY (year, month)
        );
        """)

        # Money transfers table
        cur.execute("""
        CREATE TABLE IF NOT EXISTS money_transfers (
            id TEXT PRIMARY KEY,
            date DATE,
            year TEXT,
            month INTEGER,
            amount NUMERIC(10,2),
            type TEXT,
            description TEXT
        );
        """)

        # Money schedule table
        cur.execute("""
        CREATE TABLE IF NOT EXISTS money_schedule (
            id SERIAL PRIMARY KEY,
            date DATE,
            source TEXT,
            amount NUMERIC(10,2)
        );
        """)

        # Stock vesting schedule (Net Worth -> Stock Vesting).
        cur.execute("""
        CREATE TABLE IF NOT EXISTS stock_vesting_schedule (
            id SERIAL PRIMARY KEY,
            vesting_date DATE,
            shares INTEGER,
            company VARCHAR(255),
            waived BOOLEAN
        );
        """)

        # Transaction processing state table
        cur.execute("""
        CREATE TABLE IF NOT EXISTS transaction_processing_state (
            card_name TEXT PRIMARY KEY,
            last_line INTEGER
        );
        """)

        # Misformatted transactions table
        cur.execute("""
        CREATE TABLE IF NOT EXISTS misformatted_transactions (
            id SERIAL PRIMARY KEY,
            data JSONB
        );
        """)

        # Settings / presets table
        cur.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value JSONB
        );
        """)

        # Recurring defaults for Money Schedule prefilling
        cur.execute("""
        CREATE TABLE IF NOT EXISTS recurring_defaults (
            id SERIAL PRIMARY KEY,
            day INTEGER NOT NULL,
            source TEXT NOT NULL,
            amount NUMERIC(10,2) NOT NULL DEFAULT 0
        );
        """)

        # Monthly investment contribution history. Each row sets the monthly
        # investment amount effective from (start_year, start_month) onward,
        # until a later row supersedes it. Used by the relative-to-income and
        # report calculations to subtract investments per month.
        cur.execute("""
        CREATE TABLE IF NOT EXISTS investment_history (
            id SERIAL PRIMARY KEY,
            start_year INTEGER NOT NULL,
            start_month INTEGER NOT NULL,
            amount NUMERIC(10,2) NOT NULL DEFAULT 0,
            UNIQUE (start_year, start_month)
        );
        """)

        # Annual balance sheet table
        cur.execute("""
        CREATE TABLE IF NOT EXISTS annual_balance_sheet (
            item_id TEXT PRIMARY KEY,
            type TEXT NOT NULL,
            category TEXT NOT NULL,
            name TEXT NOT NULL,
            annual_data JSONB,
            status TEXT DEFAULT 'active'
        );
        """)

        # Users table for authentication
        cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'viewer',
            created_at TIMESTAMPTZ DEFAULT now()
        );
        """)

        # Role-based access (admin/viewer). For databases created before the
        # role column existed, add it and promote the earliest-created account
        # to admin so there is always at least one admin who can manage users.
        cur.execute("""
        ALTER TABLE users ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'viewer';
        """)
        cur.execute("""
        UPDATE users SET role = 'admin'
        WHERE id = (SELECT id FROM users ORDER BY created_at, id LIMIT 1)
          AND NOT EXISTS (SELECT 1 FROM users WHERE role = 'admin');
        """)

        # The old sign-in's key/value store (invite code, JWT secret). Kept so
        # an old dump upgrades cleanly; migration 0002 drops it.
        cur.execute("""
        CREATE TABLE IF NOT EXISTS auth_config (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        """)

    if commit:
        conn.commit()

-- Sign-in: argon2id passwords, server-side sessions, roles, an audit log.

ALTER TABLE users ADD COLUMN IF NOT EXISTS display_name TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS password_changed_at TIMESTAMPTZ;
ALTER TABLE users ADD COLUMN IF NOT EXISTS last_login_at TIMESTAMPTZ;

UPDATE users SET display_name = username WHERE display_name IS NULL OR display_name = '';

-- The old sign-in stored bcrypt hashes. They are not carried over: each
-- account gets a new password (`python cli.py set-password`, or an admin
-- resets it). An empty hash matches no password.
UPDATE users SET password_hash = '' WHERE password_hash NOT LIKE '$argon2id$%';

-- Roles were admin and viewer; member is new (records and edits, no admin).
UPDATE users SET role = 'viewer' WHERE role NOT IN ('admin', 'member', 'viewer');
ALTER TABLE users ADD CONSTRAINT users_role_check CHECK (role IN ('admin', 'member', 'viewer'));

CREATE TABLE sessions (
    token_hash   TEXT PRIMARY KEY,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at   TIMESTAMPTZ NOT NULL,
    user_agent   TEXT,
    ip           TEXT
);
CREATE INDEX sessions_user ON sessions (user_id);

CREATE TABLE audit_events (
    id          BIGSERIAL PRIMARY KEY,
    at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    actor_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action      TEXT NOT NULL,
    target_type TEXT,
    target_id   TEXT,
    ip          TEXT,
    detail      JSONB,
    success     BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE INDEX audit_events_at ON audit_events (at);

-- The invite code and JWT secret of the old sign-in.
DROP TABLE IF EXISTS auth_config;

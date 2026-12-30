CREATE TABLE IF NOT EXISTS statintel.auth_users (
    user_id BIGSERIAL PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT,
    role TEXT NOT NULL DEFAULT 'user'
        CHECK (role IN ('administrator', 'crue', 'user')),
    email_verified BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    google_sub TEXT UNIQUE,
    discord_user_id TEXT UNIQUE,
    verification_token_hash TEXT,
    verification_expires_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS statintel.auth_oauth_states (
    state_hash TEXT PRIMARY KEY,
    provider TEXT NOT NULL CHECK (provider IN ('google', 'discord')),
    purpose TEXT NOT NULL CHECK (purpose IN ('login', 'link')),
    user_id BIGINT REFERENCES statintel.auth_users(user_id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((purpose = 'login' AND user_id IS NULL) OR
           (purpose = 'link' AND user_id IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS statintel.auth_login_codes (
    code_hash TEXT PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES statintel.auth_users(user_id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_auth_oauth_states_expires
    ON statintel.auth_oauth_states(expires_at);
CREATE INDEX IF NOT EXISTS idx_auth_login_codes_expires
    ON statintel.auth_login_codes(expires_at);
CREATE INDEX IF NOT EXISTS idx_auth_users_role
    ON statintel.auth_users(role);

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA statintel TO fisheries;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA statintel TO fisheries;
ALTER DEFAULT PRIVILEGES IN SCHEMA statintel
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO fisheries;
ALTER DEFAULT PRIVILEGES IN SCHEMA statintel
    GRANT USAGE, SELECT ON SEQUENCES TO fisheries;

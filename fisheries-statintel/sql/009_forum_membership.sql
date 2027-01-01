ALTER TABLE statintel.auth_users
    ADD COLUMN IF NOT EXISTS display_name TEXT,
    ADD COLUMN IF NOT EXISTS phone_number TEXT,
    ADD COLUMN IF NOT EXISTS forum_approved BOOLEAN NOT NULL DEFAULT FALSE;

CREATE INDEX IF NOT EXISTS idx_auth_users_forum_applications
    ON statintel.auth_users(created_at)
    WHERE forum_approved = FALSE AND display_name IS NOT NULL;

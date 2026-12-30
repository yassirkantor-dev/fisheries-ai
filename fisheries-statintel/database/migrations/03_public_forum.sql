BEGIN;

CREATE SCHEMA IF NOT EXISTS fisheries_knowledge;

CREATE TABLE IF NOT EXISTS fisheries_knowledge.forum_threads (
    thread_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title TEXT NOT NULL CHECK (char_length(title) BETWEEN 3 AND 160),
    author_name TEXT NOT NULL CHECK (char_length(author_name) BETWEEN 2 AND 80),
    body TEXT NOT NULL CHECK (char_length(body) BETWEEN 3 AND 3000),
    status TEXT NOT NULL DEFAULT 'published'
        CHECK (status IN ('published','hidden','closed')),
    discord_message_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fisheries_knowledge.forum_replies (
    reply_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    thread_id UUID NOT NULL
        REFERENCES fisheries_knowledge.forum_threads(thread_id)
        ON DELETE CASCADE,
    author_name TEXT NOT NULL CHECK (char_length(author_name) BETWEEN 2 AND 80),
    body TEXT NOT NULL CHECK (char_length(body) BETWEEN 2 AND 2000),
    status TEXT NOT NULL DEFAULT 'published'
        CHECK (status IN ('published','hidden')),
    discord_message_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_forum_threads_created
    ON fisheries_knowledge.forum_threads(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_forum_replies_thread
    ON fisheries_knowledge.forum_replies(thread_id, created_at);

COMMIT;

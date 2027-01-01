CREATE TABLE IF NOT EXISTS statintel.kaggle_search_runs (
    search_run_id BIGSERIAL PRIMARY KEY,
    run_id BIGINT,
    query TEXT NOT NULL,
    searched_at TIMESTAMPTZ,
    status TEXT,
    discovered INTEGER NOT NULL DEFAULT 0,
    inserted_count INTEGER NOT NULL DEFAULT 0,
    duplicate_count INTEGER NOT NULL DEFAULT 0,
    archive_path TEXT NOT NULL UNIQUE,
    raw_payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS statintel.kaggle_search_items (
    search_item_id BIGSERIAL PRIMARY KEY,
    search_run_id BIGINT NOT NULL
        REFERENCES statintel.kaggle_search_runs(search_run_id) ON DELETE CASCADE,
    dataset_ref TEXT,
    title TEXT,
    description TEXT,
    license_name TEXT,
    publisher TEXT,
    source_url TEXT,
    raw_item JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (search_run_id, dataset_ref)
);

CREATE INDEX IF NOT EXISTS idx_kaggle_search_runs_query
    ON statintel.kaggle_search_runs USING gin(to_tsvector('simple', query));
CREATE INDEX IF NOT EXISTS idx_kaggle_search_items_title
    ON statintel.kaggle_search_items USING gin(to_tsvector('simple', COALESCE(title,'')));
CREATE INDEX IF NOT EXISTS idx_kaggle_search_items_license
    ON statintel.kaggle_search_items(license_name);
CREATE INDEX IF NOT EXISTS idx_kaggle_search_items_source_url
    ON statintel.kaggle_search_items(source_url);

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA statintel TO fisheries;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA statintel TO fisheries;

CREATE TABLE IF NOT EXISTS statintel.observations (
    observation_id BIGSERIAL PRIMARY KEY,
    dataset_id BIGINT NOT NULL
        REFERENCES statintel.datasets(dataset_id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    category TEXT NOT NULL,
    country TEXT,
    region TEXT,
    species TEXT,
    year SMALLINT CHECK (year IS NULL OR year BETWEEN 1900 AND 2200),
    period_label TEXT,
    metric TEXT NOT NULL,
    value NUMERIC(28, 8) NOT NULL,
    unit TEXT,
    source_url TEXT NOT NULL,
    dimensions JSONB NOT NULL DEFAULT '{}'::jsonb,
    natural_key TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (dataset_id, natural_key)
);

CREATE INDEX IF NOT EXISTS idx_statintel_observations_source_category_year
    ON statintel.observations (source, category, year);
CREATE INDEX IF NOT EXISTS idx_statintel_observations_region_metric
    ON statintel.observations (region, metric);
CREATE INDEX IF NOT EXISTS idx_statintel_observations_dimensions
    ON statintel.observations USING GIN (dimensions);

GRANT SELECT, INSERT, UPDATE, DELETE
    ON statintel.observations TO fisheries;
GRANT USAGE, SELECT
    ON SEQUENCE statintel.observations_observation_id_seq TO fisheries;

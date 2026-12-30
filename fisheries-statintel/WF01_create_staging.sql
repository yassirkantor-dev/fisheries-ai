-- Jalankan sekali pada database fisheries sebelum workflow n8n dieksekusi.
CREATE SCHEMA IF NOT EXISTS fisheries_data;

CREATE TABLE IF NOT EXISTS fisheries_data.ingestion_staging (
    staging_id BIGSERIAL PRIMARY KEY,
    source_file TEXT NOT NULL,
    row_number INTEGER NOT NULL,
    row_data JSONB NOT NULL,
    imported_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ingestion_staging_source_row UNIQUE (source_file, row_number)
);

CREATE INDEX IF NOT EXISTS idx_ingestion_staging_imported_at
    ON fisheries_data.ingestion_staging (imported_at);

-- Pemeriksaan hasil impor:
SELECT source_file, COUNT(*) AS imported_rows, MAX(imported_at) AS last_import
FROM fisheries_data.ingestion_staging
GROUP BY source_file
ORDER BY source_file;

CREATE SCHEMA IF NOT EXISTS statintel;
CREATE TABLE IF NOT EXISTS statintel.sources (
 source_id BIGSERIAL PRIMARY KEY, source_name TEXT NOT NULL, source_type TEXT NOT NULL,
 base_url TEXT, enabled BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMPTZ DEFAULT now(),
 UNIQUE(source_name,base_url));
CREATE TABLE IF NOT EXISTS statintel.datasets (
 dataset_id BIGSERIAL PRIMARY KEY, source_id BIGINT REFERENCES statintel.sources(source_id),
 external_id TEXT, title TEXT NOT NULL, description TEXT, source_url TEXT NOT NULL UNIQUE,
 format TEXT, license TEXT, publisher TEXT, retrieved_at TIMESTAMPTZ DEFAULT now(),
 checksum TEXT, archive_path TEXT, validation_status TEXT DEFAULT 'PENDING',
 record_count BIGINT, metadata JSONB DEFAULT '{}'::jsonb);
CREATE TABLE IF NOT EXISTS statintel.records (
 record_id BIGSERIAL PRIMARY KEY, dataset_id BIGINT NOT NULL REFERENCES statintel.datasets(dataset_id) ON DELETE CASCADE,
 row_number BIGINT NOT NULL, payload JSONB NOT NULL, data_status TEXT DEFAULT 'OBSERVED'
 CHECK(data_status IN ('OBSERVED','DERIVED','ESTIMATED','AI_ENRICHED','MISSING')),
 validation_notes JSONB DEFAULT '[]'::jsonb, created_at TIMESTAMPTZ DEFAULT now(),
 updated_at TIMESTAMPTZ DEFAULT now(), UNIQUE(dataset_id,row_number));
CREATE TABLE IF NOT EXISTS statintel.agent_runs (
 run_id BIGSERIAL PRIMARY KEY, agent_name TEXT NOT NULL, task_type TEXT NOT NULL,
 status TEXT DEFAULT 'QUEUED', input JSONB DEFAULT '{}'::jsonb, output JSONB DEFAULT '{}'::jsonb,
 error TEXT, started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ, created_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE IF NOT EXISTS statintel.audit_log (
 audit_id BIGSERIAL PRIMARY KEY, table_name TEXT NOT NULL, record_id BIGINT, action TEXT NOT NULL,
 before_value JSONB, after_value JSONB, actor TEXT DEFAULT 'dashboard', changed_at TIMESTAMPTZ DEFAULT now());
CREATE INDEX IF NOT EXISTS idx_statintel_records_dataset ON statintel.records(dataset_id);
CREATE INDEX IF NOT EXISTS idx_statintel_records_payload ON statintel.records USING gin(payload);
CREATE INDEX IF NOT EXISTS idx_statintel_datasets_title ON statintel.datasets USING gin(to_tsvector('simple',title));
GRANT USAGE ON SCHEMA statintel TO fisheries;
GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA statintel TO fisheries;
GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA statintel TO fisheries;
ALTER DEFAULT PRIVILEGES IN SCHEMA statintel GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO fisheries;
ALTER DEFAULT PRIVILEGES IN SCHEMA statintel GRANT USAGE,SELECT ON SEQUENCES TO fisheries;

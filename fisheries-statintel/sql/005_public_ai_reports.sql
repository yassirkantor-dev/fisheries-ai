CREATE TABLE IF NOT EXISTS statintel.public_ai_reports (
    report_id BIGSERIAL PRIMARY KEY,
    generated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    source_updated_at TIMESTAMPTZ NOT NULL,
    model TEXT NOT NULL,
    source_urls JSONB NOT NULL,
    report_data JSONB NOT NULL,
    ai_summary TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_public_ai_reports_generated_at
    ON statintel.public_ai_reports (generated_at DESC);

GRANT SELECT, INSERT ON statintel.public_ai_reports TO fisheries;
GRANT USAGE, SELECT
    ON SEQUENCE statintel.public_ai_reports_report_id_seq TO fisheries;

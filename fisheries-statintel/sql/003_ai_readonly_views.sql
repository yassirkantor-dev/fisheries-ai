DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'statintel_agent_ro') THEN
        CREATE ROLE statintel_agent_ro LOGIN;
    END IF;
END
$$;

CREATE OR REPLACE VIEW statintel.v_agent_summary AS
SELECT
    (SELECT count(*) FROM statintel.datasets) AS dataset_count,
    (SELECT count(*) FROM statintel.records) AS record_count;

CREATE OR REPLACE VIEW statintel.v_agent_datasets AS
SELECT dataset_id,title,publisher,source_url,format,validation_status,
       record_count,retrieved_at
FROM statintel.datasets;

CREATE OR REPLACE VIEW statintel.v_agent_records AS
SELECT r.record_id,r.dataset_id,d.title,d.validation_status,d.retrieved_at,
       r.row_number,r.payload,r.data_status
FROM statintel.records AS r
JOIN statintel.datasets AS d ON d.dataset_id=r.dataset_id;

GRANT CONNECT ON DATABASE fisheries TO statintel_agent_ro;
GRANT USAGE ON SCHEMA statintel TO statintel_agent_ro;
REVOKE ALL ON ALL TABLES IN SCHEMA statintel FROM statintel_agent_ro;
REVOKE CREATE ON SCHEMA statintel FROM statintel_agent_ro;
GRANT SELECT ON statintel.v_agent_summary,
                statintel.v_agent_datasets,
                statintel.v_agent_records
TO statintel_agent_ro;

-- Set a unique secret interactively after applying this migration:
-- psql: \password statintel_agent_ro

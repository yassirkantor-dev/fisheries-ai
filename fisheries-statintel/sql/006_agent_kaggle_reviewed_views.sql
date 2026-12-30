CREATE OR REPLACE VIEW statintel.v_agent_kaggle_datasets AS
SELECT
    dataset_id,
    title,
    publisher,
    source_url,
    license,
    validation_status,
    record_count,
    retrieved_at,
    metadata
FROM statintel.datasets
WHERE validation_status = 'KAGGLE_REVIEWED';

CREATE OR REPLACE VIEW statintel.v_agent_kaggle_records AS
SELECT
    r.record_id,
    r.dataset_id,
    d.title,
    d.source_url,
    d.validation_status,
    d.retrieved_at,
    r.row_number,
    r.payload,
    r.data_status
FROM statintel.records AS r
JOIN statintel.datasets AS d USING (dataset_id)
WHERE d.validation_status = 'KAGGLE_REVIEWED'
  AND r.data_status = 'AI_ENRICHED';

GRANT SELECT ON statintel.v_agent_kaggle_datasets,
                statintel.v_agent_kaggle_records
TO statintel_agent_ro;

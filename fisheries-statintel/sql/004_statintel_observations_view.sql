CREATE OR REPLACE VIEW statintel.v_agent_observations AS
SELECT
    o.dataset_id,
    d.title AS dataset_title,
    o.source,
    o.category,
    o.country,
    o.region,
    o.species,
    o.year,
    o.period_label,
    o.metric,
    o.value,
    o.unit,
    o.source_url,
    o.updated_at
FROM statintel.observations AS o
JOIN statintel.datasets AS d ON d.dataset_id = o.dataset_id
WHERE d.validation_status IN ('VALIDATED', 'VALIDATED_WITH_WARNINGS');

GRANT SELECT ON statintel.v_agent_observations TO statintel_agent_ro;

BEGIN;

CREATE INDEX IF NOT EXISTS ix_indicator_obs_region_code
ON statintel.indicator_observations (region_code);

CREATE INDEX IF NOT EXISTS ix_region_master_parent_code
ON fisheries_data.region_master (parent_region_code);

ALTER TABLE statintel.indicator_observations
ADD CONSTRAINT fk_indicator_obs_region
FOREIGN KEY (region_code)
REFERENCES fisheries_data.region_master (region_code)
NOT VALID;

ALTER TABLE statintel.ntn_price_observations
ADD CONSTRAINT fk_ntn_price_region
FOREIGN KEY (region_code)
REFERENCES fisheries_data.region_master (region_code)
NOT VALID;

ALTER TABLE statintel.ntn_index_series
ADD CONSTRAINT fk_ntn_index_region
FOREIGN KEY (region_code)
REFERENCES fisheries_data.region_master (region_code)
NOT VALID;

ALTER TABLE fisheries_data.region_master
ADD CONSTRAINT fk_region_master_parent
FOREIGN KEY (parent_region_code)
REFERENCES fisheries_data.region_master (region_code)
NOT VALID;

ALTER TABLE statintel.indicator_observations
VALIDATE CONSTRAINT fk_indicator_obs_region;

ALTER TABLE statintel.ntn_price_observations
VALIDATE CONSTRAINT fk_ntn_price_region;

ALTER TABLE statintel.ntn_index_series
VALIDATE CONSTRAINT fk_ntn_index_region;

ALTER TABLE fisheries_data.region_master
VALIDATE CONSTRAINT fk_region_master_parent;

COMMIT;
-- Jalankan sebagai pemilik database/schema setelah 01_import_verified_seed.sql sukses.
-- Role AI Agent hanya boleh membaca VIEW yang disediakan, bukan tabel mentah.

CREATE OR REPLACE VIEW fisheries_data.v_agent_fisher_population AS
SELECT year,region_code,region_name,fishers_sea_capture_persons,source,status
FROM fisheries_data.fisher_population_annual;

CREATE OR REPLACE VIEW fisheries_data.v_agent_capture_production AS
SELECT year,region_code,region_name,marine_volume_ton,marine_value_thousand_rp,
       inland_volume_ton,inland_value_thousand_rp,
       marine_volume_ton + inland_volume_ton AS total_volume_ton,
       (marine_value_thousand_rp + inland_value_thousand_rp) * 1000 AS total_value_rp,
       source,status
FROM fisheries_data.capture_production_district_annual;

CREATE OR REPLACE VIEW fisheries_data.v_agent_province_production AS
SELECT year,region_code,region_name,marine_volume_kg,marine_value_rp,
       inland_volume_kg,inland_value_rp,total_volume_kg,total_value_rp,
       total_value_rp/NULLIF(total_volume_kg,0) AS implied_value_rp_per_kg,
       source,status
FROM fisheries_data.capture_production_province_annual;

DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='fisheries_agent_ro') THEN
   CREATE ROLE fisheries_agent_ro LOGIN;
 END IF;
END $$;

GRANT CONNECT ON DATABASE fisheries TO fisheries_agent_ro;
GRANT USAGE ON SCHEMA fisheries_data TO fisheries_agent_ro;
REVOKE ALL ON ALL TABLES IN SCHEMA fisheries_data FROM fisheries_agent_ro;
REVOKE CREATE ON SCHEMA fisheries_data FROM fisheries_agent_ro;
GRANT SELECT ON fisheries_data.v_agent_fisher_population,
                fisheries_data.v_agent_capture_production,
                fisheries_data.v_agent_province_production,
                fisheries_data.v_capture_production_comparison,
                fisheries_data.v_data_coverage
TO fisheries_agent_ro;

-- Set password interaktif setelah script ini:
-- psql: \password fisheries_agent_ro

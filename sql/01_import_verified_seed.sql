-- AI Fisheries Intelligence Jawa Barat
-- Jalankan pada database `fisheries` sebagai pemilik database/schema.
-- File CSV harus sudah disalin ke /tmp di dalam container PostgreSQL.

CREATE SCHEMA IF NOT EXISTS fisheries_data;

CREATE TABLE IF NOT EXISTS fisheries_data.region_master (
    region_code varchar(10) PRIMARY KEY,
    region_name text NOT NULL,
    region_type text NOT NULL CHECK (region_type IN ('province','regency','city')),
    parent_region_code varchar(10),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS fisheries_data.fisher_population_annual (
    year smallint NOT NULL CHECK (year BETWEEN 1900 AND 2100),
    region_code varchar(10) NOT NULL,
    region_name text NOT NULL,
    fishers_sea_capture_persons integer CHECK (fishers_sea_capture_persons >= 0),
    source text,
    status text NOT NULL DEFAULT 'unverified',
    PRIMARY KEY (year, region_code)
);

CREATE TABLE IF NOT EXISTS fisheries_data.capture_production_district_annual (
    year smallint NOT NULL CHECK (year BETWEEN 1900 AND 2100),
    region_code varchar(10) NOT NULL,
    region_name text NOT NULL,
    marine_volume_ton numeric CHECK (marine_volume_ton >= 0),
    marine_value_thousand_rp numeric CHECK (marine_value_thousand_rp >= 0),
    inland_volume_ton numeric CHECK (inland_volume_ton >= 0),
    inland_value_thousand_rp numeric CHECK (inland_value_thousand_rp >= 0),
    source text,
    status text NOT NULL DEFAULT 'unverified',
    PRIMARY KEY (year, region_code)
);

CREATE TABLE IF NOT EXISTS fisheries_data.capture_production_province_annual (
    year smallint PRIMARY KEY CHECK (year BETWEEN 1900 AND 2100),
    region_code varchar(10) NOT NULL,
    region_name text NOT NULL,
    marine_volume_kg numeric CHECK (marine_volume_kg >= 0),
    marine_value_rp numeric CHECK (marine_value_rp >= 0),
    inland_volume_kg numeric CHECK (inland_volume_kg >= 0),
    inland_value_rp numeric CHECK (inland_value_rp >= 0),
    total_volume_kg numeric CHECK (total_volume_kg >= 0),
    total_value_rp numeric CHECK (total_value_rp >= 0),
    source text,
    status text NOT NULL DEFAULT 'unverified'
);

-- Tabel staging: aman untuk impor ulang; data final diperbarui melalui UPSERT.
CREATE TABLE IF NOT EXISTS fisheries_data.stg_region_master
(LIKE fisheries_data.region_master INCLUDING DEFAULTS);
CREATE TABLE IF NOT EXISTS fisheries_data.stg_fisher_population
(LIKE fisheries_data.fisher_population_annual INCLUDING DEFAULTS);
CREATE TABLE IF NOT EXISTS fisheries_data.stg_capture_production_district (
 year smallint, period date, region_code varchar(10), region_name text,
 marine_volume_ton numeric, marine_value_thousand_rp numeric,
 inland_volume_ton numeric, inland_value_thousand_rp numeric, source text, status text
);
CREATE TABLE IF NOT EXISTS fisheries_data.stg_capture_production_province
(LIKE fisheries_data.capture_production_province_annual INCLUDING DEFAULTS);

-- Kosongkan staging sebelum impor terbaru.
TRUNCATE TABLE fisheries_data.stg_region_master,
               fisheries_data.stg_fisher_population,
               fisheries_data.stg_capture_production_district,
               fisheries_data.stg_capture_production_province;

-- Perintah psql \copy membaca file dari filesystem tempat psql berjalan.
-- Jalankan setelah docker cp ke /tmp (lihat README).
\copy fisheries_data.stg_region_master(region_code,region_name,region_type,parent_region_code) FROM '/tmp/region_master.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');
\copy fisheries_data.stg_fisher_population(year,region_code,region_name,fishers_sea_capture_persons,source,status) FROM '/tmp/fisher_jabar_2019_2024.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');
\copy fisheries_data.stg_capture_production_district(year,period,region_code,region_name,marine_volume_ton,marine_value_thousand_rp,inland_volume_ton,inland_value_thousand_rp,source,status) FROM '/tmp/capture_production_2021_district.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');
\copy fisheries_data.stg_capture_production_province(year,region_code,region_name,marine_volume_kg,marine_value_rp,inland_volume_kg,inland_value_rp,total_volume_kg,total_value_rp,source,status) FROM '/tmp/capture_production_province_2021_2024.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

INSERT INTO fisheries_data.region_master(region_code,region_name,region_type,parent_region_code)
SELECT region_code,region_name,region_type,NULLIF(parent_region_code,'') FROM fisheries_data.stg_region_master
ON CONFLICT(region_code) DO UPDATE SET region_name=EXCLUDED.region_name,
 region_type=EXCLUDED.region_type,parent_region_code=EXCLUDED.parent_region_code;

INSERT INTO fisheries_data.fisher_population_annual
SELECT year,region_code,region_name,fishers_sea_capture_persons,source,status
FROM fisheries_data.stg_fisher_population
ON CONFLICT(year,region_code) DO UPDATE SET
 region_name=EXCLUDED.region_name,fishers_sea_capture_persons=EXCLUDED.fishers_sea_capture_persons,
 source=EXCLUDED.source,status=EXCLUDED.status;

INSERT INTO fisheries_data.capture_production_district_annual
SELECT year,region_code,region_name,marine_volume_ton,marine_value_thousand_rp,
 inland_volume_ton,inland_value_thousand_rp,source,status
FROM fisheries_data.stg_capture_production_district
ON CONFLICT(year,region_code) DO UPDATE SET
 region_name=EXCLUDED.region_name,marine_volume_ton=EXCLUDED.marine_volume_ton,
 marine_value_thousand_rp=EXCLUDED.marine_value_thousand_rp,
 inland_volume_ton=EXCLUDED.inland_volume_ton,inland_value_thousand_rp=EXCLUDED.inland_value_thousand_rp,
 source=EXCLUDED.source,status=EXCLUDED.status;

INSERT INTO fisheries_data.capture_production_province_annual
SELECT year,region_code,region_name,marine_volume_kg,marine_value_rp,inland_volume_kg,
 inland_value_rp,total_volume_kg,total_value_rp,source,status
FROM fisheries_data.stg_capture_production_province
ON CONFLICT(year) DO UPDATE SET
 region_code=EXCLUDED.region_code,region_name=EXCLUDED.region_name,
 marine_volume_kg=EXCLUDED.marine_volume_kg,marine_value_rp=EXCLUDED.marine_value_rp,
 inland_volume_kg=EXCLUDED.inland_volume_kg,inland_value_rp=EXCLUDED.inland_value_rp,
 total_volume_kg=EXCLUDED.total_volume_kg,total_value_rp=EXCLUDED.total_value_rp,
 source=EXCLUDED.source,status=EXCLUDED.status;

CREATE OR REPLACE VIEW fisheries_data.v_capture_production_comparison AS
SELECT year, region_code, region_name,
       total_volume_kg/1000.0 AS total_volume_ton,
       total_value_rp,
       total_value_rp/NULLIF(total_volume_kg,0) AS implied_value_rp_per_kg,
       source,status
FROM fisheries_data.capture_production_province_annual;

CREATE OR REPLACE VIEW fisheries_data.v_data_coverage AS
SELECT 'fisher_population'::text AS metric,
       min(year)::int AS first_year,max(year)::int AS last_year,count(*)::int AS rows
FROM fisheries_data.fisher_population_annual
UNION ALL
SELECT 'capture_production_district',min(year)::int,max(year)::int,count(*)::int
FROM fisheries_data.capture_production_district_annual
UNION ALL
SELECT 'capture_production_province',min(year)::int,max(year)::int,count(*)::int
FROM fisheries_data.capture_production_province_annual;

-- Ringkasan validasi setelah impor.
SELECT 'region_master' AS table_name,count(*) AS rows FROM fisheries_data.region_master
UNION ALL SELECT 'fisher_population_annual',count(*) FROM fisheries_data.fisher_population_annual
UNION ALL SELECT 'capture_production_district_annual',count(*) FROM fisheries_data.capture_production_district_annual
UNION ALL SELECT 'capture_production_province_annual',count(*) FROM fisheries_data.capture_production_province_annual;

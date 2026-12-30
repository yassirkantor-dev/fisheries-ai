
BEGIN;

LOCK TABLE
    fisheries_data.fisher_count,
    fisheries_data.fisher_production,
    fisheries_data.indicator_observations
IN SHARE ROW EXCLUSIVE MODE;

-- Validasi referensi dan data staging.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM fisheries_data.data_sources WHERE source_id = 1
    ) OR NOT EXISTS (
        SELECT 1 FROM fisheries_data.data_sources WHERE source_id = 2
    ) THEN
        RAISE EXCEPTION 'Source BPS atau KKP tidak ditemukan.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM fisheries_data.stg_fisher_population s
        LEFT JOIN fisheries_data.dim_periods p
          ON p.year = s.year AND p.period_type = 'YEAR'
        LEFT JOIN fisheries_data.dim_regions r
          ON r.region_code = s.region_code
        WHERE p.period_id IS NULL OR r.region_code IS NULL
    ) THEN
        RAISE EXCEPTION 'Periode atau wilayah nelayan tidak ditemukan.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM fisheries_data.stg_capture_production_province s
        LEFT JOIN fisheries_data.dim_periods p
          ON p.year = s.year AND p.period_type = 'YEAR'
        LEFT JOIN fisheries_data.dim_regions r
          ON r.region_code = s.region_code
        WHERE p.period_id IS NULL OR r.region_code IS NULL
    ) THEN
        RAISE EXCEPTION 'Periode atau wilayah produksi provinsi tidak ditemukan.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM fisheries_data.stg_capture_production_district s
        LEFT JOIN fisheries_data.dim_periods p
          ON p.year = COALESCE(s.year, EXTRACT(YEAR FROM s.period)::smallint)
         AND p.period_type = 'YEAR'
        LEFT JOIN fisheries_data.dim_regions r
          ON r.region_code = s.region_code
        WHERE p.period_id IS NULL OR r.region_code IS NULL
    ) THEN
        RAISE EXCEPTION 'Periode atau wilayah kabupaten/kota tidak ditemukan.';
    END IF;

    IF EXISTS (
        SELECT 1 FROM fisheries_data.stg_fisher_population
        WHERE status IS NULL OR lower(status) <> 'official'
    ) OR EXISTS (
        SELECT 1 FROM fisheries_data.stg_capture_production_province
        WHERE status IS NULL OR lower(status) <> 'official'
    ) OR EXISTS (
        SELECT 1 FROM fisheries_data.stg_capture_production_district
        WHERE status IS NULL OR lower(status) <> 'official'
    ) THEN
        RAISE EXCEPTION 'Status staging bukan official.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM (VALUES
            ('FISHER_COUNT_SEA'),
            ('CAPTURE_PRODUCTION_MARINE'),
            ('CAPTURE_PRODUCTION_INLAND'),
            ('CAPTURE_PRODUCTION_VALUE')
        ) AS required(code)
        LEFT JOIN fisheries_data.indicator_catalog c
          ON c.indicator_code = required.code
        WHERE c.indicator_code IS NULL
    ) THEN
        RAISE EXCEPTION 'Indikator wajib tidak ditemukan.';
    END IF;
END $$;

-- 1. Jumlah nelayan laut.
INSERT INTO fisheries_data.fisher_count (
    region_code, period_id, fisher_category, fisher_total,
    source_id, data_status, source_reference, notes
)
SELECT
    s.region_code,
    p.period_id,
    'SEA_CAPTURE',
    s.fishers_sea_capture_persons,
    2,
    'DATA_PUBLISHED',
    s.source,
    'Jumlah nelayan tangkap laut tahunan dari KKP.'
FROM fisheries_data.stg_fisher_population s
JOIN fisheries_data.dim_periods p
  ON p.year = s.year AND p.period_type = 'YEAR'
WHERE s.fishers_sea_capture_persons IS NOT NULL
  AND NOT EXISTS (
      SELECT 1
      FROM fisheries_data.fisher_count f
      WHERE f.region_code = s.region_code
        AND f.period_id = p.period_id
        AND f.fisher_category = 'SEA_CAPTURE'
  );

-- 2. Produksi laut dan darat.
WITH production_rows AS (
    SELECT
        s.year,
        s.region_code,
        'MARINE'::varchar AS production_type,
        s.marine_volume_kg / 1000.0 AS production_ton,
        CASE WHEN s.year = 2021 THEN 1
             WHEN s.year = 2024 THEN 2 END AS source_id,
        s.source AS source_reference
    FROM fisheries_data.stg_capture_production_province s
    WHERE s.marine_volume_kg IS NOT NULL

    UNION ALL

    SELECT
        s.year,
        s.region_code,
        'INLAND'::varchar,
        s.inland_volume_kg / 1000.0,
        CASE WHEN s.year = 2021 THEN 1
             WHEN s.year = 2024 THEN 2 END,
        s.source
    FROM fisheries_data.stg_capture_production_province s
    WHERE s.inland_volume_kg IS NOT NULL

    UNION ALL

    SELECT
        COALESCE(s.year, EXTRACT(YEAR FROM s.period)::smallint),
        s.region_code,
        'MARINE'::varchar,
        s.marine_volume_ton,
        1,
        s.source
    FROM fisheries_data.stg_capture_production_district s
    WHERE s.marine_volume_ton IS NOT NULL

    UNION ALL

    SELECT
        COALESCE(s.year, EXTRACT(YEAR FROM s.period)::smallint),
        s.region_code,
        'INLAND'::varchar,
        s.inland_volume_ton,
        1,
        s.source
    FROM fisheries_data.stg_capture_production_district s
    WHERE s.inland_volume_ton IS NOT NULL
)
INSERT INTO fisheries_data.fisher_production (
    region_code, period_id, production_type, species_name,
    production_ton, source_id, data_status, source_reference, notes
)
SELECT
    s.region_code,
    p.period_id,
    s.production_type,
    NULL,
    s.production_ton,
    s.source_id,
    'DATA_PUBLISHED',
    s.source_reference,
    'Produksi tangkap tahunan; satuan ton.'
FROM production_rows s
JOIN fisheries_data.dim_periods p
  ON p.year = s.year AND p.period_type = 'YEAR'
WHERE s.production_ton IS NOT NULL
  AND s.source_id IS NOT NULL
  AND NOT EXISTS (
      SELECT 1
      FROM fisheries_data.fisher_production f
      WHERE f.region_code = s.region_code
        AND f.period_id = p.period_id
        AND f.production_type = s.production_type
        AND f.species_name IS NULL
  );

-- 3. Observasi indikator.
WITH observations AS (
    SELECT
        'FISHER_COUNT_SEA'::varchar AS indicator_code,
        s.region_code,
        make_date(s.year::integer, 1, 1) AS period_start,
        s.fishers_sea_capture_persons::numeric AS indicator_value,
        2 AS source_id,
        s.source AS source_reference
    FROM fisheries_data.stg_fisher_population s
    WHERE s.fishers_sea_capture_persons IS NOT NULL

    UNION ALL

    SELECT
        'CAPTURE_PRODUCTION_MARINE',
        s.region_code,
        make_date(s.year::integer, 1, 1),
        s.marine_volume_kg / 1000.0,
        CASE WHEN s.year = 2021 THEN 1 WHEN s.year = 2024 THEN 2 END,
        s.source
    FROM fisheries_data.stg_capture_production_province s
    WHERE s.marine_volume_kg IS NOT NULL

    UNION ALL

    SELECT
        'CAPTURE_PRODUCTION_INLAND',
        s.region_code,
        make_date(s.year::integer, 1, 1),
        s.inland_volume_kg / 1000.0,
        CASE WHEN s.year = 2021 THEN 1 WHEN s.year = 2024 THEN 2 END,
        s.source
    FROM fisheries_data.stg_capture_production_province s
    WHERE s.inland_volume_kg IS NOT NULL

    UNION ALL

    SELECT
        'CAPTURE_PRODUCTION_MARINE',
        s.region_code,
        make_date(COALESCE(s.year, EXTRACT(YEAR FROM s.period)::smallint)::integer, 1, 1),
        s.marine_volume_ton,
        1,
        s.source
    FROM fisheries_data.stg_capture_production_district s
    WHERE s.marine_volume_ton IS NOT NULL

    UNION ALL

    SELECT
        'CAPTURE_PRODUCTION_INLAND',
        s.region_code,
        make_date(COALESCE(s.year, EXTRACT(YEAR FROM s.period)::smallint)::integer, 1, 1),
        s.inland_volume_ton,
        1,
        s.source
    FROM fisheries_data.stg_capture_production_district s
    WHERE s.inland_volume_ton IS NOT NULL

    UNION ALL

    SELECT
        'CAPTURE_PRODUCTION_VALUE',
        s.region_code,
        make_date(s.year::integer, 1, 1),
        s.total_value_rp,
        CASE WHEN s.year = 2021 THEN 1 WHEN s.year = 2024 THEN 2 END,
        s.source
    FROM fisheries_data.stg_capture_production_province s
    WHERE s.total_value_rp IS NOT NULL

    UNION ALL

    SELECT
        'CAPTURE_PRODUCTION_VALUE',
        s.region_code,
        make_date(COALESCE(s.year, EXTRACT(YEAR FROM s.period)::smallint)::integer, 1, 1),
        (COALESCE(s.marine_value_thousand_rp, 0)
         + COALESCE(s.inland_value_thousand_rp, 0)) * 1000,
        1,
        s.source
    FROM fisheries_data.stg_capture_production_district s
    WHERE s.marine_value_thousand_rp IS NOT NULL
       OR s.inland_value_thousand_rp IS NOT NULL
)
INSERT INTO fisheries_data.indicator_observations (
    indicator_code, region_code, period_start, period_end,
    indicator_value, unit, data_status, source_id,
    source_reference, notes
)
SELECT
    o.indicator_code,
    o.region_code,
    o.period_start,
    NULL,
    o.indicator_value,
    c.unit,
    'DATA_PUBLISHED',
    o.source_id,
    o.source_reference,
    'Data tahunan dari staging; satuan mengikuti katalog indikator.'
FROM observations o
JOIN fisheries_data.indicator_catalog c
  ON c.indicator_code = o.indicator_code
WHERE o.indicator_value IS NOT NULL
  AND o.source_id IS NOT NULL
ON CONFLICT DO NOTHING;

COMMIT;

-- 4. Verifikasi jumlah baris.
SELECT 'fisher_count' AS table_name, COUNT(*) AS total_rows
FROM fisheries_data.fisher_count
UNION ALL
SELECT 'fisher_production', COUNT(*)
FROM fisheries_data.fisher_production
UNION ALL
SELECT 'indicator_observations', COUNT(*)
FROM fisheries_data.indicator_observations
UNION ALL
SELECT 'fisher_vessels', COUNT(*)
FROM fisheries_data.fisher_vessels;

-- 5. Rincian indikator.
SELECT
    indicator_code,
    COUNT(*) AS total_observations,
    MIN(period_start) AS first_period,
    MAX(period_start) AS last_period
FROM fisheries_data.indicator_observations
WHERE indicator_code IN (
    'FISHER_COUNT_SEA',
    'CAPTURE_PRODUCTION_MARINE',
    'CAPTURE_PRODUCTION_INLAND',
    'CAPTURE_PRODUCTION_VALUE'
)
GROUP BY indicator_code
ORDER BY indicator_code;

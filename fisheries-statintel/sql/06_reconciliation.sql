-- Rekonsiliasi produksi kabupaten/kota dengan provinsi
WITH district_total AS (
    SELECT
        fp.production_type,
        SUM(fp.production_ton) AS total_ton
    FROM fisheries_data.fisher_production fp
    JOIN fisheries_data.dim_periods p
        ON p.period_id = fp.period_id
    WHERE p.year = 2021
      AND fp.region_code <> '32'
    GROUP BY fp.production_type
),
province_total AS (
    SELECT
        fp.production_type,
        SUM(fp.production_ton) AS total_ton
    FROM fisheries_data.fisher_production fp
    JOIN fisheries_data.dim_periods p
        ON p.period_id = fp.period_id
    WHERE p.year = 2021
      AND fp.region_code = '32'
    GROUP BY fp.production_type
)
SELECT
    d.production_type,
    d.total_ton AS total_kabupaten_kota,
    p.total_ton AS total_provinsi,
    d.total_ton - p.total_ton AS selisih_ton
FROM district_total d
JOIN province_total p USING (production_type)
ORDER BY d.production_type;

-- Rekonsiliasi nilai produksi dengan indikator rupiah
WITH district_value AS (
    SELECT SUM(indicator_value) AS total_rp
    FROM fisheries_data.indicator_observations
    WHERE indicator_code = 'CAPTURE_PRODUCTION_VALUE'
      AND period_start = DATE '2021-01-01'
      AND region_code <> '32'
),
province_value AS (
    SELECT SUM(indicator_value) AS total_rp
    FROM fisheries_data.indicator_observations
    WHERE indicator_code = 'CAPTURE_PRODUCTION_VALUE'
      AND period_start = DATE '2021-01-01'
      AND region_code = '32'
)
SELECT
    d.total_rp AS nilai_kabupaten_kota,
    p.total_rp AS nilai_provinsi,
    d.total_rp - p.total_rp AS selisih_rupiah
FROM district_value d
CROSS JOIN province_value p;
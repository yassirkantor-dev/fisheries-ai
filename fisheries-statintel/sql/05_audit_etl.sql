-- 1. Ringkasan jumlah data per tabel
SELECT 'fisher_count' AS tabel, COUNT(*) AS jumlah
FROM fisheries_data.fisher_count

UNION ALL

SELECT 'fisher_production', COUNT(*)
FROM fisheries_data.fisher_production

UNION ALL

SELECT 'indicator_observations', COUNT(*)
FROM fisheries_data.indicator_observations;

-- 2. Produksi per wilayah dan tahun
SELECT
    r.region_code,
    r.region_name,
    p.year,
    fp.production_type,
    fp.production_ton,
    fp.data_status
FROM fisheries_data.fisher_production fp
JOIN fisheries_data.dim_regions r
    ON r.region_code = fp.region_code
JOIN fisheries_data.dim_periods p
    ON p.period_id = fp.period_id
ORDER BY p.year, r.region_code, fp.production_type;

-- 3. Periksa duplikasi data nelayan
SELECT
    region_code,
    period_id,
    fisher_category,
    COUNT(*) AS jumlah
FROM fisheries_data.fisher_count
GROUP BY region_code, period_id, fisher_category
HAVING COUNT(*) > 1;

-- 4. Periksa duplikasi produksi
SELECT
    region_code,
    period_id,
    production_type,
    COUNT(*) AS jumlah
FROM fisheries_data.fisher_production
GROUP BY region_code, period_id, production_type
HAVING COUNT(*) > 1;

-- 5. Periksa status dan nilai kosong
SELECT
    'fisher_count' AS tabel,
    COUNT(*) FILTER (
        WHERE fisher_total IS NULL
    ) AS nilai_kosong
FROM fisheries_data.fisher_count

UNION ALL

SELECT
    'fisher_production',
    COUNT(*) FILTER (
        WHERE production_ton IS NULL
    )
FROM fisheries_data.fisher_production;
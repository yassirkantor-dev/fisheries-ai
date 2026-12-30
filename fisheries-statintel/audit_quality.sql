
-- ==========================================
-- AI FISHERIES DATABASE QUALITY AUDIT
-- ==========================================

-- AUDIT 1: TOTAL ROWS

SELECT 'fisher_count' AS tabel, COUNT(*) AS total_rows
FROM fisheries_data.fisher_count
UNION ALL
SELECT 'fisher_production', COUNT(*)
FROM fisheries_data.fisher_production
UNION ALL
SELECT 'fisher_vessels', COUNT(*)
FROM fisheries_data.fisher_vessels;


-- AUDIT 2: YEAR COVERAGE

SELECT 'fisher_count' AS tabel,
       MIN(year) AS tahun_awal,
       MAX(year) AS tahun_akhir,
       COUNT(DISTINCT year) AS jumlah_tahun
FROM fisheries_data.fisher_count
UNION ALL
SELECT 'fisher_production',
       MIN(year), MAX(year), COUNT(DISTINCT year)
FROM fisheries_data.fisher_production
UNION ALL
SELECT 'fisher_vessels',
       MIN(year), MAX(year), COUNT(DISTINCT year)
FROM fisheries_data.fisher_vessels;


-- AUDIT 3: NULL YEAR

SELECT 'fisher_count' AS tabel,
       COUNT(*) FILTER (WHERE year IS NULL) AS null_year
FROM fisheries_data.fisher_count
UNION ALL
SELECT 'fisher_production',
       COUNT(*) FILTER (WHERE year IS NULL)
FROM fisheries_data.fisher_production
UNION ALL
SELECT 'fisher_vessels',
       COUNT(*) FILTER (WHERE year IS NULL)
FROM fisheries_data.fisher_vessels;

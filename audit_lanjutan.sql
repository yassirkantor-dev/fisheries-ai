
-- A. Detail sumber data
SELECT *
FROM fisheries_data.data_sources
ORDER BY source_id;

-- B. Struktur seluruh tabel operasional
SELECT
    table_name,
    ordinal_position,
    column_name,
    data_type,
    is_nullable
FROM information_schema.columns
WHERE table_schema = 'fisheries_data'
AND table_name IN (
    'dataset_catalog',
    'data_import_batches',
    'staging_observations',
    'fisher_production',
    'fisher_count',
    'fisher_vessels'
)
ORDER BY table_name, ordinal_position;

-- C. Aturan constraint dan validasi database
SELECT
    tc.table_name,
    tc.constraint_name,
    tc.constraint_type,
    cc.check_clause
FROM information_schema.table_constraints tc
LEFT JOIN information_schema.check_constraints cc
    ON tc.constraint_name = cc.constraint_name
    AND tc.constraint_schema = cc.constraint_schema
WHERE tc.constraint_schema = 'fisheries_data'
ORDER BY tc.table_name, tc.constraint_type;

-- D. Cakupan wilayah berdasarkan provinsi
SELECT
    province_name,
    COUNT(*) AS jumlah_wilayah
FROM fisheries_data.dim_regions
GROUP BY province_name
ORDER BY province_name;

-- E. Periode paling lama dan paling baru
SELECT
    MIN(year) AS tahun_awal,
    MAX(year) AS tahun_akhir,
    COUNT(*) AS jumlah_periode
FROM fisheries_data.dim_periods;

-- F. Dataset yang sudah terdaftar
SELECT *
FROM fisheries_data.dataset_catalog;

-- G. Batch impor
SELECT *
FROM fisheries_data.data_import_batches
ORDER BY batch_id DESC
LIMIT 20;

-- H. Sampel staging
SELECT *
FROM fisheries_data.staging_observations
LIMIT 10;

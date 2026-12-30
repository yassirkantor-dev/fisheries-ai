-- A. Jumlah data aktual
SELECT 'data_sources' AS tabel, COUNT(*) AS jumlah FROM fisheries_data.data_sources
UNION ALL
SELECT 'dim_regions', COUNT(*) FROM fisheries_data.dim_regions
UNION ALL
SELECT 'dim_periods', COUNT(*) FROM fisheries_data.dim_periods
UNION ALL
SELECT 'fisher_price_received', COUNT(*) FROM fisheries_data.fisher_price_received
UNION ALL
SELECT 'fisher_price_weights', COUNT(*) FROM fisheries_data.fisher_price_weights
UNION ALL
SELECT 'fisher_production', COUNT(*) FROM fisheries_data.fisher_production
UNION ALL
SELECT 'fisher_count', COUNT(*) FROM fisheries_data.fisher_count
UNION ALL
SELECT 'fisher_vessels', COUNT(*) FROM fisheries_data.fisher_vessels;

-- B. Struktur kolom tabel harga ikan
SELECT table_name, ordinal_position, column_name, data_type
FROM information_schema.columns
WHERE table_schema = 'fisheries_data'
AND table_name IN ('fisher_price_received', 'fisher_price_weights')
ORDER BY table_name, ordinal_position;

-- C. Data wilayah
SELECT * FROM fisheries_data.dim_regions
ORDER BY region_code;

-- D. Periode terbaru
SELECT * FROM fisheries_data.dim_periods
ORDER BY year DESC, month DESC NULLS LAST
LIMIT 15;

-- E. Sampel harga ikan
SELECT * FROM fisheries_data.fisher_price_received
LIMIT 20;

-- F. Sampel bobot harga
SELECT * FROM fisheries_data.fisher_price_weights
LIMIT 20;

-- G. Relasi foreign key
SELECT
    tc.table_name,
    kcu.column_name,
    ccu.table_name AS referenced_table,
    ccu.column_name AS referenced_column
FROM information_schema.table_constraints tc
JOIN information_schema.key_column_usage kcu
    ON tc.constraint_name = kcu.constraint_name
    AND tc.constraint_schema = kcu.constraint_schema
JOIN information_schema.constraint_column_usage ccu
    ON ccu.constraint_name = tc.constraint_name
    AND ccu.constraint_schema = tc.constraint_schema
WHERE tc.constraint_type = 'FOREIGN KEY'
AND tc.constraint_schema = 'fisheries_data'
ORDER BY tc.table_name;

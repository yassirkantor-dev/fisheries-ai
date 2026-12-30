-- Katalog query SELECT yang diizinkan untuk AI Agent.
-- Parameter contoh: :start_year, :end_year, :region_code

-- Q1. Jumlah nelayan per tahun untuk Provinsi Jawa Barat
SELECT year,fishers_sea_capture_persons,source,status
FROM fisheries_data.v_agent_fisher_population
WHERE region_code='32' AND year BETWEEN :start_year AND :end_year
ORDER BY year;

-- Q2. Produksi tangkap kabupaten/kota pada satu tahun
SELECT year,region_code,region_name,marine_volume_ton,inland_volume_ton,
       total_volume_ton,marine_value_thousand_rp,inland_value_thousand_rp,total_value_rp,source,status
FROM fisheries_data.v_agent_capture_production
WHERE year=:target_year
ORDER BY total_volume_ton DESC NULLS LAST;

-- Q3. Seri produksi agregat provinsi
SELECT year,total_volume_kg/1000.0 AS total_volume_ton,total_value_rp,
       implied_value_rp_per_kg,source,status
FROM fisheries_data.v_agent_province_production
WHERE region_code='32' AND year BETWEEN :start_year AND :end_year
ORDER BY year;

-- Q4. Satu kabupaten/kota lintas tahun
SELECT year,region_code,region_name,marine_volume_ton,inland_volume_ton,
       total_volume_ton,total_value_rp,source,status
FROM fisheries_data.v_agent_capture_production
WHERE region_code=:region_code AND year BETWEEN :start_year AND :end_year
ORDER BY year;

-- Q5. Cakupan data yang sudah masuk
SELECT metric,first_year,last_year,rows
FROM fisheries_data.v_data_coverage
ORDER BY metric;

-- Q6. Perbandingan nilai produksi nominal per kg di tingkat provinsi
SELECT year,total_volume_ton,total_value_rp,implied_value_rp_per_kg,source,status
FROM fisheries_data.v_capture_production_comparison
WHERE year BETWEEN :start_year AND :end_year
ORDER BY year;

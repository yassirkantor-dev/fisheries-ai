
-- ============================================================
-- AI FISHERIES STATINTEL
-- Database indikator dan proyeksi 36 bulan
-- Schema: fisheries_data
-- ============================================================

BEGIN;

-- 1. Katalog seluruh indikator
CREATE TABLE IF NOT EXISTS fisheries_data.indicator_catalog (
    indicator_code VARCHAR(80) PRIMARY KEY,
    indicator_name VARCHAR(200) NOT NULL,
    indicator_group VARCHAR(80) NOT NULL,
    unit VARCHAR(50) NOT NULL,
    data_frequency VARCHAR(20) NOT NULL,
    description TEXT,
    forecast_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CHECK (data_frequency IN (
        'DAILY', 'MONTHLY', 'QUARTERLY', 'ANNUAL'
    ))
);

-- 2. Data aktual dan hasil perhitungan indikator
CREATE TABLE IF NOT EXISTS fisheries_data.indicator_observations (
    observation_id BIGSERIAL PRIMARY KEY,
    indicator_code VARCHAR(80) NOT NULL
        REFERENCES fisheries_data.indicator_catalog(indicator_code),
    region_code VARCHAR(20) NOT NULL
        REFERENCES fisheries_data.dim_regions(region_code),
    period_start DATE NOT NULL,
    period_end DATE,
    indicator_value NUMERIC(24,6),
    unit VARCHAR(50) NOT NULL,
    data_status VARCHAR(30) NOT NULL,
    source_id INTEGER
        REFERENCES fisheries_data.data_sources(source_id),
    source_reference TEXT,
    notes TEXT,
    imported_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CHECK (data_status IN ('DATA_PUBLISHED', 'DATA_DERIVED')),
    CHECK (indicator_value IS NULL OR indicator_value >= 0)
);

CREATE INDEX IF NOT EXISTS idx_indicator_obs_lookup
ON fisheries_data.indicator_observations
(indicator_code, region_code, period_start);

-- 3. Riwayat setiap proses pembuatan proyeksi
CREATE TABLE IF NOT EXISTS fisheries_data.forecast_runs (
    forecast_run_id BIGSERIAL PRIMARY KEY,
    forecast_origin DATE NOT NULL,
    forecast_start DATE NOT NULL,
    forecast_end DATE NOT NULL,
    horizon_months INTEGER NOT NULL DEFAULT 36,
    model_name VARCHAR(100) NOT NULL,
    model_version VARCHAR(50),
    model_method VARCHAR(100),
    training_start DATE,
    training_end DATE,
    run_status VARCHAR(30) NOT NULL DEFAULT 'CREATED',
    assumptions TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CHECK (horizon_months BETWEEN 1 AND 36),
    CHECK (forecast_end >= forecast_start),
    CHECK (run_status IN (
        'CREATED', 'RUNNING', 'COMPLETED',
        'FAILED', 'INSUFFICIENT_HISTORY'
    ))
);

-- 4. Hasil proyeksi setiap indikator dan wilayah
CREATE TABLE IF NOT EXISTS fisheries_data.forecast_observations (
    forecast_id BIGSERIAL PRIMARY KEY,
    forecast_run_id BIGINT NOT NULL
        REFERENCES fisheries_data.forecast_runs(forecast_run_id),
    indicator_code VARCHAR(80) NOT NULL
        REFERENCES fisheries_data.indicator_catalog(indicator_code),
    region_code VARCHAR(20) NOT NULL
        REFERENCES fisheries_data.dim_regions(region_code),
    forecast_period DATE NOT NULL,
    forecast_value NUMERIC(24,6),
    lower_bound NUMERIC(24,6),
    upper_bound NUMERIC(24,6),
    unit VARCHAR(50) NOT NULL,
    scenario VARCHAR(30) NOT NULL DEFAULT 'BASELINE',
    data_status VARCHAR(30) NOT NULL DEFAULT 'DATA_ESTIMATED',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CHECK (data_status = 'DATA_ESTIMATED'),
    CHECK (scenario IN ('BASELINE', 'OPTIMISTIC', 'PESSIMISTIC')),
    CHECK (
        lower_bound IS NULL OR upper_bound IS NULL
        OR lower_bound <= upper_bound
    ),

    UNIQUE (
        forecast_run_id,
        indicator_code,
        region_code,
        forecast_period,
        scenario
    )
);

CREATE INDEX IF NOT EXISTS idx_forecast_lookup
ON fisheries_data.forecast_observations
(indicator_code, region_code, forecast_period);

-- 5. Catatan proses pengambilan data bulanan
CREATE TABLE IF NOT EXISTS fisheries_data.source_refresh_log (
    refresh_id BIGSERIAL PRIMARY KEY,
    source_name VARCHAR(150) NOT NULL,
    source_url TEXT,
    refresh_started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    refresh_finished_at TIMESTAMP,
    data_period_start DATE,
    data_period_end DATE,
    records_found INTEGER DEFAULT 0,
    records_inserted INTEGER DEFAULT 0,
    refresh_status VARCHAR(30) NOT NULL DEFAULT 'STARTED',
    error_message TEXT,

    CHECK (refresh_status IN (
        'STARTED', 'SUCCESS', 'PARTIAL', 'FAILED'
    ))
);

-- 6. Katalog indikator awal
INSERT INTO fisheries_data.indicator_catalog
(indicator_code, indicator_name, indicator_group,
 unit, data_frequency, description)
VALUES
('FISHER_COUNT_SEA', 'Jumlah Nelayan Laut',
 'NELAYAN', 'orang', 'ANNUAL',
 'Jumlah nelayan perikanan tangkap di laut'),

('FISHER_COUNT_INLAND', 'Jumlah Nelayan Perairan Umum',
 'NELAYAN', 'orang', 'ANNUAL',
 'Jumlah nelayan perairan umum'),

('CAPTURE_PRODUCTION_MARINE', 'Produksi Tangkap Laut',
 'PRODUKSI', 'ton', 'ANNUAL',
 'Volume produksi perikanan tangkap laut'),

('CAPTURE_PRODUCTION_INLAND', 'Produksi Tangkap Perairan Darat',
 'PRODUKSI', 'ton', 'ANNUAL',
 'Volume produksi tangkap perairan darat'),

('CAPTURE_PRODUCTION_VALUE', 'Nilai Produksi Perikanan Tangkap',
 'PRODUKSI', 'rupiah', 'ANNUAL',
 'Nilai ekonomi produksi perikanan tangkap'),

('AQUACULTURE_PRODUCTION', 'Produksi Perikanan Budidaya',
 'BUDIDAYA', 'ton', 'ANNUAL',
 'Volume produksi perikanan budidaya'),

('FISH_PRICE_PRODUCER', 'Harga Ikan Produsen',
 'HARGA', 'rupiah_per_kg', 'MONTHLY',
 'Harga ikan di tingkat produsen'),

('FISH_PRICE_CONSUMER', 'Harga Ikan Konsumen',
 'HARGA', 'rupiah_per_kg', 'MONTHLY',
 'Harga ikan di tingkat konsumen'),

('FISH_PRICE_INDEX_RECEIVED', 'Indeks Harga Diterima Nelayan (IT)',
 'KESEJAHTERAAN', 'indeks', 'MONTHLY',
 'Indeks harga yang diterima nelayan'),

('FISH_PRICE_INDEX_PAID', 'Indeks Harga Dibayar Nelayan (IB)',
 'KESEJAHTERAAN', 'indeks', 'MONTHLY',
 'Indeks harga yang dibayar nelayan'),

('NTN', 'Nilai Tukar Nelayan',
 'KESEJAHTERAAN', 'indeks', 'MONTHLY',
 'Nilai tukar nelayan; dihitung dari IT dibagi IB dikali 100'),

('INFLATION', 'Inflasi',
 'EKONOMI', 'persen', 'MONTHLY',
 'Inflasi bulanan atau tahunan sesuai definisi sumber'),

('VESSEL_COUNT', 'Jumlah Kapal Perikanan',
 'ARMADA', 'unit', 'ANNUAL',
 'Jumlah kapal perikanan menurut kategori'),

('FISH_EXPORT_VALUE', 'Nilai Ekspor Perikanan',
 'PERDAGANGAN', 'USD', 'MONTHLY',
 'Nilai ekspor produk perikanan'),

('FISH_IMPORT_VALUE', 'Nilai Impor Perikanan',
 'PERDAGANGAN', 'USD', 'MONTHLY',
 'Nilai impor produk perikanan'),

('FISH_CONSUMPTION', 'Konsumsi Ikan per Kapita',
 'KONSUMSI', 'kg_per_kapita', 'ANNUAL',
 'Konsumsi ikan per kapita per tahun')

ON CONFLICT (indicator_code) DO NOTHING;

COMMIT;

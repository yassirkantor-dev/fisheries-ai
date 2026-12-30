BEGIN;

-- Schema sektoral dan integrasi
CREATE SCHEMA IF NOT EXISTS kapal;
CREATE SCHEMA IF NOT EXISTS nelayan;
CREATE SCHEMA IF NOT EXISTS pelabuhan;
CREATE SCHEMA IF NOT EXISTS regulasi;
CREATE SCHEMA IF NOT EXISTS kaggle_catalog;
CREATE SCHEMA IF NOT EXISTS agent_core;
CREATE SCHEMA IF NOT EXISTS reporting;

-- Registrasi agent
CREATE TABLE IF NOT EXISTS agent_core.agent_registry (
    agent_id BIGSERIAL PRIMARY KEY,
    agent_key VARCHAR(100) UNIQUE NOT NULL,
    agent_name VARCHAR(200) NOT NULL,
    domain VARCHAR(100) NOT NULL,
    description TEXT,
    system_prompt TEXT,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Sesi percakapan
CREATE TABLE IF NOT EXISTS agent_core.conversation_sessions (
    session_id BIGSERIAL PRIMARY KEY,
    user_id VARCHAR(150),
    title TEXT,
    agent_key VARCHAR(100),
    status VARCHAR(30) NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Pesan percakapan
CREATE TABLE IF NOT EXISTS agent_core.conversation_messages (
    message_id BIGSERIAL PRIMARY KEY,
    session_id BIGINT NOT NULL
        REFERENCES agent_core.conversation_sessions(session_id)
        ON DELETE CASCADE,
    role VARCHAR(30) NOT NULL,
    content TEXT NOT NULL,
    model_name VARCHAR(150),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Log eksekusi agent
CREATE TABLE IF NOT EXISTS agent_core.execution_logs (
    execution_id BIGSERIAL PRIMARY KEY,
    agent_key VARCHAR(100),
    operation VARCHAR(150) NOT NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'started',
    input_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    output_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_message TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);

-- Katalog Kaggle
CREATE TABLE IF NOT EXISTS kaggle_catalog.datasets (
    dataset_id BIGSERIAL PRIMARY KEY,
    dataset_slug VARCHAR(300) UNIQUE NOT NULL,
    owner_name VARCHAR(200),
    title TEXT,
    description TEXT,
    license_name VARCHAR(200),
    source_url TEXT,
    version_number VARCHAR(100),
    validation_status VARCHAR(30) NOT NULL DEFAULT 'pending',
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    discovered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Riwayat impor Kaggle
CREATE TABLE IF NOT EXISTS kaggle_catalog.ingestion_runs (
    ingestion_id BIGSERIAL PRIMARY KEY,
    dataset_id BIGINT NOT NULL
        REFERENCES kaggle_catalog.datasets(dataset_id),
    source_version VARCHAR(100),
    checksum_sha256 VARCHAR(64),
    row_count BIGINT,
    status VARCHAR(30) NOT NULL DEFAULT 'pending',
    validation_report JSONB NOT NULL DEFAULT '{}'::jsonb,
    staging_location TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);

-- Master regulasi
CREATE TABLE IF NOT EXISTS regulasi.regulation_master (
    regulation_id BIGSERIAL PRIMARY KEY,
    regulation_number VARCHAR(150),
    regulation_title TEXT NOT NULL,
    issuing_authority VARCHAR(200),
    regulation_year INTEGER,
    regulation_type VARCHAR(100),
    effective_status VARCHAR(50) NOT NULL DEFAULT 'unverified',
    effective_date DATE,
    revoked_date DATE,
    source_url TEXT,
    document_path TEXT,
    verification_notes TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Riwayat laporan
CREATE TABLE IF NOT EXISTS reporting.report_jobs (
    report_id BIGSERIAL PRIMARY KEY,
    report_title TEXT NOT NULL,
    report_type VARCHAR(100) NOT NULL,
    requested_by VARCHAR(150),
    parameters JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(30) NOT NULL DEFAULT 'pending',
    output_path TEXT,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);

-- Indeks pencarian
CREATE INDEX IF NOT EXISTS idx_agent_messages_session
    ON agent_core.conversation_messages(session_id);

CREATE INDEX IF NOT EXISTS idx_agent_logs_started
    ON agent_core.execution_logs(started_at);

CREATE INDEX IF NOT EXISTS idx_kaggle_ingestion_dataset
    ON kaggle_catalog.ingestion_runs(dataset_id);

CREATE INDEX IF NOT EXISTS idx_regulation_year
    ON regulasi.regulation_master(regulation_year);

CREATE INDEX IF NOT EXISTS idx_report_jobs_status
    ON reporting.report_jobs(status);

-- Empat agent awal
INSERT INTO agent_core.agent_registry
    (agent_key, agent_name, domain, description)
VALUES
    ('kapal',
     'AI Agent Kapal dan Alat Penangkap Ikan',
     'Kapal dan API',
     'Analisis kapal, perizinan, alat tangkap, awak kapal dan inspeksi.'),
    ('nelayan',
     'AI Agent Kenelayanan dan Sumberdaya Perikanan',
     'Kenelayanan',
     'Analisis nelayan, KUSUKA, asuransi dan sumber daya perikanan.'),
    ('pelabuhan',
     'AI Agent Pelabuhan Perikanan',
     'Pelabuhan',
     'Analisis pelabuhan, WKOPP, RIPPD, AMDAL dan fasilitas.'),
    ('statistik',
     'AI Agent Statistik dan Pelaporan',
     'Statistik',
     'Analisis statistik, visualisasi dan penyusunan laporan.')
ON CONFLICT (agent_key) DO UPDATE
SET agent_name = EXCLUDED.agent_name,
    domain = EXCLUDED.domain,
    description = EXCLUDED.description,
    updated_at = NOW();

COMMIT;
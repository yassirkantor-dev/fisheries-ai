
# ============================================================
# AI FISHERIES STATINTEL
# PHASE 2 - QUALITATIVE KNOWLEDGE REPOSITORY
# ============================================================

$ProjectPath = "C:\AI-Fisheries\fisheries-statintel"
$MigrationPath = "$ProjectPath\database\migrations\01_qualitative_repository.sql"
$ContainerPath = "/tmp/01_qualitative_repository.sql"

# 1. Membuat direktori migration
New-Item -ItemType Directory -Force -Path "$ProjectPath\database\migrations" | Out-Null

# 2. Membuat SQL migration
$SQL = @'
BEGIN;

-- ==========================================================
-- A. SCHEMA
-- ==========================================================

CREATE SCHEMA IF NOT EXISTS fisheries_knowledge;

-- ==========================================================
-- B. SOURCE REGISTRY / PROVENANCE
-- ==========================================================

CREATE TABLE IF NOT EXISTS fisheries_knowledge.sources (
    source_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_type VARCHAR(30) NOT NULL
        CHECK (source_type IN ('quantitative','qualitative','mixed')),
    institution TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_url TEXT,
    source_identifier TEXT,
    publication_year INTEGER,
    publication_date DATE,
    accessed_at TIMESTAMPTZ,
    retrieved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ==========================================================
-- C. DOCUMENT REGISTRY
-- ==========================================================

CREATE TABLE IF NOT EXISTS fisheries_knowledge.documents (
    document_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.sources(source_id)
        ON DELETE RESTRICT,
    title TEXT NOT NULL,
    document_type TEXT NOT NULL DEFAULT 'other',
    document_number TEXT,
    issuing_body TEXT,
    jurisdiction TEXT,
    issued_date DATE,
    effective_date DATE,
    expiry_date DATE,
    language_code VARCHAR(10) DEFAULT 'id',
    abstract TEXT,
    document_status VARCHAR(30) DEFAULT 'active',
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ==========================================================
-- D. DOCUMENT VERSIONS AND ORIGINAL FILE ARCHIVE
-- ==========================================================

CREATE TABLE IF NOT EXISTS fisheries_knowledge.document_versions (
    version_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.documents(document_id)
        ON DELETE RESTRICT,
    version_number INTEGER NOT NULL DEFAULT 1,
    version_label TEXT,
    file_name TEXT NOT NULL,
    file_extension VARCHAR(20),
    mime_type TEXT,
    storage_uri TEXT NOT NULL,
    sha256 CHAR(64),
    file_size_bytes BIGINT,
    is_current BOOLEAN NOT NULL DEFAULT TRUE,
    captured_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(document_id, version_number),
    CHECK (version_number > 0),
    CHECK (file_size_bytes IS NULL OR file_size_bytes >= 0),
    CHECK (sha256 IS NULL OR sha256 ~ '^[a-fA-F0-9]{64}$')
);

-- ==========================================================
-- E. DOCUMENT EXTRACTION
-- ==========================================================

CREATE TABLE IF NOT EXISTS fisheries_knowledge.document_extractions (
    extraction_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    version_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.document_versions(version_id)
        ON DELETE RESTRICT,
    extractor_name TEXT NOT NULL,
    extractor_version TEXT,
    extraction_status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (extraction_status IN
        ('pending','processing','completed','failed')),
    extracted_text TEXT,
    extracted_at TIMESTAMPTZ,
    error_message TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ==========================================================
-- F. DOCUMENT CHUNKS FOR RAG
-- ==========================================================

CREATE TABLE IF NOT EXISTS fisheries_knowledge.document_chunks (
    chunk_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    extraction_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.document_extractions(extraction_id)
        ON DELETE RESTRICT,
    chunk_index INTEGER NOT NULL,
    page_number INTEGER,
    section_path TEXT,
    section_title TEXT,
    chunk_text TEXT NOT NULL,
    token_count INTEGER,
    content_hash CHAR(64),
    embedding_provider TEXT,
    embedding_model TEXT,
    embedding_external_id TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(extraction_id, chunk_index),
    CHECK (chunk_index >= 0),
    CHECK (page_number IS NULL OR page_number > 0),
    CHECK (token_count IS NULL OR token_count >= 0)
);

-- ==========================================================
-- G. DOCUMENT TOPICS
-- ==========================================================

CREATE TABLE IF NOT EXISTS fisheries_knowledge.document_topics (
    topic_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    topic_name TEXT NOT NULL UNIQUE,
    parent_topic_id BIGINT
        REFERENCES fisheries_knowledge.document_topics(topic_id)
        ON DELETE RESTRICT,
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fisheries_knowledge.document_topic_map (
    document_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.documents(document_id)
        ON DELETE RESTRICT,
    topic_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.document_topics(topic_id)
        ON DELETE RESTRICT,
    relevance_score NUMERIC(6,5),
    assigned_by TEXT DEFAULT 'manual',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY(document_id, topic_id),
    CHECK (relevance_score IS NULL OR
           relevance_score BETWEEN 0 AND 1)
);

-- ==========================================================
-- H. DOCUMENT REFERENCES
-- ==========================================================

CREATE TABLE IF NOT EXISTS fisheries_knowledge.document_references (
    reference_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    from_document_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.documents(document_id)
        ON DELETE RESTRICT,
    to_document_id BIGINT
        REFERENCES fisheries_knowledge.documents(document_id)
        ON DELETE RESTRICT,
    reference_type TEXT NOT NULL DEFAULT 'related',
    citation_text TEXT,
    external_identifier TEXT,
    target_url TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ==========================================================
-- I. DOCUMENT PROCESSING JOBS
-- ==========================================================

CREATE TABLE IF NOT EXISTS fisheries_knowledge.document_processing_jobs (
    job_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    version_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.document_versions(version_id)
        ON DELETE RESTRICT,
    job_type TEXT NOT NULL,
    job_status VARCHAR(20) NOT NULL DEFAULT 'queued'
        CHECK (job_status IN
        ('queued','processing','completed','failed','cancelled')),
    priority INTEGER NOT NULL DEFAULT 5,
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    scheduled_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    error_message TEXT,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (attempts >= 0),
    CHECK (max_attempts > 0)
);

-- ==========================================================
-- J. INDEXES
-- ==========================================================

CREATE INDEX IF NOT EXISTS idx_sources_type
ON fisheries_knowledge.sources(source_type);

CREATE INDEX IF NOT EXISTS idx_sources_institution
ON fisheries_knowledge.sources(institution);

CREATE INDEX IF NOT EXISTS idx_documents_source
ON fisheries_knowledge.documents(source_id);

CREATE INDEX IF NOT EXISTS idx_documents_type
ON fisheries_knowledge.documents(document_type);

CREATE INDEX IF NOT EXISTS idx_documents_issued_date
ON fisheries_knowledge.documents(issued_date);

CREATE INDEX IF NOT EXISTS idx_document_versions_document
ON fisheries_knowledge.document_versions(document_id);

CREATE INDEX IF NOT EXISTS idx_document_extractions_version
ON fisheries_knowledge.document_extractions(version_id);

CREATE INDEX IF NOT EXISTS idx_document_chunks_extraction
ON fisheries_knowledge.document_chunks(extraction_id);

CREATE INDEX IF NOT EXISTS idx_document_chunks_search
ON fisheries_knowledge.document_chunks
USING GIN (to_tsvector('simple', chunk_text));

CREATE INDEX IF NOT EXISTS idx_document_topic_map_topic
ON fisheries_knowledge.document_topic_map(topic_id);

CREATE INDEX IF NOT EXISTS idx_document_references_from
ON fisheries_knowledge.document_references(from_document_id);

CREATE INDEX IF NOT EXISTS idx_document_references_to
ON fisheries_knowledge.document_references(to_document_id);

CREATE INDEX IF NOT EXISTS idx_processing_jobs_queue
ON fisheries_knowledge.document_processing_jobs
(job_status, priority, scheduled_at);

-- ==========================================================
-- K. DOCUMENT CATALOG VIEW
-- ==========================================================

CREATE OR REPLACE VIEW fisheries_knowledge.v_document_catalog AS
SELECT
    d.document_id,
    d.title,
    d.document_type,
    d.document_number,
    d.issuing_body,
    d.jurisdiction,
    d.issued_date,
    d.effective_date,
    d.document_status,
    s.source_id,
    s.source_type,
    s.institution,
    s.source_name,
    s.source_url,
    s.publication_year,
    s.accessed_at,
    COUNT(DISTINCT v.version_id) AS total_versions
FROM fisheries_knowledge.documents d
JOIN fisheries_knowledge.sources s
    ON s.source_id = d.source_id
LEFT JOIN fisheries_knowledge.document_versions v
    ON v.document_id = d.document_id
GROUP BY
    d.document_id,
    s.source_id;

-- ==========================================================
-- L. VERIFICATION
-- ==========================================================

COMMIT;

SELECT
    schemaname,
    tablename
FROM pg_tables
WHERE schemaname = 'fisheries_knowledge'
ORDER BY tablename;

SELECT
    'sources' AS table_name,
    COUNT(*) AS total_records
FROM fisheries_knowledge.sources
UNION ALL
SELECT 'documents', COUNT(*)
FROM fisheries_knowledge.documents
UNION ALL
SELECT 'document_versions', COUNT(*)
FROM fisheries_knowledge.document_versions
UNION ALL
SELECT 'document_extractions', COUNT(*)
FROM fisheries_knowledge.document_extractions
UNION ALL
SELECT 'document_chunks', COUNT(*)
FROM fisheries_knowledge.document_chunks
UNION ALL
SELECT 'document_topics', COUNT(*)
FROM fisheries_knowledge.document_topics
UNION ALL
SELECT 'document_references', COUNT(*)
FROM fisheries_knowledge.document_references
UNION ALL
SELECT 'document_processing_jobs', COUNT(*)
FROM fisheries_knowledge.document_processing_jobs
ORDER BY table_name;
'@

# 3. Menyimpan SQL ke komputer
Set-Content -Path $MigrationPath -Value $SQL -Encoding ASCII

Write-Host "`nSQL migration berhasil dibuat: $MigrationPath" -ForegroundColor Green

# 4. Memastikan container PostgreSQL berjalan
docker ps --filter "name=fisheries-postgres"

# 5. Menyalin file SQL ke container
docker cp "$MigrationPath" "fisheries-postgres:$ContainerPath"

# 6. Menjalankan migration
docker exec fisheries-postgres psql -v ON_ERROR_STOP=1 -U fisheries -d fisheries -f $ContainerPath

# 7. Memeriksa status eksekusi
if ($LASTEXITCODE -eq 0) {
    Write-Host "`nSUCCESS: Qualitative Knowledge Repository berhasil dibuat." -ForegroundColor Green
} else {
    Write-Host "`nERROR: Migration gagal. Periksa pesan PostgreSQL di atas." -ForegroundColor Red
}

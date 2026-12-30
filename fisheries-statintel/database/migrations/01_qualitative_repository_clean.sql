
BEGIN;

-- ============================================================
-- AI FISHERIES STATINTEL
-- PHASE 2: QUALITATIVE KNOWLEDGE REPOSITORY
-- PostgreSQL - Non-destructive migration
-- ============================================================

CREATE SCHEMA IF NOT EXISTS fisheries_knowledge;

-- 1. SOURCE REGISTRY / PROVENANCE
CREATE TABLE IF NOT EXISTS fisheries_knowledge.sources (
    source_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    institution TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_type VARCHAR(30) NOT NULL
        CHECK (source_type IN ('quantitative','qualitative','mixed')),
    source_identifier TEXT,
    source_url TEXT,
    publication_year INTEGER,
    publication_date DATE,
    accessed_at TIMESTAMPTZ,
    retrieved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. DOCUMENT REGISTRY
CREATE TABLE IF NOT EXISTS fisheries_knowledge.documents (
    document_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.sources(source_id) ON DELETE RESTRICT,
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

-- 3. DOCUMENT VERSIONS / ORIGINAL FILE POINTERS
CREATE TABLE IF NOT EXISTS fisheries_knowledge.document_versions (
    version_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.documents(document_id) ON DELETE RESTRICT,
    version_number INTEGER NOT NULL DEFAULT 1 CHECK (version_number > 0),
    version_label TEXT,
    file_name TEXT NOT NULL,
    file_extension VARCHAR(20),
    mime_type TEXT,
    storage_uri TEXT NOT NULL,
    sha256 CHAR(64)
        CHECK (sha256 IS NULL OR sha256 ~ '^[a-fA-F0-9]{64}$'),
    file_size_bytes BIGINT
        CHECK (file_size_bytes IS NULL OR file_size_bytes >= 0),
    is_current BOOLEAN NOT NULL DEFAULT TRUE,
    captured_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(document_id, version_number)
);

-- 4. DOCUMENT TEXT EXTRACTION
CREATE TABLE IF NOT EXISTS fisheries_knowledge.document_extractions (
    extraction_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    version_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.document_versions(version_id) ON DELETE RESTRICT,
    extractor_name TEXT NOT NULL,
    extractor_version TEXT,
    extraction_status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (extraction_status IN ('pending','processing','completed','failed')),
    extracted_text TEXT,
    extracted_at TIMESTAMPTZ,
    error_message TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. DOCUMENT CHUNKS FOR SEARCH / RAG
CREATE TABLE IF NOT EXISTS fisheries_knowledge.document_chunks (
    chunk_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    extraction_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.document_extractions(extraction_id) ON DELETE RESTRICT,
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    page_number INTEGER CHECK (page_number IS NULL OR page_number > 0),
    section_path TEXT,
    section_title TEXT,
    chunk_text TEXT NOT NULL,
    token_count INTEGER CHECK (token_count IS NULL OR token_count >= 0),
    content_hash CHAR(64),
    embedding_provider TEXT,
    embedding_model TEXT,
    embedding_external_id TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(extraction_id, chunk_index)
);

-- 6. DOCUMENT TOPICS
CREATE TABLE IF NOT EXISTS fisheries_knowledge.document_topics (
    topic_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    topic_name TEXT NOT NULL UNIQUE,
    parent_topic_id BIGINT
        REFERENCES fisheries_knowledge.document_topics(topic_id) ON DELETE RESTRICT,
    description TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 7. DOCUMENT-TO-TOPIC MAPPING
CREATE TABLE IF NOT EXISTS fisheries_knowledge.document_topic_map (
    document_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.documents(document_id) ON DELETE RESTRICT,
    topic_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.document_topics(topic_id) ON DELETE RESTRICT,
    relevance_score NUMERIC(6,5)
        CHECK (relevance_score IS NULL OR relevance_score BETWEEN 0 AND 1),
    assigned_by TEXT DEFAULT 'manual',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY(document_id, topic_id)
);

-- 8. DOCUMENT REFERENCES / CITATIONS
CREATE TABLE IF NOT EXISTS fisheries_knowledge.document_references (
    reference_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    from_document_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.documents(document_id) ON DELETE RESTRICT,
    to_document_id BIGINT
        REFERENCES fisheries_knowledge.documents(document_id) ON DELETE RESTRICT,
    reference_type TEXT NOT NULL DEFAULT 'related',
    citation_text TEXT,
    external_identifier TEXT,
    target_url TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 9. DOCUMENT PROCESSING JOB QUEUE
CREATE TABLE IF NOT EXISTS fisheries_knowledge.document_processing_jobs (
    job_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    version_id BIGINT NOT NULL
        REFERENCES fisheries_knowledge.document_versions(version_id) ON DELETE RESTRICT,
    job_type TEXT NOT NULL,
    job_status VARCHAR(20) NOT NULL DEFAULT 'queued'
        CHECK (job_status IN ('queued','processing','completed','failed','cancelled')),
    priority INTEGER NOT NULL DEFAULT 5,
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    max_attempts INTEGER NOT NULL DEFAULT 3 CHECK (max_attempts > 0),
    scheduled_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    error_message TEXT,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================
-- 10. INDEXES
-- ============================================================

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

CREATE INDEX IF NOT EXISTS idx_versions_document
    ON fisheries_knowledge.document_versions(document_id);

CREATE INDEX IF NOT EXISTS idx_extractions_version
    ON fisheries_knowledge.document_extractions(version_id);

CREATE INDEX IF NOT EXISTS idx_chunks_extraction
    ON fisheries_knowledge.document_chunks(extraction_id);

CREATE INDEX IF NOT EXISTS idx_chunks_search
    ON fisheries_knowledge.document_chunks
    USING GIN (to_tsvector('simple', chunk_text));

CREATE INDEX IF NOT EXISTS idx_topic_map_topic
    ON fisheries_knowledge.document_topic_map(topic_id);

CREATE INDEX IF NOT EXISTS idx_references_from
    ON fisheries_knowledge.document_references(from_document_id);

CREATE INDEX IF NOT EXISTS idx_references_to
    ON fisheries_knowledge.document_references(to_document_id);

CREATE INDEX IF NOT EXISTS idx_processing_jobs_queue
    ON fisheries_knowledge.document_processing_jobs
    (job_status, priority, scheduled_at);

-- ============================================================
-- 11. DOCUMENT CATALOG VIEW
-- Create only if it does not already exist.
-- ============================================================

DO $do$
BEGIN
    IF to_regclass('fisheries_knowledge.v_document_catalog') IS NULL THEN
        EXECUTE $view$
            CREATE VIEW fisheries_knowledge.v_document_catalog AS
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
                s.institution,
                s.source_name,
                s.source_type,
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
                s.source_id
        $view$;
    END IF;
END
$do$;

COMMIT;

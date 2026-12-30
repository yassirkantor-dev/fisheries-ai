BEGIN;

CREATE SCHEMA IF NOT EXISTS fisheries_knowledge;
CREATE TABLE IF NOT EXISTS fisheries_knowledge.source_registry (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    base_url TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL,
    region TEXT,
    source_type TEXT,
    api_endpoint TEXT,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    trust_level INTEGER NOT NULL DEFAULT 3 CHECK (trust_level BETWEEN 1 AND 5),
    last_crawled_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fisheries_knowledge.datasets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id UUID REFERENCES fisheries_knowledge.source_registry(id),
    title TEXT NOT NULL,
    indicator TEXT,
    region TEXT,
    district TEXT,
    observation_year INTEGER,
    value NUMERIC,
    unit TEXT,
    dataset_url TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fisheries_knowledge.search_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    query TEXT NOT NULL,
    region TEXT,
    district TEXT,
    category TEXT,
    status TEXT NOT NULL,
    agent_name TEXT NOT NULL,
    request_id TEXT,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fisheries_knowledge.audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_name TEXT NOT NULL,
    action TEXT NOT NULL,
    status TEXT NOT NULL,
    request_id TEXT,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ifrks_datasets_indicator
    ON fisheries_knowledge.datasets(indicator, region, observation_year);
CREATE INDEX IF NOT EXISTS idx_ifrks_search_history_query
    ON fisheries_knowledge.search_history(region, district, category, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_ifrks_audit_logs_request
    ON fisheries_knowledge.audit_logs(request_id, created_at DESC);

INSERT INTO fisheries_knowledge.source_registry
(name, base_url, category, region, source_type, api_endpoint, trust_level)
VALUES
('FAO Fisheries and Aquaculture','https://www.fao.org/fishery/en','international','international','government','https://www.fao.org/fishery/en/statistics',5),
('FAOLEX','https://www.fao.org/faolex','regulation','international','government','https://www.fao.org/faolex',5),
('World Bank Data','https://data.worldbank.org','international','international','government','https://api.worldbank.org/v2',5),
('Sea Around Us','https://www.seaaroundus.org','research','international','research','',4),
('Global Fishing Watch','https://globalfishingwatch.org','research','international','research','',4),
('Kementerian Kelautan dan Perikanan','https://www.kkp.go.id','government','indonesia','government','',5),
('JDIH Kementerian KKP','https://jdih.kkp.go.id','regulation','indonesia','government','',5),
('Badan Pusat Statistik','https://www.bps.go.id','statistics','indonesia','government','',5),
('Satu Data Indonesia','https://data.go.id','statistics','indonesia','government','',5),
('BRIN','https://www.brin.go.id','research','indonesia','research','',5),
('GARUDA','https://garuda.kemdikbud.go.id','journal','indonesia','journal','',4),
('Open Data Jawa Barat','https://opendata.jabarprov.go.id','statistics','jawa_barat','government','',5),
('BPS Jawa Barat','https://jabar.bps.go.id','statistics','jawa_barat','government','',5),
('JDIH Pemerintah Jawa Barat','https://jdih.jabarprov.go.id','regulation','jawa_barat','government','',5),
('Pemerintah Provinsi Jawa Barat','https://jabarprov.go.id','government','jabar','government','',5),
('Crossref','https://api.crossref.org','journal','international','api','https://api.crossref.org',4),
('OpenAlex','https://api.openalex.org','journal','international','api','https://api.openalex.org',4),
('Directory of Open Access Journals','https://doaj.org','journal','international','journal','',4),
('IPB University Journals','https://journal.ipb.ac.id','journal','indonesia','journal','',4),
('SEAFDEC','https://www.seafdec.org','research','southeast_asia','government','',5),
('ASEAN Statistics','https://data.aseanstats.org','statistics','southeast_asia','government','',5),
('Kaggle Public Datasets','https://www.kaggle.com/datasets','dataset','international','api','https://www.kaggle.com/api/v1',3)
ON CONFLICT (base_url) DO UPDATE SET
    name = EXCLUDED.name,
    category = EXCLUDED.category,
    region = EXCLUDED.region,
    source_type = EXCLUDED.source_type,
    api_endpoint = EXCLUDED.api_endpoint,
    trust_level = EXCLUDED.trust_level,
    enabled = TRUE,
    updated_at = NOW();

COMMIT;

CREATE TABLE documents_phase_2 (
    document_id TEXT PRIMARY KEY NOT NULL,
    kb_id TEXT NOT NULL REFERENCES knowledge_bases(kb_id),
    name TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN ('pdf', 'url', 'docx', 'md', 'txt', 'pptx', 'xlsx')),
    canonical_url TEXT,
    active_version_id TEXT REFERENCES document_versions(version_id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO documents_phase_2 SELECT * FROM documents;
DROP TABLE documents;
ALTER TABLE documents_phase_2 RENAME TO documents;

ALTER TABLE document_versions ADD COLUMN source_url TEXT;
ALTER TABLE document_versions ADD COLUMN lang TEXT;
ALTER TABLE index_configs ADD COLUMN sparse_preprocessing TEXT;
ALTER TABLE ingestion_jobs ADD COLUMN operation TEXT NOT NULL DEFAULT 'ingest';
ALTER TABLE ingestion_jobs ADD COLUMN request_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE ingestion_jobs ADD COLUMN result_json TEXT;
CREATE INDEX IF NOT EXISTS documents_kb_url ON documents(kb_id, canonical_url);
CREATE INDEX IF NOT EXISTS ingestion_jobs_state ON ingestion_jobs(state, created_at);

CREATE UNIQUE INDEX documents_title ON documents(kb_id, name);

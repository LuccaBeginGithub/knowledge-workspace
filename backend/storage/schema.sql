BEGIN;

CREATE TABLE IF NOT EXISTS knowledge_bases (
    kb_id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    description TEXT,
    active_index_config_id TEXT REFERENCES index_configs(index_config_id),
    config TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY NOT NULL,
    kb_id TEXT NOT NULL REFERENCES knowledge_bases(kb_id),
    name TEXT NOT NULL,
    aliases TEXT NOT NULL DEFAULT '[]',
    parent_product_id TEXT REFERENCES products(product_id)
);

CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY NOT NULL,
    kb_id TEXT NOT NULL REFERENCES knowledge_bases(kb_id),
    name TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN ('pdf', 'url', 'docx', 'md')),
    canonical_url TEXT,
    active_version_id TEXT REFERENCES document_versions(version_id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS document_versions (
    version_id TEXT PRIMARY KEY NOT NULL,
    document_id TEXT NOT NULL REFERENCES documents(document_id),
    version TEXT NOT NULL,
    filename TEXT,
    raw_hash TEXT,
    original_path TEXT,
    markdown_path TEXT,
    title TEXT,
    product_metadata_source TEXT,
    status TEXT NOT NULL CHECK (status IN ('processing', 'ready', 'failed', 'archived')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (document_id, version)
);

CREATE INDEX IF NOT EXISTS document_versions_raw_hash ON document_versions(raw_hash);

CREATE TABLE IF NOT EXISTS document_products (
    version_id TEXT NOT NULL REFERENCES document_versions(version_id),
    product_id TEXT NOT NULL REFERENCES products(product_id),
    PRIMARY KEY (version_id, product_id)
);

CREATE TABLE IF NOT EXISTS index_configs (
    index_config_id TEXT PRIMARY KEY NOT NULL,
    kb_id TEXT NOT NULL REFERENCES knowledge_bases(kb_id),
    collection_name TEXT NOT NULL UNIQUE,
    chunk_size INTEGER NOT NULL,
    chunk_overlap INTEGER NOT NULL,
    chunking_strategy TEXT NOT NULL,
    embedding_model TEXT NOT NULL,
    embedding_revision TEXT,
    sparse_model TEXT,
    document_version_ids TEXT NOT NULL DEFAULT '[]',
    purpose TEXT NOT NULL CHECK (purpose IN ('production', 'experiment')),
    status TEXT NOT NULL CHECK (status IN ('building', 'ready', 'failed')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS index_versions (
    index_config_id TEXT NOT NULL REFERENCES index_configs(index_config_id),
    version_id TEXT NOT NULL REFERENCES document_versions(version_id),
    status TEXT NOT NULL,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (index_config_id, version_id)
);

CREATE TABLE IF NOT EXISTS ingestion_jobs (
    job_id TEXT PRIMARY KEY NOT NULL,
    kb_id TEXT NOT NULL REFERENCES knowledge_bases(kb_id),
    document_id TEXT REFERENCES documents(document_id),
    version_id TEXT REFERENCES document_versions(version_id),
    state TEXT NOT NULL,
    progress INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS conversations (
    conversation_id TEXT PRIMARY KEY NOT NULL,
    kb_id TEXT NOT NULL REFERENCES knowledge_bases(kb_id),
    thread_id TEXT NOT NULL UNIQUE,
    title TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS messages (
    message_id TEXT PRIMARY KEY NOT NULL,
    conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id),
    role TEXT NOT NULL,
    content TEXT,
    tool_calls TEXT,
    citations TEXT,
    model_requested TEXT,
    model_returned TEXT,
    latency_ms INTEGER,
    token_usage TEXT,
    error TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS experiment_runs (
    run_id TEXT PRIMARY KEY NOT NULL,
    kb_id TEXT NOT NULL REFERENCES knowledge_bases(kb_id),
    query TEXT NOT NULL,
    index_config_id TEXT NOT NULL REFERENCES index_configs(index_config_id),
    mode TEXT NOT NULL,
    parameters TEXT,
    results TEXT,
    answer TEXT,
    tool_calls TEXT,
    citations TEXT,
    latency REAL,
    token_usage TEXT,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO knowledge_bases (kb_id, name) VALUES ('default', 'Default')
ON CONFLICT (kb_id) DO NOTHING;

COMMIT;

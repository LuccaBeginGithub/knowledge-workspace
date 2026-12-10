ALTER TABLE index_configs ADD COLUMN deleted_at TEXT;
ALTER TABLE index_configs ADD COLUMN status_reason TEXT;

CREATE TABLE experiment_runs_phase_5 (
    run_id TEXT PRIMARY KEY NOT NULL,
    kb_id TEXT NOT NULL REFERENCES knowledge_bases(kb_id),
    query TEXT NOT NULL,
    index_config_id TEXT REFERENCES index_configs(index_config_id),
    mode TEXT NOT NULL,
    parameters TEXT,
    results TEXT,
    answer TEXT,
    tool_calls TEXT,
    citations TEXT,
    latency REAL,
    token_usage TEXT,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    comparison_id TEXT NOT NULL,
    document_version_ids TEXT NOT NULL DEFAULT '[]',
    retrieval_latency_ms REAL,
    context_tokens INTEGER,
    error TEXT
);

INSERT INTO experiment_runs_phase_5 (
    run_id,kb_id,query,index_config_id,mode,parameters,results,answer,tool_calls,citations,
    latency,token_usage,notes,created_at,comparison_id
) SELECT run_id,kb_id,query,index_config_id,mode,parameters,results,answer,tool_calls,citations,
         latency,token_usage,notes,created_at,run_id
  FROM experiment_runs;
DROP TABLE experiment_runs;
ALTER TABLE experiment_runs_phase_5 RENAME TO experiment_runs;
CREATE INDEX experiment_runs_comparison ON experiment_runs(kb_id,comparison_id);

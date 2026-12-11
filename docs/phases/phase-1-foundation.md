# Phase 1: Application foundation

**Goal:** a running skeleton. Three-pane page, CopilotKit connected to a `FunctionAgent` with one placeholder tool, the SQLite schema, and configuration.

Use the Phase 0 results in `docs/STATUS.md` for integration choices and pins.

## Repo layout

```
backend/  main.py config.py api/ ingestion/ retrieval/ agent/ storage/ experiments/
frontend/ app/{workspace,retrieval-lab,settings} components/ lib/
data/     original/ parsed/ app.db          (git-ignored)
tests/ tests/fixtures/ config.yaml docker-compose.yaml pyproject.toml .env.example
```

Create the folders now. Fill only what this phase needs. Do not add modules outside this layout without recording why in STATUS.md.

## Requirements

1. **Environment.** Lockfiles, `.python-version`, `.env.example` with blank secrets, `docker-compose.yaml` with Qdrant only (pinned image, loopback port 6333, named volume). `.env` and `data/` are git-ignored. Set up a pre-commit hook that runs the unittest suite (and the frontend lint once it exists).
2. **Configuration.** `backend/config.py` is the only reader of `.env` and `config.yaml`. A missing chat key disables generation only; everything else starts. `.env` keys: `OPENROUTER_API_KEY`, `MODEL_NAME`, `QDRANT_URL`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`. Create `config.yaml` with these sections and values; later phases use them:

```yaml
application: {name: knowledge-workspace, mode: single_user}
parsing: {pdf_reader: docling, output_format: markdown, do_ocr: true, ocr_languages: [zh, en],
  table_structure: true, table_mode: accurate, preserve_headings: true, preserve_page_numbers: true,
  browser_fallback: true, max_file_size_mb: 50, url_timeout_seconds: 30, max_redirects: 5, crawl_subpages: false}
ingestion: {hash_algorithm: sha256, duplicate_policy: skip, version_policy: explicit,
  keep_previous_versions: true, workers: 1, retry_count: 2}
chunking: {strategy: markdown_then_sentence, chunk_size: 256, chunk_overlap: 0}
embedding: {model: Qwen/Qwen3-Embedding-0.6B, dimensions: 1024, batch_size: 16, normalize: true}
qdrant: {dense_distance: cosine, sparse_model: Qdrant/bm25, enable_hybrid: true}
retrieval: {default_mode: hybrid, default_top_k: 5, max_top_k: 30, dense_candidate_k: 10, sparse_candidate_k: 10,
  fusion_mode: rrf, reranking: false, auto_expansion: false}
context_expansion: {default_num_nodes: 1, max_num_nodes: 5}
document_read: {max_chars_per_call: 12000}
agent: {temperature: 0.1, max_tool_calls: 10, max_run_seconds: 120, evidence_token_budget: 16000}
observability: {langfuse_enabled: true}
```

3. **SQLite schema.** Create all tables below with SQLAlchemy models or plain SQL, plus a startup step that creates one default knowledge base.

| Table | Key fields |
| --- | --- |
| `knowledge_bases` | `kb_id`, `name`, `description`, `active_index_config_id`, `config`, `created_at` |
| `products` | `product_id`, `kb_id`, `name`, `aliases`, `parent_product_id` |
| `documents` | `document_id`, `kb_id`, `name`, `source_type` (pdf/url/docx/md), `canonical_url`, `active_version_id`, `created_at` |
| `document_versions` | `version_id`, `document_id`, `version` (v1, v2), `filename`, `raw_hash`, `original_path`, `markdown_path`, `title`, `product_metadata_source`, `status` (processing/ready/failed/archived), `created_at`; index on `raw_hash` |
| `document_products` | `version_id`, `product_id` |
| `index_configs` | `index_config_id`, `kb_id`, `collection_name`, `chunk_size`, `chunk_overlap`, `chunking_strategy`, `embedding_model`, `embedding_revision`, `sparse_model`, `document_version_ids`, `purpose` (production/experiment), `status` (building/ready/failed), `created_at` |
| `index_versions` | `index_config_id`, `version_id`, `status`, `chunk_count` |
| `ingestion_jobs` | `job_id`, `kb_id`, `document_id`, `version_id`, `state`, `progress`, `error`, `attempts`, `created_at`, `updated_at` |
| `conversations` | `conversation_id`, `kb_id`, `thread_id`, `title`, `created_at` |
| `messages` | `message_id`, `conversation_id`, `role`, `content`, `tool_calls`, `citations`, `model_requested`, `model_returned`, `latency_ms`, `token_usage`, `error`, `created_at` |
| `experiment_runs` | `run_id`, `kb_id`, `query`, `index_config_id`, `mode`, `parameters`, `results`, `answer`, `tool_calls`, `citations`, `latency`, `token_usage`, `notes`, `created_at` |

A document version number (v1, v2) is the user's file version. It is never the same thing as a DJI firmware version such as V13.01.00.10.

4. **Health.** `GET /health` reports SQLite, Qdrant, and whether chat settings are present (presence only, never the key).
5. **Frontend.** Next.js, TypeScript, Tailwind, shadcn/ui. Workspace page with Sources, Viewer and Copilot areas (CopilotKit). Stub routes for `retrieval-lab` and `settings`.
6. **Agent endpoint.** `POST /agent/run` runs a LlamaIndex `FunctionAgent` through OpenRouter (`temperature` 0.1) with one placeholder tool. Text and tool events stream to the Copilot UI through AG-UI. A 429, timeout or empty answer shows a safe error with status and request ID, and never an auth header or raw provider body.
7. **Langfuse** is optional. With blank keys the app runs and logs a notice.

## Not in this phase

Ingestion, real agent tools, Qdrant collections, document viewers, Retrieval Lab.

## The plan must prove

- Locked install and the unittest suite exit zero.
- `docker compose up -d qdrant` works and Qdrant readiness returns 200.
- `/health` shows all three checks, and with chat settings blank it still returns 200.
- The frontend builds. In the browser (Playwright MCP), the Copilot streams a reply and a placeholder tool call.
- A mocked 429 gives a clean error event. A test confirms no key appears in logs.
- All tables exist. Creating and reading a KB, product and document works.
- The pre-commit hook runs and exits zero.

## Stop and ask if

The CopilotKit and AG-UI path from Phase 0 does not work with the chosen LlamaIndex version.

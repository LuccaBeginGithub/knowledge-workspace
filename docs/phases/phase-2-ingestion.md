# Phase 2: Continuous ingestion

**Goal:** upload a file or add a URL and get the original, parsed Markdown, chunks and a searchable index, with dedup and explicit versions.

Use the Phase 0 results in `docs/STATUS.md` (reader choice, Qdrant sparse result, relationship check) and the schema and `config.yaml` already in the code.

## Storage rules

- Four stores only: SQLite, original files, parsed Markdown, Qdrant.
- Originals: `data/original/<document_id>/<version>.<ext>` (HTML snapshots for URLs).
- Markdown: `data/parsed/<document_id>/<version>.md`. This is the only parsed copy.
- Do not create docstore.json, index_store.json, a separate BM25 store, parsed JSON, a section table or a document-items table.
- Qdrant holds chunk text, metadata, relationships, dense and sparse vectors.

## Requirements

### 1. Triggers and dedup

Triggers (manual only): Add New Document, Upload New Version, Reindex, Retry Ingestion. No refresh URL, no scheduled sync.

Dedup uses two checks, both scoped to `kb_id`: source identity (filename, normalized URL, document ID) and raw SHA256 of the original file. SHA256 is computed only for the new upload. Rules:

| Case | Action |
| --- | --- |
| Same name, same hash | Skip |
| Different name, same hash | Warn duplicate, default skip |
| Same name, different hash | Prompt: possibly a new version |
| Name looks like v2 of an existing v1 | Prompt to link to the existing document |
| Same normalized URL submitted again | Warn the source exists |
| New version of an existing document | Ingest after the user confirms |
| Chunk size or embedding change | Reindex, not a duplicate |

Raw hash cannot detect similar but binary-different files. That limit is accepted. Implement as plain SQLite queries with tests for every row.

### 2. Versions

- Versions are chosen by the user, never by the agent. One logical `document_id` has many `version_id` rows (v1, v2, v3).
- Default retrieval uses the active version. History is used only when asked.
- Safe switch: build the new version completely (original, Markdown, Qdrant points), validate (chunk count, document and version IDs, relationships), then set `active_version_id` and archive the old version. On any failure, the old version stays active and queryable.
- New versions never overwrite old point IDs. Node IDs are unique across versions and across collections.

### 3. Job states

Pending, Fetching, Deduplicating, Parsing, Extracting Metadata, Chunking, Embedding, Indexing, Validating, Ready. Terminal states: Failed (with a readable reason) and Skipped (duplicate). State is stored in `ingestion_jobs`. One worker, retry count 2, separate from the upload request. Endpoints: `GET /jobs/:id`, `POST /jobs/:id/retry`.

### 4. URL fetching

- Allow only http and https. Explicit User-Agent. At most 5 redirects, 30 s timeout, 50 MB limit.
- Resolve DNS and reject private, loopback, link-local and cloud metadata addresses, on every hop including redirects.
- Record the final URL and the observed language.
- A challenge page, an empty shell or zero extracted content fails the document with a reason. No silent fallback to another URL.
- A PDF URL is downloaded and then parsed as a PDF.

### 5. Parsing

- PDF, DOCX, PPTX and XLSX go through the Docling reader. Web pages go through the web reader chosen in Phase 0. TXT and Markdown go through the file reader. MVP covers PDF, DOCX, URL and Markdown.
- Output is one Markdown file with YAML front matter (`document_id`, `version_id`, `version`, `title`), H1 to H6 headings, Markdown tables, lists, image references and page markers `<!-- page: N -->`. Do not write dynamic state into front matter.
- Map the `parsing` options in `config.yaml` to what the chosen reader supports. Record any option that cannot be mapped.
- Save the original first, then the Markdown. Keep the Docling document only in memory.

### 6. Product metadata

- The Product Registry is edited by the user (`GET/POST /products`, `PATCH /products/:id` with name, aliases, parent). No LLM creates products.
- `extract_product_metadata(kb_id, filename, source_url, markdown, user_product_ids)` returns `{product_ids, source, matched_alias, requires_confirmation}`. Priority: user selection, URL path, filename, Markdown H1, otherwise empty or ask.
- Longer aliases win (Matrice 4T before Matrice 4). If URL, filename and title disagree, set `requires_confirmation`. Several products per document are allowed. Never classify from incidental mentions in the body. No LLM.
- Product IDs are stored per version in `document_products`.

### 7. Chunking

- Strategy `markdown_then_sentence`: `MarkdownNodeParser` first, then `SentenceSplitter` on long nodes. Size and overlap come from the index config (default 256 and 0; experiments use 128, 256, 512, 1024 and 0, 32, 64). Count tokens with the Qwen3 tokenizer.
- After both stages, set `chunk_index`, `previous_node_id` and `next_node_id` in final document order. Links connect only nodes of the same document, version and index config. First and last nodes may have null neighbours. If LlamaIndex relationships do not meet this, recompute them in code.
- Test the native parsers on tables first. If a table header is separated from its values, or a problem from its workaround, add table-aware splitting: short table kept whole, long table split by complete rows with the header repeated, oversize single row split with its label kept.

### 8. Embedding

- `Qwen/Qwen3-Embedding-0.6B` through `HuggingFaceEmbedding`, 1024 dims, normalized, batch 16, device MPS or CPU. Store model and revision in `index_configs`.
- Embed with context: document title, heading path, product name, and real technical version text from the document. Do not embed UUIDs, hashes, paths, neighbour IDs or timestamps. No LLM summaries.
- Sparse encoding is Qdrant BM25 using the result of Phase 0. If Chinese, model numbers or firmware strings did not match in Phase 0, use the alternative the owner chose. Do not add a separate BM25 store.

### 9. Qdrant

- One collection per index config. The production collection is `dji_production`. Dense 1024 cosine HNSW plus a sparse vector on the same point.
- Payload indexes on `document_id`, `version_id`, `product_ids`, and an integer index on `chunk_index`. Text is stored. Reuse LlamaIndex's node serialization and do not store duplicate full text.
- Payload fields: `kb_id`, `document_id`, `version_id`, `version`, `filename`, `source_url`, `title`, `product_ids`, `heading_path`, `page_start`, `page_end`, `chunk_index`, `previous_node_id`, `next_node_id`, `start_offset`, `end_offset`, `index_config_id`, `lang`. Store page and offset only when known reliably, otherwise null. Do not invent them.
- Track per-version completion in `index_versions`.

### 10. Delete and read endpoints

- Delete removes the SQLite rows, original, Markdown and Qdrant points, and records any partial failure so it can be retried. Deleting a version used by an experiment index needs a warning (experiments come in a later phase, so for now only record the check point).
- Endpoints: `POST /documents/upload`, `POST /documents/url`, `POST /documents/:id/versions`, `GET /documents`, `GET /documents/:id/original`, `GET /documents/:id/parsed`, `GET /documents/:id/chunks`, `GET /documents/:id/versions`, `DELETE /documents/:id`.

## Not in this phase

Agent tools, outline and section reading, search endpoints, workspace UI beyond what is needed to test, Retrieval Lab, experiment collections.

## The plan must prove

- Unit tests pass for dedup (every row), SSRF (private, loopback, link-local, metadata addresses, also via redirect), product extraction, chunk relationships, version switch and delete.
- Fixture PDF: the job reaches Ready, original and Markdown exist on disk, the SQLite chunk count equals the Qdrant point count for that version, and every chunk has `document_id`, `version_id` and `heading_path`.
- An identical re-upload is Skipped with no new points. A changed file with the same name reports a possible new version, and after confirmation v2 is active and v1 archived.
- A forced failure while indexing v3 leaves v2 active and queryable.
- A bad URL, a challenge page and a private address each end Failed with a readable reason.
- After restarting Qdrant and the backend, a direct Qdrant keyword query for a known fact still returns the right chunk.
- STATUS records counts, model cache size and the index config ID.

## Stop and ask if

Chinese keyword matching failed in Phase 0 and no sparse approach was chosen. Table handling splits headers from values and the table-aware splitter needs a design decision.

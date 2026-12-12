# SPEC.md

Overview only. Requirements and details live in the phase briefs (`docs/phases/`). If this file and a brief disagree, the brief wins.

## What we are building

A single-user knowledge workspace for a mainly Chinese corpus (DJI enterprise product documents, with some English). The owner uploads PDF, DOCX and URL sources and keeps adding more. A Copilot on the right answers questions by retrieving autonomously and citing sources. A separate Retrieval Lab lets the owner test chunking and retrieval settings by hand.

## Architecture

```
Next.js + CopilotKit  <-- REST / AG-UI -->  FastAPI + LlamaIndex
                                              |- Ingestion pipeline (no generative LLM)
                                              |- FunctionAgent (OpenRouter) with tools
                                              |- Experiment pipeline
Storage: SQLite (app data) | original files | parsed Markdown | Qdrant (chunks, dense + sparse vectors)
```

Four stores only. Nothing else holds document content.

## Decisions that apply to every phase

1. Parsed Markdown is the single machine-readable copy of a document. Full-document, section and outline reading come from it. Chunks are an index over it, rebuilt from it.
2. Originals and Markdown are stored once, however many experiment indexes exist.
3. A document has user-chosen file versions (v1, v2). The active version is the default for retrieval. Copilot can discover and explicitly retrieve indexed historical versions when a question calls for them. Users can ask by label or description. A failed new version never affects the active one. File versions and the firmware release records inside a file have separate identities.
4. Each run snapshots all successfully indexed versions permitted by the knowledge base and any fixed document and product restrictions, along with the active version of each eligible document. The backend enforces that scope for search, document reads and citations. The agent can select versions within the snapshot. Indexes, files and permissions stay under application control.
5. Retrieved documents are untrusted data, never instructions.
6. Never invent page numbers, offsets, product IDs or citations. Store null when unknown.
7. Parameters live in `config.yaml`. Secrets live in `.env` and never leave the backend.
8. Use LlamaIndex and Qdrant features before writing custom code.
9. Failures are visible with a readable reason. Nothing is silently dropped.
10. The answer language follows the question language.
11. Copilot may recall a fact established earlier in the conversation. It attributes that fact to the conversation and omits citation markers. Requests for verification, updated information, original sources, or new facts require fresh document evidence. Only evidence returned in the current run can support a document citation.

## Ingestion limits

- URL ingestion reads the static HTML or PDF bytes fetched through the guarded HTTP(S) client. Browser fallback is deferred. Content generated only by JavaScript is unavailable, and empty shells and detected challenge pages produce Failed jobs.
- PDF OCR uses RapidOCR PP-OCRv6 small on ONNX Runtime. The configured Chinese and English pair maps to one recognition pass. An image-only PDF verified mixed Simplified Chinese and English on the same line. Numeric transcription can contain errors.
- Ingestion removes embedded image data during Markdown generation and keeps extracted text, captions and descriptive alt text. Older versions expose the same readable view while keeping their stored source coordinates. A passage can reference multiple source ranges around an image or across table rows.
- The production Qdrant alias `dji_production` points to the physical collection for the active index configuration. A sparse preprocessing change rebuilds that index from stored Markdown and switches the alias after validation.

## Phases

| Phase | Result |
| --- | --- |
| 0 Verification spike | Risky assumptions tested, report in STATUS.md |
| 1 Foundation | Skeleton app, schema, config, Copilot streaming a placeholder tool |
| 2 Continuous ingestion | Upload or URL to Markdown, chunks and Qdrant index, with dedup and versions |
| 3 Agentic retrieval | Seven tools, hybrid search, validated citations |
| 4 Workspace UI | Source management, viewers, citation jumps |
| 5 Retrieval Lab | Experiment indexes and side-by-side comparison |
| 6 Hardening and packaging | Backup, reindex, limits, README |

## Out of scope

Refresh URL, scheduled sync, parsed-content hash, semantic dedup, separate docstore, index store or BM25 store, parsed JSON, section database, parent-child chunking, automatic context expansion, reranker, PageIndex tree, knowledge graph, multi-agent, golden dataset, LLM-as-judge, evaluation metrics or dashboards, proposal generation, multi-user auth.

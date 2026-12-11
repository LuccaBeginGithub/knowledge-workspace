# Phase 5: Retrieval Lab

**Goal:** manual experiments across chunking and retrieval settings without touching production. There is no golden dataset, so there is no automatic scoring: the owner compares results by eye.

Use the backend and UI from Phases 1 to 4 (chunking, indexing, retrieval functions, agent) and the results in `docs/STATUS.md`. Reuse them. Do not copy their logic.

## Principles

- The Copilot never uses experiment collections. The Lab is a separate page.
- Original files and parsed Markdown are stored once. An experiment re-chunks and re-embeds existing Markdown; it never reparses originals.
- Each experiment index has its own Qdrant collection in the same Qdrant instance, named from its settings (for example `dji_exp_t512_o0`). Deleting an experiment collection never deletes documents or touches production.
- An experiment freezes its set of document versions in `index_configs.document_version_ids`, so later ingestion does not change its scope.

## Which settings need a new index

| Setting | New collection needed |
| --- | --- |
| Chunk size, overlap, chunking strategy, embedding model | Yes |
| BM25 / sparse encoder | Yes (sparse part) |
| Top-K, search mode, score threshold, product filter, agent LLM, retrieval prompt | No |

## Requirements

1. **Chunking Preview** (`POST /chunking/preview`). Choose document scope, strategy (sentence or markdown_then_sentence), chunk size (128, 256, 512, 1024) and overlap (0, 32, 64). Show the resulting chunks, token length distribution, metadata, and whether any table was split from its header. No embedding.
2. **Index Builder** (`POST /indexes/build`). Build an experiment collection from existing Markdown for a chosen version set and chunking and embedding settings. Run as a background job with progress. Verify point count equals the preview's chunk count.
3. **Index management.** `GET /indexes` lists production and experiment indexes with their settings and status. `DELETE /indexes/:id` deletes an experiment index only. `POST /indexes/:id/activate` promotes an index to production after validation and confirmation.
4. **Search Test** (`POST /retrieval/test`). On a chosen collection: query, mode, top-k, filters, optional score threshold. Show rank, score, passage, metadata, search latency and context tokens.
5. **Comparison** (`POST /experiments/run`). Run one query across selected collections or settings in one of four modes:
   - Retrieval Only: search only, no generative LLM.
   - Direct LLM: no knowledge base, answer directly.
   - Fixed RAG: retrieve with the user's fixed parameters, then generate.
   - Agentic RAG: the `FunctionAgent` on the chosen experiment collection. Mode and top-k may be changed by the agent, so record the parameters it actually used.
6. **Experiment records** in `experiment_runs`: query, index config, document versions, search parameters, retrieved chunks, scores, generated answer, tool calls, citations, retrieval and total latency, input and output tokens, and the owner's free-text notes. `GET /experiments` and `GET /experiments/:id` return history and detail.
7. **UI.** Lab page with tabs Chunking Preview, Index Builder, Search Test, Comparison, and a side-by-side view of two or three configurations for one query. Show Retrieved Chunks, Search Latency and Context Tokens per configuration.
8. **Observability.** One Langfuse trace per run when configured.

## Not in this phase

Automatic evaluation, golden datasets, LLM-as-judge, evaluation dashboards, reranking experiments.

## The plan must prove

- Unit tests pass for experiment isolation, frozen version sets, delete safety (production unchanged), and node ID uniqueness across collections.
- Build `dji_exp_t512_o0` and `dji_exp_t128_o32` next to production. Point counts match each preview.
- Same query, three configurations, Retrieval Only: side-by-side ranks, scores and latencies in the browser.
- Fixed RAG and Agentic RAG on the same query show answers, citations, tool calls and token usage.
- Deleting an experiment collection leaves production search results unchanged.
- Ingesting a new document after an experiment starts does not change that experiment's document scope.

## Stop and ask if

Experiment node IDs collide with production IDs, or the Qdrant adapter cannot create a second collection with the same sparse setup.

# Phase 0 verification plan

The deliverable is a ten-item verification report in `docs/STATUS.md` and a completed Resolved column in `TECH_STACK.md`. Run commands from the project root. Keep executable probes and their manifests under `spikes/`. All boxes below describe work to do during implementation.

## Inputs and constraints

- The workspace contains planning documents only. There is no earlier implementation to reconcile. `SPEC.md` has no separate VERIFY list, so the ten items in the Phase 0 brief define coverage.
- The owner supplied the [Matrice 4 Series specs](https://enterprise.dji.com/cn/matrice-4-series/specs), [Dock 2 specs](https://enterprise.dji.com/cn/dock-2/specs), and [Matrice 4 Series Known Issues PDF](https://dl.djicdn.com/downloads/DJI_Matrice_4_Series/20250415/DJI_Matrice_4_Series_Known_Issue_List_CN.pdf).
- OpenRouter verification needs backend access to `OPENROUTER_API_KEY` and `MODEL_NAME` from `.env`. Both settings are present.
- Git is initialized. The dependency sync and container checks succeeded with approved network and Docker access. See `docs/STATUS.md` for commands and results.

For each step, record the date, exact calls or commands, settings, exit status, observed results and open issues using the STATUS entry format. If a required check fails, keep its box open, record a sanitized diagnostic and available options, and stop for the owner's decision. Keep secrets and raw provider responses out of the report.

## 1. Resolve the stack (brief item 1)

- [x] Record `uv --version` and the interpreter version used by the spike. Run `uv lock --project spikes` with the candidate pins and `uv sync --locked --project spikes`. Confirm both exit zero. Extract the exact versions of LlamaIndex core and its required integrations, Docling, qdrant-client, FastEmbed, markdown-it-py and sentence-transformers from the lock.
- [ ] Pull and start `qdrant/qdrant:v1.20.3` as a disposable server. Record the image tag, digest and version returned by the server. Check each explicit candidate against the installed version or artifact, including the exact model revision when loaded in step 4. Record Node and pnpm versions used by the client check in step 6. Preserve evidence for any unresolved pin.
- [ ] Before the first model download, enter the estimated cache growth in STATUS (about 1.2 GB for Qwen and a few hundred MB for Docling). Capture cache sizes before and after each load and identify already-cached files so a cache hit is distinguishable from a fresh download.

## 2. Inspect the source conversions (brief items 2 and 3)

Blocked on the table formats. Both source probes ran and the results are in [STATUS.md](../STATUS.md#phase-0-step-2-2026-12-08). Chromium was run via the locked Playwright package after the MCP call was rejected.

- [ ] **Chinese DJI web reader.** Open each identified spec URL with Playwright MCP. Record the visible table labels, data-row counts and representative label/value pairs. Run the candidate LlamaIndex web readers against the same URLs, recording reader class, call and options. Compare the Markdown tables with the browser baseline, including row boundaries and cell values. Compare a browser-backed reader where the static fetch misses rendered content. Name the reader that preserves the tables and report whether it needs JavaScript.
- [ ] **Known Issues PDF.** Inspect the original page count, tables and heading hierarchy. Run the pinned LlamaIndex Docling reader and record its Markdown export settings, page count, table rows and heading levels. Compare the exported order and available page provenance with the original at page transitions. Check whether a table spanning two pages remains one table. Report where `<!-- page: N -->` can reliably be inserted and which boundaries remain unknown.

## 3. Check Markdown structure and chunk boundaries (brief items 10, 5 and 6)

- [ ] **Section ranges.** Make a small, line-numbered bilingual Markdown fixture with repeated heading text, nested headings, a table and enough prose to force splits. Write the expected ranges by hand. Run markdown-it-py with the table rule enabled. Record heading token maps and the line-numbering convention. Verify each section by slicing up to the next heading of the same or higher level, or through end of file.
- [ ] **Node relationships.** Pass the fixture through `MarkdownNodeParser` and then `SentenceSplitter`. Record ordered node IDs, section membership, and previous/next IDs after each pass. Compare them with the actual reading order within a split section and across two sections. Check both end nodes and flag missing, stale or cross-linked IDs. Report whether recomputing the links from the final node order yields the expected neighbors.
- [ ] **Qwen3 token counts.** Load the tokenizer at the pinned model revision and supply its token-counting callable to `SentenceSplitter`. Record the callable, special-token handling and overlap. Split the same fixture at 256 and 512 tokens and independently recount every emitted chunk with that tokenizer. Report chunk count, minimum, median and maximum for each setting and investigate any limit exceeded.

## 4. Verify embeddings and retrieval (brief items 7 and 4)

- [ ] **Embedding settings.** Load `Qwen/Qwen3-Embedding-0.6B` through `HuggingFaceEmbedding` at revision `f57bff507cba2367b3afbfbc9847736d3f2479cb`. Record resolved revision, actual download/cache sizes, device, query instruction text and where it is applied. Inspect the query and passage encoding paths. Measure vector length and L2 norm for each and check for 1024 dimensions and unit norm.
- [ ] **Dense, keyword and hybrid queries.** Prepare identifiable Chinese and English chunks with distractors. Designate the correct Chinese chunk for one English question before searching. Insert them into a uniquely named `test_` collection through `QdrantVectorStore(enable_hybrid=True, fastembed_sparse_model="Qdrant/bm25")`. Inspect the collection configuration and stored points to confirm both vector fields. Record the integration calls, vector names, query settings, ranked IDs and scores for all three retrieval modes. For the English dense query, search the full sample and report the correct chunk's rank or its absence.
- [ ] **Keyword matching and fusion.** Query the sparse field alone for Chinese words, `M4T` and `V13.01.00.10` separately. Check each against its expected chunk and distractors. Trace the hybrid call through the installed integration and its request or fusion callback. Record the algorithm actually executed, its parameters and whether it is RRF. If Chinese keyword matching fails, document candidate sparse alternatives and their indexing, storage and query costs for the owner.
- [ ] **Second collection.** Repeat the create and write with a distinct `test_` collection using the same hybrid settings. Compare its vector schema with the first collection and report whether the operation succeeded. Verify both collections are removed after the probe, including on failure.

## 5. Exercise one OpenRouter tool call (brief item 8)

- [ ] Use the configured model with `OpenRouter(is_function_calling_model=True)` and one harmless deterministic tool. Request one streamed tool call, collect its argument deltas and check the assembled tool name and arguments against the expected values. Invoke the tool once and check its result. Report tool-calling and streaming support separately with the exact adapter call, model identifier and sanitized event sequence. Keep paid calls out of retry loops.

## 6. Trace the tool event into CopilotKit (brief item 9)

- [ ] Identify the supported CopilotKit → AG-UI → LlamaIndex integration from the packages' official documentation and installed APIs. Record references, exact client/server package versions, Node/pnpm versions and the adapter entry points. Exercise the path in a throwaway harness with a deterministic tool event source on the LlamaIndex side.
- [ ] Send a minimal valid run to `POST /agent/run`. Capture request fields, HTTP status, response content type and ordered run/tool lifecycle events, including how the tool call and result are correlated. Open the spike client with Playwright MCP, trigger the run and confirm the client receives tool events before run completion. Record the observed endpoint contract and distinguish live-model evidence from harness evidence.

## 7. Close the report

- [ ] Cross-check STATUS against brief items 1–10. Give each its own result with reproducible settings and observed evidence, followed by the decisions needed from the owner. Include measured cache sizes and the outcome of fixture checks. Run `uv run --locked python -m unittest discover -s tests` with the spike's locked environment selected and report its exit status and test count, including zero if applicable.
- [ ] Fill the Resolved column in `TECH_STACK.md` from the lockfile, running server, model revision and client toolchain evidence. Check that every resolved value has a matching observation and every failed check remains visible. End Phase 0 with the report.

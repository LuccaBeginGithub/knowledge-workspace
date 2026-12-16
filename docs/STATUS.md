# Status

Phase 0 verification is complete. All ten brief items passed their verification criteria with the settings and limitations below. Phase 1 is complete. All acceptance checks passed, including Qdrant readiness on its default loopback port. Phase 2 is closed. All mandatory ingestion checks passed, with browser fallback deferred by the owner.

## Phase 0, step 1, 2026-12-08

State: blocked

Commands:

| Command | Result |
| --- | --- |
| `uv --version` | Exit 0. uv 0.13.8 on arm64 macOS. |
| `UV_NO_CACHE=1 uv run --no-project --offline --python 3.12.16 python --version` | Exit 0. CPython 3.12.16. |
| `UV_NO_CACHE=1 uv lock --project spikes --python 3.12.16 --no-python-downloads` | Exit 2. DNS lookup for PyPI failed while fetching metadata for `llama-index-llms-openrouter`. |
| `UV_CACHE_DIR="$phase_cache" uv lock --offline --project spikes --python 3.12.16 --no-python-downloads` | Exit 1. The temporary copy of the local package cache lacks `llama-index-core`. |
| `docker image inspect qdrant/qdrant:v1.20.3 --format '{{.Id}}'` and `docker version --format '{{.Server.Version}}'` | Docker socket access denied by the execution environment. Image digest and server version remain unverified. |
| `node --version` and `pnpm --version` | Exit 0. Node v22.14.0 and pnpm 10.6.4 are installed. Client compatibility remains unverified. |
| `du -sh /Users/lucca/.cache/huggingface/hub/models--Qwen--Qwen3-Embedding-0.6B` | Exit 0. Existing 1.4 GiB cache with a snapshot directory for the candidate revision. |
| `git rev-parse --show-toplevel` | Exit 128. The workspace has no Git metadata. |

Result: Added the dependency manifest at `spikes/pyproject.toml`. Verified the installed CPython and uv pins and recorded them in `TECH_STACK.md`. Dependency compatibility and the Qdrant image digest still need local verification. [Docling 2.156.0 release files](https://pypi.org/project/docling/2.156.0/#files), [Qdrant v1.20.3 release](https://github.com/qdrant/qdrant/releases/tag/v1.20.3).

Expected cache growth on a cold download is about 1.2 GB for Qwen and a few hundred MB for Docling. This attempt downloaded no models.

Open issues: The lock could not be generated with available network and package cache access. A usable Docker daemon and Git checkout are also required. Phase 0 stopped at this step as required by the brief.

## Phase 0, step 1 resumed, 2026-12-08

State: in progress

| Command | Result |
| --- | --- |
| `UV_NO_CACHE=1 uv lock --project spikes --python 3.12.16 --no-python-downloads` | Exit 0 with approved registry access. 241 packages resolved. uv warned that `huggingface-hub==1.33.0` has no extra named `inference`. |
| `UV_NO_CACHE=1 uv sync --locked --project spikes --no-python-downloads` | Exit 0. 218 packages installed for arm64 macOS with CPython 3.12.16. Resolved versions are in `TECH_STACK.md` and `spikes/uv.lock`. |
| `docker version --format '{{.Server.Version}}'` | Exit 0. Docker server 27.5.1. |
| `docker pull qdrant/qdrant:v1.20.3` | Exit 0. Digest `sha256:688a2aad51c5d5321b475f797ba54d706c712988b80a20d4a56bc70b321f3649`. |
| `docker run --detach --rm --name knowledge-workspace-phase0-qdrant --publish 127.0.0.1::6333 qdrant/qdrant:v1.20.3` | Exit 0. Container `45ee841a99a4`. |
| `docker port knowledge-workspace-phase0-qdrant 6333/tcp` and `curl -fsS http://127.0.0.1:51294/` | Both exit 0. Qdrant reports version `1.20.3` and commit `0e7061a7ad2e0660ca7507ad154eb2e95e6f51c6`. |
| `git rev-parse --show-toplevel` | Exit 0. Git is initialized. The hooks directory contains sample hooks. |

Result: All Python package pins and the Qdrant image resolve. The Qwen snapshot directory matches the candidate revision and occupies 1.4 GiB before any load. The existing Docling Hub caches occupy 164 MiB for layout and 139 MiB for table models. The cold-download estimate recorded at the checkpoint still applies. This step fetched no model weights.

Open issues: The Qwen revision still needs to be confirmed during model load. Post-load cache sizes and client compatibility remain pending.

Needs owner: None for stack verification.

## Phase 0, step 2, 2026-12-08

State: blocked

| Command | Result |
| --- | --- |
| Playwright MCP `browser_navigate` on the Matrice 4 Series URL | The tool was rejected because it requires approval and its approval policy is `never`. The installed Playwright package supplied the Chromium baseline with approved execution. |
| `PLAYWRIGHT_BROWSERS_PATH=/private/tmp/knowledge-workspace-phase0-playwright UV_NO_CACHE=1 uv run --project spikes --locked --no-sync playwright install chromium --only-shell` | Exit 0. Playwright 1.65.3, Chromium Headless Shell 159.0.8154.6, 100.8 MiB download. |
| `PLAYWRIGHT_BROWSERS_PATH=/private/tmp/knowledge-workspace-phase0-playwright UV_NO_CACHE=1 uv run --project spikes --locked --no-sync python -u spikes/verify_readers.py --web` | Exit 0. Two Chinese browser baselines and six reader results. All readers emitted zero Markdown table rows. |
| `curl -fLsS --max-time 45 https://dl.djicdn.com/downloads/DJI_Matrice_4_Series/20250415/DJI_Matrice_4_Series_Known_Issue_List_CN.pdf -o /private/tmp/knowledge-workspace-phase0-known-issues.pdf` | Exit 0. SHA-256 `d7116074f1ec9373da7a27900ad91f39d04fc8d49e02685d3851bae4528d0a7d`. Rendered and inspected all four pages with `pypdfium2`. |
| `HF_HUB_OFFLINE=1 UV_NO_CACHE=1 uv run --project spikes --locked --no-sync python -u spikes/verify_readers.py --pdf /private/tmp/knowledge-workspace-phase0-known-issues.pdf` | Exit 0 on the final run. Four Docling pages, five Markdown tables, six level-two headings, three page breaks. The first offline run had raised `LocalEntryNotFoundError` resolving the cached layout snapshot's `main` ref. An approved online run resolved the ref before the successful offline retry. |
| `docker stop knowledge-workspace-phase0-qdrant` | Exit 0. Stopped the disposable server started with `--rm`. |

**Web reader result.** Chromium used locale `zh-CN`. Both supplied URLs returned HTTP 200 and their Chinese desktop pages. The final pass produced identical visible label/value pairs with JavaScript enabled and disabled. An earlier Dock 2 pass had a raw text mismatch across modes with the same row counts. Both pages use list elements for the spec pairs and expose zero DOM tables. [Matrice 4 Series](https://enterprise.dji.com/cn/matrice-4-series/specs) · [Dock 2](https://enterprise.dji.com/cn/dock-2/specs)

| Page | Spec groups | Spec rows including notes | Representative label and value |
| --- | ---: | ---: | --- |
| Matrice 4 Series | 16 | 167 | `飞行器` has 27 rows. `裸机重量（带普通桨叶）` starts with `1219 克*`. |
| Dock 2 | 24 | 149 | `机场 - 通用` has 12 rows. `产品名` is `大疆机场 2`. |

`SimpleWebPageReader(html_to_text=True, timeout=30, fail_on_error=True)` and `AsyncWebPageReader` with the same options matched all 167 and 149 ordered browser labels as level-four headings. `BeautifulSoupWebReader()` emitted plain text. Each `.load_data([url])` result contained the representative label and value, and each had zero Markdown table blocks under markdown-it-py's `table` rule. Chromium recovered the row structure from the DOM. A browser reader alone would see the same lists.

**PDF result.** The visual layout has a recurring document title, an issues heading on pages 1 and 3, and two logical issue tables. The first has 12 data rows across pages 1–2, and the second has 11 across pages 3–4. With the default `DoclingReader` converter and `md_export_kwargs={"image_placeholder": "", "page_break_placeholder": "<!-- page break -->"}`, the output was as follows. [DJI Matrice 4 Series Known Issues PDF](https://dl.djicdn.com/downloads/DJI_Matrice_4_Series/20250415/DJI_Matrice_4_Series_Known_Issue_List_CN.pdf)

| Original page | Markdown table rows including header | Markdown headings |
| --- | --- | --- |
| 1 | 7 release metadata, 9 issues | 2 × H2 |
| 2 | 4 continued issues | 1 × H2 |
| 3 | 8 issues. The release date and firmware identifier remain in the page text. | 2 × H2 |
| 4 | 4 continued issues | 1 × H2 |

Docling reported one page of provenance per table block. The first data row became the Markdown header on continuation pages 2 and 4. All four independently exported `document.export_to_markdown(page_no=N, image_placeholder="")` pages matched the corresponding segments of the full export. Prepending `<!-- page: N -->` to each page therefore gives verified page markers for this PDF. A Markdown comment inside a pipe table would end that table, so a merged table would need a separate way to preserve continuation-row page provenance. Before and after conversion, the measured Hub caches were 164 MiB for the layout snapshot and 139 MiB for the Docling model cache. The table cache briefly reached 203 MiB during model resolution and returned to 139 MiB. The Qwen cache remained 1.4 GiB and was not loaded.

Open issues: The web readers emitted no Markdown tables. Docling split both two-page issue tables. Both acceptance criteria remain open. The later Phase 0 steps and final unittest command were deferred at this stop.

Needs owner:

- **Web.** Approve heading-based specs from `SimpleWebPageReader`, or approve a DJI-specific extractor using the existing `BeautifulSoupWebReader(website_extractor=...)` hook to convert the labeled lists into Markdown tables.
- **PDF.** Approve page-local tables with page markers, or approve a Docling post-processing probe to merge continuation rows and verify a way to retain the original row page numbers.

## Phase 0, step 2 resumed, 2026-12-08

State: done

Commands: Reran the two `spikes/verify_readers.py` commands above. Both exited 0. The Playwright run used the existing Chromium installation.

Result: `BeautifulSoupWebReader(website_extractor={"enterprise.dji.com": dji_specs}).load_data([url])` rendered the Matrice 4 Series page as 16 tables with 167 data rows and Dock 2 as 24 tables with 149 data rows. The ordered pairs agreed with the Chinese Chromium baseline after whitespace was ignored. The extractor escapes Markdown cell delimiters and uses HTML line breaks for multiline values. Chromium found the same rows with JavaScript off and on. [Matrice 4 Series specs](https://enterprise.dji.com/cn/matrice-4-series/specs) · [Dock 2 specs](https://enterprise.dji.com/cn/dock-2/specs)

The Docling postprocessor combined pages 1–2 and 3–4. Markdown now contains tables of 7, 13 and 12 rows including headers, and six H2 headings. The two merged issue tables preserve all 12 and 11 data rows, including the first rows Docling had promoted to headers on the continuation pages. All four standalone `<!-- page: N -->` markers remained, and every moved row retained a verified inline `<!-- source-page: N -->` marker. The output keeps each issue table together under its starting page. Continuation rows appear before the standalone marker for their source page, so citations for those rows must use the inline marker. [Known Issues PDF](https://dl.djicdn.com/downloads/DJI_Matrice_4_Series/20250415/DJI_Matrice_4_Series_Known_Issue_List_CN.pdf)

Decisions made: Used the reader's hostname hook with source-specific selectors. Local Playwright captured both JavaScript settings. A resumed Playwright MCP run also confirmed the exact Chinese URLs, 16 and 24 groups, 167 and 149 rows, and zero HTML tables. Used the two page pairs confirmed against this PDF and Docling's table provenance. The postprocessor has no automatic detection of arbitrary continuation tables.

Open issues: Typography and whitespace equivalence were outside the cell comparison. The table logic has been verified on the two supplied web pages and the supplied PDF.

Needs owner: None.

## Phase 0, step 3, 2026-12-08

State: done

Commands: `HF_HUB_OFFLINE=1 uv run --project spikes --locked --no-sync python -u -m spikes.verify_sections` exited 0.

Result: `MarkdownIt().enable("table")` yielded the following zero-based, half-open ranges. Take the first following `heading_open` at an equal or shallower level as the exclusive end, or use EOF. Use the heading start line to distinguish repeated titles.

| Heading | Token map | Section slice |
| --- | --- | --- |
| H1 Guide | `[0, 1)` | `[0, 18)` |
| H2 Specs | `[4, 5)` | `[4, 14)` |
| H3 Details | `[10, 11)` | `[10, 14)` |
| H2 Specs | `[14, 15)` | `[14, 18)` |
| H1 Maintenance | `[18, 19)` | `[18, 21)` |

The five `MarkdownNodeParser` nodes `S0`, `S1`, `S2`, `S3`, `S4` formed a valid bidirectional chain. At size 256, the final order was `S0.0`, `S1.0`, `S2.0` through `S2.4`, `S3.0`, `S4.0`. At size 512, it was `S0.0`, `S1.0`, `S2.0`, `S2.1`, `S3.0`, `S4.0`. Each node's previous link matched its predecessor in the list, including 4 within-section and 4 cross-section links at 256, and 1 within-section and 4 cross-section links at 512. All 8 and 5 expected next links were missing, respectively. There were no stale IDs and both outer boundaries were correct. Rebuilding both directions from the final per-document order passed both runs.

`AutoTokenizer.from_pretrained("Qwen/Qwen3-Embedding-0.6B", revision=..., local_files_only=True)` supplied `partial(tokenizer.encode, add_special_tokens=False)` to `SentenceSplitter` with `chunk_overlap=32`. An independent tokenizer call on the resulting text confirmed these counts. The splitter reserves capacity for node metadata.

| Chunk limit | Chunks | Min | Median | Max |
| --- | ---: | ---: | ---: | ---: |
| 256 | 9 | 15 | 84 | 216 |
| 512 | 6 | 15 | 23 | 468 |

Decisions made: Recompute neighbor links after the final split. Use the pinned tokenizer without special tokens.

Open issues: The splitter's forward links fail without recomputation.

Needs owner: None.

## Phase 0, step 4, 2026-12-08

State: done

Commands: `docker run --detach --rm --name knowledge-workspace-phase0-qdrant --publish 127.0.0.1::6333 qdrant/qdrant:v1.20.3`, `docker port knowledge-workspace-phase0-qdrant 6333/tcp`, and `HF_HUB_OFFLINE=1 uv run --project spikes --locked --no-sync python -u -m spikes.verify_retrieval --url http://127.0.0.1:64388 --device cpu` exited 0. The Qdrant server was reached at `127.0.0.1:64388`. The first offline sparse load needed one online run to retrieve 18 FastEmbed files. The FastEmbed cache measured 92 KiB afterward.

Result: `HuggingFaceEmbedding` loaded the pinned Qwen snapshot using `local_files_only=True`, `truncate_dim=1024`, `normalize=True`, `device="cpu"` and `model_kwargs={"dtype": "float32"}`. Cached weights were 1,191,586,416 bytes, and the Hub cache stayed at 1.4 GiB with zero new weight downloads. Query norm was 1.000000043 and six passage norms ranged from 0.999999963 to 1.000000079. The default bfloat16 CPU trial returned a query norm of 1.001556822, outside the spike's `1e-5` tolerance. The first offline snapshot enumeration flagged a missing `.gitattributes` file. The probe then resolved the model weights directly at the pinned revision and loaded only the files the adapter needed.

The adapter passed `prompt_name="query"` to Sentence Transformers, which prepended `Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery: `. It passed `prompt_name="text"` for passages, with an empty prompt. Dense retrieval for “What charges the aircraft after it lands at the station?” put the predefined Chinese chunk `charge_zh` first of six. The ordered names and cosine scores were `charge_zh` 0.506729, `model_zh` 0.261041, `battery_en` 0.227960, `firmware_zh` 0.189302, `firmware_other` 0.178599, and `storage_zh` 0.160181. [Qwen model card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)

`QdrantVectorStore(enable_hybrid=True, fastembed_sparse_model="Qdrant/bm25")` used `text-dense` (cosine, 1024) and `text-sparse-new` (IDF). Both default disposable collections held six points with both fields and identical schemas. `VectorStoreQuery` ran `DEFAULT`, `SPARSE` and `HYBRID` with dense, sparse and merged limits 6. The integration batched two separate queries, then called LlamaIndex `relative_score_fusion(alpha=0.5, top_k=6)`. Fusion normalizes each nonconstant score list by its range before blending. Constant score lists keep their original scores, so fused scores can exceed 1. RRF is a separate Qdrant Query API option and was not executed here. [Qdrant hybrid queries](https://qdrant.tech/documentation/search/hybrid-queries/)

| Sparse query | Default BM25 | Same BM25 after tokenization adjustment |
| --- | --- | --- |
| `充电` | No hits | `charge_zh` 4.826138 |
| `M4T` | `model_zh` 4.352706 | `model_zh` 4.261496 |
| `V13.01.00.10` | `firmware_zh` 12.872330, `firmware_other` 8.521091 | `firmware_zh` 4.295248 |

Default hybrid ranked `firmware_zh`, `firmware_other`, `model_zh`, `charge_zh`, `battery_en`, `storage_zh` at 0.933069, 0.5, 0.127394, 0.089749, 0.065603 and 0.0. The adjusted path ranked the same names in the same order, with the first score 2.580694. The three final `test_` collections (`test_phase0_3677f7384cdc`, `test_phase0_c6212ab20f8f`, `test_phase0_bea801b186b5`) were deleted and checked for absence. `docker stop knowledge-workspace-phase0-qdrant` exited 0, and `docker ps -a --filter name=knowledge-workspace-phase0-qdrant --format '{{.Names}}'` returned no names.

Decisions made: Tested the same BM25 encoder with symmetric Chinese character bigrams and dotted-firmware token normalization through `sparse_doc_fn` and `sparse_query_fn`. It required a third index to verify the change without affecting the default collections. The adjusted input recovered `充电` and gave an exact firmware hit on this fixture. It adds a linear text scan, up to `n−1` bigrams for `n` contiguous Han characters, a sparse rebuild and potentially more postings. A Chinese dictionary segmenter with protected firmware tokens would add dictionary storage and CPU work at indexing and query time, usually with fewer postings than bigrams. Learned sparse BGE-M3 would add a separate model download, model memory and neural inference on both paths while keeping Qwen dense embeddings. Corpus-scale storage and latency were unmeasured. [BGE-M3 model card](https://huggingface.co/BAAI/bge-m3)

Open issues: The default Chinese substring check failed. Default firmware BM25 admits near-version matches. The alternative passed the three fixture queries, with broader Chinese retrieval quality and storage costs still unmeasured.

Needs owner: None for Phase 0 verification. The later implementation must explicitly select a sparse tokenization policy.

## Phase 0, step 5, 2026-12-08

State: done

Commands: `uv run --project spikes --locked --no-sync python -u spikes/verify_openrouter.py` returned exit 0 after an initial connection error returned exit 1 with zero stream frames and no request ID.

Result: Configured `deepseek/deepseek-v4.1-flash-1017` supported streamed function calling through `OpenRouter(is_function_calling_model=True, max_retries=0, max_tokens=256, temperature=0, timeout=45).stream_chat_with_tools([tool], user_msg=..., tool_required=True)`. Observed six frames, cumulative tool argument lengths `[0, 12]`, and one assembled call `double({"value": 21})`. The tool ran once and returned 42. The request streamed successfully. The argument JSON arrived as one nonempty fragment. [OpenRouter model catalog](https://openrouter.ai/deepseek/deepseek-v4.1-flash-1017)

Open issues: The first transport attempt failed before a stream was received. The one successful request verifies the configured model on this tool fixture.

Needs owner: None.

## Phase 0, step 6, 2026-12-08

State: done

| Command or check | Result |
| --- | --- |
| `uv run --project spikes --locked --no-sync uvicorn spikes.ag_ui_server:app --host 127.0.0.1 --port 8430` | Running FastAPI probe with LlamaIndex's AG-UI workflow router. |
| `pnpm --dir spikes/ag_ui_client install --frozen-lockfile --offline` and `pnpm --dir spikes/ag_ui_client exec tsc --noEmit` | Both exit 0. Final pnpm lockfile resolves one AG-UI client/core peer context with Zod 3.25.76. |
| `NEXT_TELEMETRY_DISABLED=1 pnpm --dir spikes/ag_ui_client dev` | Next.js 16.5.1 on `127.0.0.1:3430` with Node v22.14.0 and pnpm 10.6.4. CopilotKit React and runtime 1.91.0, AG-UI JS client/core 1.0.5, TS bridge 0.3.0, and React 19.3.1. |
| `PLAYWRIGHT_BROWSERS_PATH=/private/tmp/knowledge-workspace-phase0-playwright uv run --project spikes --locked --no-sync python -u -m spikes.verify_ag_ui --browser http://127.0.0.1:3430` | Exit 0. Direct HTTP and Chromium both saw the call, the correlated result and completion in order. |
| Playwright MCP `browser_navigate`, `browser_click` and `browser_evaluate` | Repeated the browser run and observed the same call and result before `RUN_FINISHED`. |

Result: CopilotKit `CopilotKitProvider` and `useAgent` connected to Next.js runtime v2. `createCopilotRuntimeHandler({ runtime, basePath: "/api/copilotkit" })` served `GET /api/copilotkit/info` and `POST /api/copilotkit/agent/phase0/run` with HTTP 200. `LlamaIndexAgent({ url: "http://127.0.0.1:8430/agent/run" })` forwarded to FastAPI. Python used `llama-index-protocols-ag-ui` 0.7.0, `ag-ui-protocol` 1.0.0, FastAPI 0.165.2 and uvicorn 0.56.0. `get_ag_ui_workflow_router(llm=llm, backend_tools=[double])` registered `/run` under prefix `/agent`. [CopilotKit LlamaIndex integration](https://docs.copilotkit.ai/llamaindex) · [LlamaIndex AG-UI router](https://pypi.org/project/llama-index-protocols-ag-ui/0.7.0/)

`POST /agent/run` accepted JSON with `threadId`, `runId` and `messages`. The probe also sent empty `state`, `tools`, `context` and `forwardedProps`. A second direct request with only the three required fields completed. The response was HTTP 200 with `Content-Type: text/event-stream; charset=utf-8`. The wire order was `RUN_STARTED`, `STATE_SNAPSHOT`, `TOOL_CALL_CHUNK`, `MESSAGES_SNAPSHOT`, `STATE_SNAPSHOT`, `MESSAGES_SNAPSHOT`, two `TEXT_MESSAGE_CHUNK` events, `MESSAGES_SNAPSHOT` and `RUN_FINISHED`. `RUN_STARTED` declared protocol `1.0`. The tool result message with `content: "42"` carried the same `toolCallId: "call_phase0"` as the call. The browser received `TOOL_CALL_START`, `TOOL_CALL_ARGS`, `TOOL_CALL_END` and the result in two snapshots before completion. The second snapshot repeated the same tool result and did not execute the tool again.

Decisions made: Used the library's default `AGUIChatWorkflow` with mocked streamed model frames and a real LlamaIndex tool call. The built-in router path uses that workflow. A future app built around `FunctionAgent` must explicitly wire its workflow events to AG-UI or adopt the built-in workflow. The live OpenRouter evidence is in step 5. The first frontend attempt exposed two AG-UI class identities under separate Zod peers and a missing provider export in the headless entry. Pinning Zod 3.25.76 and switching to the installed `/v2` provider export resolved both.

Open issues: This harness does not exercise an app-specific `FunctionAgent` bridge or authenticated thread operations. The default adapter publishes backend tool results in message snapshots.

Needs owner: None for the Phase 0 integration check.

## Phase 0, step 7, 2026-12-08

State: done

Commands: `uv lock --check --project spikes` resolved 247 packages. `uv sync --locked --project spikes` checked 224 installed packages. `UV_PROJECT=spikes uv run --locked python -m unittest discover -s tests` exited 0 with 6 tests passed. The suite uses synthetic inputs and a mocked chat transport, with no live network or credential dependency.

### Phase 0 acceptance matrix

| Brief requirement | Status | Verified result |
| --- | --- | --- |
| 1. Resolve and identify pins | PASS | Python 3.12.16, uv 0.13.8, pinned Qdrant 1.20.3 image, package locks, Qwen revision and Node/pnpm versions verified. |
| 2. Chinese web reader and table rows | PASS | The approved DJI extractor reproduced 167 and 149 rows in Markdown, with equivalent browser row counts with and without JavaScript. |
| 3. Docling PDF, page markers and spanning tables | PASS | Four pages, six H2s, 12 and 11 issue rows in two merged tables, with continuation-page provenance. |
| 4. Qdrant hybrid search, keyword behavior, and second collection | PASS | Dense, sparse and hybrid modes ran. Fusion is relative-score. Both default collections shared the schema. The adjusted BM25 probe passed the three keyword fixtures. |
| 5. LlamaIndex previous/next relationships | PASS | Raw defects were measured. Recomputing links yielded the expected final order within and across sections at both chunk sizes. |
| 6. Qwen3 tokenizer and splitter | PASS | Both budgets passed independent Qwen token recounts. |
| 7. Embedding dimension, normalization and cross-lingual rank | PASS | The pinned model produced 1024-dimensional unit vectors on CPU float32. The designated Chinese passage ranked 1 of 6. |
| 8. OpenRouter tool calling and streaming | PASS | The configured model streamed one valid `double(21)` call. Local tool execution produced 42. |
| 9. CopilotKit, AG-UI and LlamaIndex | PASS | Next.js runtime and Playwright MCP verified browser tool events and result before completion. FastAPI `POST /agent/run` streamed the deterministic workflow. |
| 10. Markdown section ranges | PASS | All five half-open ranges matched the hand-written fixture, including repeated headings and nested sections. |
| Final unittest suite | PASS | Exit 0, 6 tests passed. |

| Baseline behavior tested | Status | Observed limitation |
| --- | --- | --- |
| Generic DJI web readers produce Markdown tables | FAIL | Zero table blocks from all three generic configurations. The approved DJI extractor supplies them. |
| Default Docling joins cross-page issue tables | FAIL | It split both tables and promoted the first continuation row to the header. The approved postprocessor preserves the rows and provenance. |
| Default BM25 matches Chinese substrings and uniquely identifies dotted firmware | FAIL | No `充电` hit, and the near firmware version also matched. Same-encoder tokenization adjustment passed the fixture. |
| Raw splitter provides final forward links | FAIL | Every expected `NEXT` link was absent. Recomputing from final order passed. |
| Default CPU bfloat16 meets `1e-5` norm tolerance | FAIL | The query norm was 1.001556822. CPU float32 passed. |

Open issues: No mandatory Phase 0 check is blocked. Fixture size, source-specific reader behavior, and the AG-UI workflow boundary are documented above.

Needs owner: None. Phase 1 has not started.

## Phase 1, step 1, 2026-12-08

State: done

Commands:

| Command | Result |
| --- | --- |
| `uv lock`, `uv sync --locked` | Exit 0. Resolved 206 packages and installed 174 on CPython 3.12.16 with uv 0.13.8. The first arm64 Playwright wheel download was slow and retried by uv. |
| `pnpm --dir frontend install --frozen-lockfile` | Exit 0 on Node 22.14.0 and pnpm 10.6.4. |
| `uv run --locked python -W ignore::DeprecationWarning -m unittest discover -s tests -p test_phase_zero.py` | Exit 0, 6 tests. Existing fixture tests remain runnable from the root environment. |
| `git check-ignore .env data/app.db data/original/probe data/parsed/probe` | Exit 0, four paths ignored. Startup created the two storage directories. |
| `git config core.hooksPath .githooks` and `git hook run pre-commit` | Exit 0. The initial hook ran 18 unittests. |
| `docker compose config --services` and `docker compose config --format json` | Exit 0. Qdrant is the only service. The resolved configuration pins 1.20.3, binds 127.0.0.1:6333 and mounts the named volume at /qdrant/storage. |
| `docker compose up -d qdrant` | Exit 1. Another project binds 127.0.0.1:6333. |
| `docker compose -f docker-compose.yaml -f /tmp/knowledge-workspace-compose.bjQwwb up -d qdrant` | Exit 0 using a temporary override with published port 16333. The matching `docker compose ... port qdrant 6333` returned `127.0.0.1:16333`. |
| `curl -fsS -o /dev/null -w '%{http_code}' http://127.0.0.1:16333/readyz` | Exit 0, HTTP 200 from this project's container. `docker inspect knowledge-workspace-qdrant-1` confirmed the pinned image and named volume mount. |

Decisions made: The tracked `.githooks/` directory makes the hook reproducible on clone. README records activation and local startup. The root environment includes Phase 0 fixture dependencies in its dev group. The Compose override kept the other project's container available.

Default-port rerun: After the owner freed port 6333, `docker compose up -d qdrant` exited 0 with the checked-in Compose file. `docker compose port qdrant 6333` reported `127.0.0.1:6333`. `curl --retry 5 --retry-connrefused --retry-delay 1 -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:6333/readyz` exited 0 with HTTP 200. The server reported Qdrant 1.20.3, and Docker inspection confirmed the named volume mounted at `/qdrant/storage`.

Open issues: uv reported the inherited Hugging Face extra warning, and pnpm skipped the optional Scarf install script.

Needs owner: None for the other checks.

## Phase 1, step 2, 2026-12-08

State: done

Commands: `uv run --locked python -m unittest discover -s tests -p test_config.py` exited 0 with one test. `rg -n '\.env|config\.yaml|dotenv_values|safe_load' backend frontend/app frontend/components frontend/lib` found the sole reader in `backend/config.py`. The frontend mentions local settings in its interface.

Result: All 11 YAML sections match the brief, including scalar and list types. The example contains six blank entries. Startup and agent fixtures exercised each missing chat setting independently with zero model calls.

Decisions made: Blank Qdrant URL uses the configured local service address. The optional Langfuse extra resolved 5.3.0. Its constructor, observation and shutdown APIs were checked after `uv sync --locked --no-dev --extra observability` in an isolated environment. Blank tracing keys logged a notice without creating an SDK client.

Open issues: A remote trace requires Langfuse credentials. The blank-key startup criterion passed.

Needs owner: None.

## Phase 1, step 3, 2026-12-08

State: done

Commands: `uv run --locked python -m unittest discover -s tests -p test_foundation.py` exited 0 with five tests. `uv run --locked uvicorn backend.main:app --reload` started the application. `curl -i http://127.0.0.1:8000/health` returned 200 with SQLite and Qdrant `ok` and `chat_configured: true`.

Result: All 11 tables, all fields, enabled foreign keys, specified enums and the raw-hash index were verified. Reopening preserved one default KB and the inserted KB, product, document, version and product association. A version label of `v1` coexisted with a firmware string in the document title. Unreachable Qdrant produced a sanitized 503.

The isolated blank-settings check ran `PHASE1_BROWSER_MODE=blank PYTHONPATH=.:tests:/tmp uv run --locked uvicorn knowledge_workspace_phase1_browser:app --port 8001` against this project's Qdrant on its temporary port. `curl -i http://127.0.0.1:8001/health` returned 200 with both stores `ok` and `chat_configured: false`. The configured run's Qdrant was the existing local 1.20.3 service on port 6333.

Decisions made: Used plain SQLite with an idempotent transactional schema and default KB seed. Health keeps chat availability independent of store readiness.

Open issues: None.

Needs owner: None.

## Phase 1, step 4, 2026-12-08

State: done

Commands: `uv run --locked python -W ignore::DeprecationWarning -m unittest discover -s tests -p test_agent.py` exited 0 with six tests.

Result: The real LlamaIndex FunctionAgent used the pinned OpenRouter adapter and one tool at temperature 0.1. A mock transport produced HTTP 200 SSE with run start, tool start/arguments/end, a correlated `TOOL_CALL_RESULT`, two text deltas and run finish. The tool ran once with input 21 and result 42. Early and late 429s, timeout, empty answer and disabled chat each produced a safe terminal error. The late fixture returned the rate limit after the tool result had streamed. Captured output omitted the synthetic key, authorization header and raw provider body.

Decisions made: The FastAPI route translates FunctionAgent events using the AG-UI SDK and LlamaIndex's message conversion. This stream boundary supplies sanitized errors and preserves the verified CopilotKit client contract. The default workflow router emits raw exception text. Using the SDK's native result event preserved the tool response in the Copilot client.

Open issues: The pinned upstream inspection code emits Pydantic deprecation warnings. They do not affect the test results.

Needs owner: None.

## Phase 1, step 5, 2026-12-08

State: done

Commands: `pnpm --dir frontend install --frozen-lockfile`, `pnpm --dir frontend lint`, `pnpm --dir frontend exec tsc --noEmit` and `NEXT_TELEMETRY_DISABLED=1 pnpm --dir frontend build` all exited 0. `pnpm --dir frontend dev` served the workspace. Playwright MCP exercised navigation, mock streams and one live browser run.

Result: Sources and Viewer show empty states. Retrieval Lab and Settings routes load. Copilot disables its composer for blank chat settings. A backend outage showed a retry control, and retry restored the composer after restart. The three panels stacked at 390 px without horizontal overflow.

The mocked OpenRouter run used `PYTHONPATH=.:tests:/tmp uv run --project spikes --locked --no-sync uvicorn knowledge_workspace_phase1_browser:app` to delay fixture chunks. Playwright observed the loading indicator, `double(21)`, result 42, partial text, then `The result is 42.` and completion. With `PHASE1_BROWSER_MODE=429`, the pane showed status 429 and request ID `fixture-rate-limit` and re-enabled the composer. The independent live run through `uv run --project spikes --locked --no-sync uvicorn backend.main:app --reload` displayed `double(21)`, result 42 and `The result is 42.` while the run was active. The root pinned environment also started the backend and passed the same deterministic stream tests.

Decisions made: The Next.js runtime proxies AG-UI to FastAPI and fetches only the presence flag for chat availability. The initial development client showed CopilotKit's inspector. The final scripts opt out of CopilotKit usage telemetry, and the pane hides that inspector. [CopilotKit telemetry options](https://docs.copilotkit.ai/telemetry)

Open issues: CopilotKit reports that its thread-listing and clearing endpoints require an identity. This workspace uses only its defined run and discovery routes.

Needs owner: None.

## Phase 1, step 6, 2026-12-08

State: done

Commands: `uv sync --locked`, `pnpm --dir frontend install --frozen-lockfile`, `NEXT_TELEMETRY_DISABLED=1 pnpm --dir frontend build` and `git hook run pre-commit` all exited 0. The hook ran both unittest and ESLint. The final `uv run --locked python -m unittest discover -s tests` exited 0 with 18 tests. `git diff 9f9dc10 --check` passed. The changed paths contain neither credentials nor generated application data.

Result: Phase 1 application code and verification are committed. Browser evidence and the local fixture launcher were archived under `/tmp/knowledge-workspace-phase1-evidence.JvAe7v/`. The temporary verification servers were stopped. The default Compose service is now running on port 6333 with the retained named volume.

| Brief requirement | Status | Observed result |
| --- | --- | --- |
| 1. Environment | PASS | Locked installs, toolchain pins, ignored local files, pinned Compose configuration and the unittest plus lint hook passed. |
| 2. Configuration | PASS | All values and types matched. Either blank chat setting disables generation and startup succeeds. |
| 3. SQLite schema | PASS | All 11 tables, the raw-hash index, default KB and KB/product/document readback passed. |
| 4. Health | PASS | HTTP 200 with both stores ready and chat settings present or blank. Unreachable Qdrant reported separately. |
| 5. Frontend | PASS | Lint, strict TypeScript, production build, browser navigation and workspace states passed. |
| 6. Agent endpoint | PASS | Mock and live Playwright runs showed streamed text, the placeholder call and result 42. Safe 429, timeout and empty-answer events passed. |
| 7. Optional Langfuse | PASS | Blank keys left the app available and logged a notice. The optional SDK installed and its APIs were checked locally. |
| Compose readiness | PASS | This project's pinned container returned 200 on `127.0.0.1:6333/readyz`. |
| Compose startup at the default port | PASS | `docker compose up -d qdrant` exited 0 and published `127.0.0.1:6333`. |
| Final unittest suite and hook | PASS | Exit 0, 18 tests. The hook also ran frontend lint successfully. |

Open issues: None for Phase 1 acceptance.

Needs owner: None for implementation.

## Phase 2, step 1, 2026-12-08

State: done

Commands: `uv lock --check` and `uv sync --locked` exited 0 with 262 resolved and 229 installed packages. FastAPI started on a disposable database with `HF_HUB_OFFLINE=1 PYTHONPATH=. uv run --locked uvicorn phase2_browser:app --app-dir "$phase_dir" --host 127.0.0.1 --port 8002`.

Result: A populated Phase 1 database migrated twice while retaining its active version and passing `PRAGMA foreign_key_check`. File tests covered server-owned paths, bounded writes, SHA-256 and atomic replacement. The worker persisted jobs, recovered an interrupted job with the same ID, and enforced two retries. Uploads returned HTTP 202 and a job ID before conversion completed.

Decisions made: Used the existing SQLite tables with a schema migration. Temporary upload bytes stay under the original-file directory and are removed after the canonical original is recorded. The root project now carries the pinned ingestion readers and multipart support.

Open issues: The inherited Hugging Face extra warning remains.

## Phase 2, step 2, 2026-12-08

State: done

Commands: `HF_HUB_OFFLINE=1 PYTHONPATH=. uv run --locked python -u "$phase_dir/acceptance.py" "$phase_dir" run` exited 0. The offline unittest suite covered all seven dedup cases and KB scoping.

Result: The identical PDF re-upload returned Skipped with `same_name_and_hash` and zero new points. Changed bytes under the same name returned Skipped with a possible-new-version prompt. The confirmed upload made v2 active and archived v1. Reindex took its input from stored Markdown.

Open issues: None.

## Phase 2, step 3, 2026-12-08

State: done

Commands: The acceptance script exercised PDF, DOCX, PPTX, XLSX, TXT and Markdown jobs. The guarded fetch and `POST /documents/url` also ingested the verified Dock 2 page. The final unit suite exercised HTTP redirect, address, size and timeout fixtures.

Result: The Dock 2 snapshot contained 556,002 bytes and exposed `zh-CN`, 24 tables and 149 data rows. Its URL job reached Ready with 52 chunks. The invalid scheme and private address failed with readable reasons. A mocked challenge page failed with its own reason and exhausted exactly two permitted retries. The approved PDF postprocessor preserved cross-page rows and their page provenance for the verified original. The Playwright parsed read returned 200 and included the page 4 marker.

Decisions made: Guarded HTTP(S) owns DNS, redirects, User-Agent, the 30-second deadline and the 50 MB limit. The web reader adapter consumes the saved snapshot through the verified extractor. Docling emits Markdown, preserves detected headings and lists, embeds available image references, and maps PDF OCR, table recognition and accurate table mode. Page numbers come from PDF page provenance. Subpage crawling is disabled.

Open issues at the initial acceptance run: Browser fallback had no guarded transport mapping and the OCR adapter selected the first configured language. See the December 9 closure for the approved deferral and verified mixed-script OCR route. The cross-page merge remains limited to the verified PDF hash.

## Phase 2, step 4, 2026-12-08

State: done

Commands: `uv run --locked python -m unittest discover -s tests` exercised the product endpoints and matcher with temporary SQLite stores.

Result: Product registry edits are KB-scoped. Parent cycles and foreign IDs are rejected. Matching follows selection, URL path, filename and Markdown H1, with longest aliases and explicit confirmation on disagreement. Product IDs and provenance are stored per version.

Open issues: None.

## Phase 2, step 5, 2026-12-08

State: done

Commands: The final suite compared native and table-aware splitting. The live PDF ingestion used the pinned Qwen tokenizer and validated each saved node.

Result: Native splitting separated long table values from their headers on the fixture. Table-aware splitting preserved headers on complete-row groups and labels on oversized row fragments. New node IDs differed across versions and index configs. Final previous/next links, heading paths and bounds were checked in reading order. Unknown source offsets and pages are stored as null.

Open issues: The source-specific PDF merge relies on the verified input hash. A binary-different version uses the available page-local provenance.

## Phase 2, step 6, 2026-12-08

State: done

Commands: `HF_HUB_OFFLINE=1 uv run --locked python -u -m spikes.verify_retrieval --url http://127.0.0.1:16334 --device cpu` exited 0. The acceptance script verified Qdrant vector dimensions, HNSW, sparse IDF, payload indexes, point counts and persisted policy.

Result: The owner-approved shared preprocessor returned the exact expected fixtures for `充电`, `M4T` and `V13.01.00.10`. Only the sparse encoder receives normalized strings. The versioned policy was persisted in `index_configs.sparse_preprocessing`. A policy mismatch queued and completed a separate rebuild in the regression test with unchanged source text. The live config ID was `c2575e0d830057b2b209b0923c0a5ecd`. Both dense and sparse vectors were present on each of 35 v1 and 37 v2 PDF points.

Decisions made: Use the stable `dji_production` Qdrant alias over one physical collection per index config. Reindex validates the candidate before changing the production pointer. Qwen uses CPU float32 with 1024 normalized dimensions and batch size 16.

Open issues: Default LlamaIndex hybrid fusion remains relative-score fusion. Phase 2 acceptance queried sparse vectors directly.

## Phase 2, step 7, 2026-12-08

State: done

Commands: The final suite exercised scoped document lists and reads, historical chunk reads, deletion with an injected Qdrant failure, and successful cleanup on retry.

Result: The read endpoints selected the active version by default and accepted explicit historical version IDs within the same KB. Deletion removed fixture rows, both files and Qdrant points. Partial failure was recorded in its job and completed on retry. The experiment-index reference check can require confirmation before deletion.

Open issues: None.

## Phase 2, step 8, 2026-12-08

State: done

Commands: Playwright MCP submitted the PDF via `/docs`, polled `GET /jobs/:id`, and read the completed Markdown. `HF_HUB_OFFLINE=1 PYTHONPATH=. uv run --locked python -u "$phase_dir/forced_failure.py" "$phase_dir"` injected a failure after the v3 Qdrant write. `docker compose -p knowledge-workspace-phase2-test -f docker-compose.yaml -f "$phase_dir/compose.yaml" restart qdrant` and a backend restart retained v2. The direct sparse query in `acceptance.py "$phase_dir" restart` found `V13.01.00.10` in chunk `70e40d65-0ecd-57f3-9f46-228ad98b03af`.

Results:

| Acceptance check | Status | Observation |
| --- | --- | --- |
| Deterministic unittest suite | PASS | `uv run --locked python -m unittest discover -s tests` exited 0 with 30 tests. The hook also passed frontend lint. |
| PDF reaches Ready with both files and indexed metadata | PASS | SQLite and Qdrant agreed on 35 v1 points and 37 v2 points, with document ID, version ID and heading path on every point. |
| Duplicate and confirmed version | PASS | Identical bytes added zero points. Changed bytes prompted for confirmation. v2 became active and v1 archived. |
| Forced v3 indexing failure | PASS | The job failed after writing candidate points. v2 remained active and queryable. |
| Invalid URL, private address and challenge page | PASS | Three readable Failed outcomes. |
| Sparse persistence after restart | PASS | The exact firmware term returned the expected v2 chunk using the policy stored with its index. |

Qwen weights were 1,191,586,416 bytes. Before and after the load, caches measured 1.4 GiB for Qwen, 164 MiB for Docling layout, 139 MiB for Docling tables and 92 KiB for FastEmbed. No new model weights were downloaded. The first offline embedding load used the wrong cache path. Selecting the existing Hugging Face Hub cache resolved it.

The disposable Qdrant collections and volume were removed. The project's Qdrant on port 6333 still returned HTTP 200. Test scripts and browser evidence are under `/tmp/knowledge-workspace-phase2.ves4gz/`.

Open issues: The reader mapping limits are recorded in step 3. No mandatory Phase 2 acceptance check is blocked.

Needs owner: None.

## Phase 2 closure, 2026-12-09

State: done

Commands: `uv run --locked python -m unittest discover -s tests -p 'test_ingestion.py'` exited 0 with 12 targeted tests. The full `uv run --locked python -m unittest discover -s tests` exited 0 with 32 tests. Neither dependency manifest nor lockfile changed.

**OCR observation.** `HF_HUB_OFFLINE=1 PYTHONPATH=. uv run --locked python "$closure_dir/recognize.py" "$closure_dir"` verified the current Docling path against an image-only PDF. pypdf found an empty text layer. The installed route resolved to `ch`, RapidOCR 3.10.1 PP-OCRv6 small, on ONNX Runtime 1.32.0. All three mixed lines contained the expected Chinese and English words. Device status and firmware version lines matched exactly. The charging line rendered `72%` and came back as `7 72%`. The configured Chinese and English pair now explicitly selects that one mixed-script pass in either order. Other multi-language lists fail with a readable reason. The fixture establishes Simplified Chinese and English recognition, with broader language coverage and numeric accuracy outside this observation. [RapidOCR model list](https://github.com/RapidAI/RapidOCRDocs/blob/main/docs/model_list.md)

**Browser deferral.** The owner approved deferring browser fallback. `parsing.browser_fallback` is false. URL ingestion extracts the text present in the saved HTTP response. JavaScript-only text is absent, so an empty shell fails and a page with visible initial content can yield a partial document. Challenge pages produce a readable failure. The guarded HTTP client and redirect destination checks remain in the request path. The JavaScript-only, extensionless PDF URL and SSRF regression tests passed.

**Completed automatic rebuild.** `HF_HUB_OFFLINE=1 PYTHONPATH=. uv run --locked python -u "$closure_dir/rebuild.py"` exited 0 using real Qdrant and the pinned models. The legacy fixture collection used unprocessed BM25 and produced zero `充电` hits. Reopening the app detected the legacy policy. Startup job `a0abbefef5824edca9e554e663997155` reached Ready with six completed versions and six points. SQLite advanced from index config `87cdb61cec615807af7fbd35cafa2fbe` to `d40d1dbadf245e19bc91810e8b7ae5b5`, and the test alias resolved to the new physical collection. All 12 original and Markdown file hashes matched before and after. Direct sparse queries returned only `charge_zh.md`, `model_zh.md` and `firmware_zh.md` for the respective three fixture terms. Both test collections and the alias were removed and verified absent.

### Phase 2 final acceptance matrix

| Original brief or closure check | Status | Evidence |
| --- | --- | --- |
| Four content stores and canonical paths | PASS | SQLite, originals, the canonical Markdown files and Qdrant were exercised. The original bytes and parsed copy survived the rebuild with identical hashes. |
| 1. Manual triggers and KB-scoped dedup | PASS | All seven cases covered. An identical upload added zero points. A changed same-name upload prompted for explicit version confirmation. |
| 2. Version selection and safe activation | PASS | v2 activated and v1 archived. A forced v3 fault after upsert left v2 active and queryable. Version and collection IDs distinguish node IDs. |
| 3. Durable jobs and retries | PASS | Upload returned a job ID before conversion. Polling, two retries and interrupted-job recovery passed. |
| 4. Guarded URL fetch and PDF dispatch | PASS | Live HTML preserved the final URL and language. The extensionless PDF fixture took the PDF path. Redirect, address, timeout and size checks passed. Invalid, private and challenge inputs failed with reasons. |
| 5. Parsing and provenance | PASS | PDF, DOCX, URL, Markdown, PPTX, XLSX and TXT paths exercised. Original saved before one Markdown export with static front matter, structure and available page provenance. |
| Browser fallback and JavaScript rendering | DEFERRED | Owner approved the deferral. Static ingestion and SSRF protections are the supported path. |
| Configured mixed Chinese and English OCR | PASS | Both scripts were recognized together in the image-only fixture. The pair has an explicit mapping and other multi-language lists fail. |
| Exact percentage transcription, diagnostic | FAIL | One extra digit occurred. Exact transcription was outside the mandatory recognition and mapping checks. |
| 6. Product registry and metadata | PASS | Version-scoped IDs, KB scope, priority, alias matching and disagreement confirmation verified. |
| 7. Chunking and table handling | PASS | Pinned tokenizer and final links verified. Table-aware splitting retained headers and row labels. Bounds are recorded when known. |
| 8. Dense and sparse embeddings | PASS | Normalized 1024-dimensional dense vectors with the pinned revision and all three approved BM25 keyword regressions verified. |
| 9. Qdrant schema and completion | PASS | Dense and sparse vectors on each point, indexed payload fields, counts and version completion agreed. The stable production name is an alias over one physical collection per config. |
| 10. Reads and deletion | PASS | Active and historical reads, scoped deletion and retry after partial failure verified. Experiment use has a warning checkpoint. |
| Live PDF and persistence | PASS | Playwright upload and read passed. 35 v1 and 37 v2 points matched SQLite. The direct firmware query returned the expected v2 chunk after restart. |
| Preprocessing-triggered rebuild | PASS | Startup rebuild completed and switched both pointers. All three keyword queries passed on the new collection and source hashes stayed identical. |
| Full regression suite and evidence | PASS | 32 tests passed. Model cache sizes, counts, and index configuration IDs are recorded in the Phase 2 entries. |

Evidence scripts and outputs are under `/tmp/knowledge-workspace-phase2-close.WTcm9I/`.

Open issues: Browser fallback is deferred. OCR accuracy limits and source-specific table provenance are documented.

Needs owner: None for Phase 2.

## Phase 3, step 1, 2026-12-10

State: done

Result: A SQLite read snapshot captures the knowledge base, physical collection, active versions and explicitly authorized history. Tests cover foreign KB and archived IDs, empty scope, version promotion and collection changes after snapshot creation. Product-family tests expand a Matrice 4T model to its ancestor and a selected series to its descendants. Unselected siblings and Dock records remain outside the Matrice 4T scope.

## Phase 3, step 2, 2026-12-10

State: done

Result: All retrieval modes use the authorized KB, physical index and eligible versions. Semantic search uses the pinned Qwen model. Keyword search selects the stored sparse policy. Hybrid search uses Qdrant's native RRF with filtered prefetches and configured branch limits. An isolated live index returned the expected node `3a734e4f-de04-50d8-a891-6853b42f09ae` first for `V13.01.00.10` in both keyword and hybrid modes. Neighbor tests use scoped point reads and verify ordering, lookup boundaries and rejection of a wrong version.

## Phase 3, step 3, 2026-12-10

State: done

Result: All seven retrieval tools use the brief's signatures and bounded errors. The heading parser passed repeated-title, nested, table, front-matter and EOF cases. Raw Markdown reads keep canonical line positions and paginate at block and row boundaries. Dock 2 outline and section reads passed in the browser. An oversized unsplittable block returns a readable limit error.

## Phase 3, step 4, 2026-12-10

State: done

Result: Citation records are validated using only the current run's returned evidence, with supported provenance and exact quotation text. The Copilot links to the verified document version. Unknown IDs, fabricated quotes and false page or version metadata are unsupported and have no link.

Decisions made: Plain answers carry evidence markers, which the backend resolves to citations and exact excerpts. Structured responses are also validated when present. The first live weight run retrieved the correct chunk but produced an unusable answer format. Requesting JSON throughout the provider run caused it to skip retrieval. The final path requests tool selection on the first turn and accepts validated markers in plain answers. No retrieval settings or index contents were changed to address answer formatting.

## Phase 3, step 5, 2026-12-10

State: done

Result: The existing FunctionAgent, OpenRouter and AG-UI path now runs seven read-only tools. Tests stop a looping or parallel mock at ten reserved calls, enforce the time and evidence limits, and verify that a fixture with `ignore previous instructions` cannot serve as a directive or grant access. The agent was tested in Chinese and English with tool results streamed before the validated answer.

## Phase 3, step 6, 2026-12-10

State: done

Result: Local conversation and message records retain the question and answer, tool arguments and result sizes, citation records, model names, latency and provider usage. The exact firmware run recorded one call, one citation, 5,042 ms and 5,282 provider tokens. Mock tests verified usage aggregation and sanitized provider failures.

Open issues: Langfuse was unconfigured for the acceptance run. The local run record supplied the required trace evidence.

## Phase 3, step 7, 2026-12-10

State: done

Commands: `uv sync --locked`, `pnpm --dir frontend lint`, `pnpm --dir frontend build` and `uv run --locked python -m unittest discover -s tests` passed. The unittest count is 41. Playwright MCP ran the current Copilot against the three previously approved DJI sources in an isolated index. The disposable backend, Qdrant collection and alias were removed after verification. Project Qdrant readiness remained HTTP 200. Browser evidence and the temporary run log are under `/tmp/knowledge-workspace-phase3.5LkzO0/`.

| Real-source Copilot case | Status | Observed path and result |
| --- | --- | --- |
| Single specification and model family | PASS | `list_documents → search_chunks → list_products`. Scoped the search to `matrice_4t` and its parent, returned no Dock documents, and answered 1219 克 with a verified citation to node `300938c2-4335-5075-85df-020f13133226`. |
| Exact firmware identifier | PASS | `search_chunks` in keyword mode returned node `3a734e4f-de04-50d8-a891-6853b42f09ae` and cited V13.01.00.10 as the aircraft firmware version. |
| English question over Chinese evidence | PASS | `search_chunks` in semantic mode followed by product and document lookups retrieved the Chinese specification and cited the 1219 g value in English. |
| Exhaustive specification list | PASS | Product and document lookups → `get_document_outline → read_section`. All 12 Dock 2 general-table labels were returned in source order with a verified section citation. |
| Genuine file-version comparison | PASS | Playwright compared all seven fields on v1 page 1 and v2 page 1. It identified and independently cited the 2025-08-28 historical entry on v2 page 6. A separate run with default scope denied an explicit v1 read. |
| Question outside the documents | PASS | Hybrid and keyword search, outline and section reads returned an explicit gap about the serial number of an individual Dock 2 unit. |

The follow-up ran Playwright MCP against the existing Copilot with live OpenRouter, the app's document-version endpoints and isolated storage and Qdrant indexing. The two unchanged originals were uploaded through `POST /documents/upload` and `POST /documents/{document_id}/versions` with confirmation. Both jobs reached Ready under document `49cecb4c5f16475cb482d61ce8825bff`. Downloads from the version-specific original endpoints matched the input bytes. The default original endpoint returned v2. [Official v1 PDF](https://dl.djicdn.com/downloads/DJI_Matrice_4_Series/20250828/DJI_Matrice_4_Series_Release_Notes_CN.pdf) · [Official v2 PDF](https://dl.djicdn.com/downloads/DJI_Matrice_4_Series/20260507/DJI_Matrice_4_Series_Release_Notes_CN.pdf)

| File version | Version ID and state | Pages | Indexed chunks | SHA-256 |
| --- | --- | ---: | ---: | --- |
| v1, 2025-08-28 | `49cecb4c5f16475cb482d61ce8825bff`, archived | 8 | 64 | `1600fda799f92912d1b9a3b563e6e649864a39c07aeaf9fcc5453837868b75a8` |
| v2, 2026-05-07 | `8d11f13b61fb4ac292a7ef9d24fc8abc`, active | 13 | 104 | `9d1c8d614dc05deecc3f57cbde373a0835691519b3ba1d40cf8fc9347887c678` |

The Chinese comparison run explicitly authorized v1 in `/workspace?historyVersionId=…`. Its tool path was `list_products → list_documents` twice → `get_document_outline` for each version → `read_section` for each first page → v2-only `search_chunks` in keyword mode using the date read from v1. The answer matched both dates and all 14 version values. It identified four changed and three unchanged fields and confirmed the seven v1 values also appear in the historical v2 entry. The question named the fields but supplied no expected values or historical page number.

| Verified citation | Source | Evidence checked against the stored content |
| --- | --- | --- |
| C1 | v1, page 1 | E1, section `2b0352508add5c318f935b3c507919c6`, Markdown lines `[9, 43)` |
| C2 | v2, page 1 | E2, section `25ed8377102e5835b3005371fb537055`, Markdown lines `[9, 43)` |
| C3 | v2, page 6 | E3, Qdrant node `0e05551e-452b-5d6d-9a18-9f3f791b7cb7`, first keyword hit |

All three browser citation URLs returned HTTP 200 and served Markdown for their recorded versions. In a separate run at `/workspace`, `list_documents(include_versions=true)` exposed only v2, an explicit v1 read returned `Document version is unavailable in this run.`, and all retrieved excerpts and citations belonged to v2. The historical release remained answerable from that file.

Decisions made. The fresh verification KB had no product registry rows. The first v1 upload rejected the supplied product ID, then the normal retry succeeded after the product was registered. Initial Copilot runs retrieved the expected sections and the correct page 6 chunk but returned empty or truncated answers. Direct chunk inspection confirmed the expected facts were indexed. The pinned OpenRouter adapter used a 256-token output default. The app now explicitly requests 2,048 output tokens per completion through `config.yaml`, leaving the tool, evidence and time budgets in place. The mocked transport asserts the outgoing limit. Both live comparison prompts completed after the change.

Commands: `uv run --locked python -m unittest discover -s tests` exited 0 with 41 tests. `pnpm --dir frontend lint` exited 0. The source and citation assertions in `uv run --locked python "$compare_dir/verify_result.py" "$compare_dir"` exited 0. The persisted comparison record `3afce940b32f4da2ae98f849a5b54e1a` used `deepseek/deepseek-v4.1-flash-1017`, recorded eight calls, 13,552 ms and 31,108 total provider tokens. Browser and database evidence is in `/tmp/knowledge-workspace-phase3-compare.qHXri2/`. The temporary servers stopped, the test Qdrant collection and alias were removed, and Qdrant readiness returned HTTP 200.

All mandatory acceptance criteria for the original Phase 3 implementation passed. The version retrieval revision below has its own acceptance checks.

## Phase 3 version retrieval revision, planning, 2026-12-10

State: done. The revision was implemented and verified in the follow-up below.

The revised policy gives each run access to all successfully indexed file versions within its KB, document and product scope. Retrieval defaults to the active versions captured at run start. Copilot will discover eligible history through `list_documents(include_versions=True)` and select it explicitly through the existing tools when a question calls for it. The default workspace will support this without a URL parameter. [Revised requirements](phases/phase-3-agentic-retrieval.md) · [Revision checklist](plans/phase-3.md#version-retrieval-revision)

Source review confirmed that the current implementation gates history on document-version status and URL-supplied IDs. The rebuild already indexes both active and archived versions from stored Markdown and records their ready membership in the candidate collection before committing the active index pointer. The plan adds that membership check to the scope snapshot and tests archived retrieval after a completed rebuild and collection switch.

At planning, `uv run --locked python -m unittest discover -s tests` exited 0 with 41 tests under the original policy. The prior Playwright comparison used explicit history opt-in.

## Phase 3 version retrieval revision, implementation, 2026-12-10

State: done.

The run snapshots all eligible versions with ready membership in the captured production index and holds the active pointers separately. Default search and reads select the active pointers. The model can discover earlier files through `list_documents(include_versions=True)` and then select their IDs inside the same snapshot. Run-level document and product inputs can narrow eligibility. Copilot sends a normal run from `/workspace`. Citation verification still uses current-run evidence, and a narrowly typed clarification renders a localized question when needed.

Commands. `uv run --locked python -m unittest discover -s tests` exited 0 with 45 tests. `pnpm --dir frontend lint` and `pnpm --dir frontend build` exited 0. The build printed the existing CopilotKit notice about the caller identity required by its thread-management endpoints. The revised same-conversation test used the existing workspace chat and persisted messages.

Playwright MCP used the previous verification's original DJI PDFs, confirmed byte-for-byte on retrieval, under document `a757eacc917d43ee95a5127e91cf069f`. The active version was `1c3e0440151d4226b2131a0b2bdf13e3` (v2) and the archived version was `a757eacc917d43ee95a5127e91cf069f` (v1). All accepted browser runs used `/workspace` without a query string. The two version-specific links returned HTTP 200 and the expected canonical Markdown headers. [Official v1 PDF](https://dl.djicdn.com/downloads/DJI_Matrice_4_Series/20250828/DJI_Matrice_4_Series_Release_Notes_CN.pdf) · [Official v2 PDF](https://dl.djicdn.com/downloads/DJI_Matrice_4_Series/20260507/DJI_Matrice_4_Series_Release_Notes_CN.pdf)

| Revised acceptance check | Status | Evidence |
| --- | --- | --- |
| Active-only defaults | PASS | Offline tools with omitted versions selected only active records in all search modes and direct reads. An ordinary live question retrieved and cited v2 only. |
| Natural-language history and explicit authorized retrieval | PASS | The archived file was discovered by label and retrieved through version-scoped reads and keyword search. |
| Comparison without URL parameters | PASS | Persisted run `262d6b52c62f4f80bed2eda5461a6b2a` used `list_products → list_documents → get_document_outline` and `read_section` for both versions. Both release dates and all seven values per file matched the PDFs. C1 and C2 cited the corresponding version's page 1 section and Markdown lines `[9, 43)`. |
| Unauthorized, failed or unavailable versions | PASS | Fixtures rejected foreign KB, unknown, failed, processing and unindexed versions and missing Markdown. Empty filters returned no matches. |
| KB, document and product isolation | PASS | Fixed filters restricted discovery, search and direct reads even when an archived version had different product tags from the active version. Neighbor expansion stayed within the originating version. |
| Snapshot after promotion and collection switch | PASS | An existing scope retained its active pointer, eligible versions and collection. A fresh scope saw the promoted version and new collection. A simulated SQLite publication failure restored the prior alias and preserved both versions. Retrying that rebuild completed. |
| Historical retrieval after rebuild | PASS | Job `69c69dd85be54891923bf0c9c83913dc` reached Ready. SQLite and the alias moved to config `be225bb2caec5e29bef61cd5c7e6ede0`, with exact Qdrant counts of 39 v1 and 64 v2 chunks. Active and archived statuses and all four source files were preserved. Live run `6116fa4b99024312905015e8f13ff2f1` cited rebuilt v1 page 1 node `99dc2ff8-5c4a-52dc-b7cd-3740d206b236`. |
| Citation provenance and same-conversation follow-up | PASS | Runs `0d0ec8c33f0c400985c5edaf9c8034c2` and `ac22a3d6905a41409d2c5f8b09c8c149` shared a conversation. The follow-up reread v1 and cited v2 page 6 from node `046876f4-ecdb-5aaa-bf8b-7737dc63cab7` for the repeated historical release. Offline tests rejected prior-run evidence and forged version metadata. |
| Ambiguous version | PASS | Run `f95f70b8345e4a1b894031452e9c9800` asked the user to clarify the file version or release record, with an empty citation list. |

The first active-only browser attempt returned a sanitized chat error. A fresh run succeeded. A combined comparison and historical lookup reached the ten-call budget after finding the correct evidence. The comparison and historical follow-up passed as separate turns with the existing budget. The final comparison also corrected an extra, miscounted summary in an earlier answer whose table values matched.

The browser captures, persisted run records and passing `ingest.py`, `reindex.py` and `verify.py` commands are under `/tmp/knowledge-workspace-phase3-revision.ZCnioA/`. The test collections, alias and temporary servers were removed from service. Project Qdrant readiness returned HTTP 200.

## Phase 4, step 1, 2026-12-10

State: done

Result: Workspace requests use same-origin Next.js routes with an allowlist of upstream paths. Playwright used `WORKSPACE_BACKEND_URL=http://127.0.0.1:8003` and verified an unavailable backend and a rejected malformed document ID. Offline tests verified bounded job ordering, KB-scoped conversations and document reads, production settings, and identical outline anchors on repeated requests. A scan of 422 browser JavaScript assets found no configured chat key.

## Phase 4, step 2, 2026-12-10

State: done

Result: Playwright uploaded both DJI PDFs as versions of one document and verified the saved bytes. It observed in-progress jobs across a reload, exercised the file chooser and drag-and-drop, and checked all five duplicate prompts. It declined the changed-file suggestion and confirmed the version-like filename as v2. A metadata conflict reached Ready after retry with confirmed products. A guarded URL failure displayed its reason on both attempts. A failed v3 kept v2 active, and a disposable Markdown source was deleted after confirmation. A drag-and-drop job queued while the reindex was running. The desktop panes appeared left to right at 1440 pixels, and the 390-pixel layout fit the viewport without horizontal overflow. The separate Retrieval Lab route displayed its stub.

## Phase 4, step 3, 2026-12-10

State: done

Decisions made. Use the installed PDFium binding to render the selected PDF page on demand. This gives the workspace exact page state for navigation and citations. The viewer presents a raster image. Users can select text in Markdown or open the original PDF for its text layer. This uses the existing dependency lock.

Result: Playwright opened PDF pages, downloaded the selected original, navigated the Markdown outline and chunk links, and opened the archived version. The saved official HTML snapshot displayed in a sandboxed iframe. Offline tests verified that script and external resource references are removed from snapshot output, PDF page bounds are enforced, and repeated CJK headings receive distinct stable IDs.

## Phase 4, step 4, 2026-12-10

State: done

Result: Playwright created products, assigned a parent, edited aliases, verified persistence after reload, and saw the invalid-parent error for a cycle. Cancelling confirmation sent no reindex request. Confirming queued job `2ee26c22d4284696a9a5d55b374bfd01`, which reached Ready and displayed 512 as the active chunk size. The active config became `af8244ce0ab85bb3a9dcc65d44d3ed3f`. The offline rebuild regression forced a publication failure, verified rollback to the previous active config and alias, and then completed the retry.

## Phase 4, step 5, 2026-12-10

State: done

Result: Chat uses thread-scoped CopilotKit agents and the app's existing SQLite records for history. Playwright created and switched conversations and restored a live conversation after reload. A mock SSE run displayed its first visible text fragment before the remainder arrived. A retry after a safe run error kept one visible user question. An unsupported citation had no link. A verified record without a page or section opened its quotation. The activity panel showed tool names, arguments, result summaries and durations for live and restored runs. The backend emits answer deltas after checking citation evidence. Model reasoning is excluded from the activity stream.

## Phase 4, step 6, 2026-12-10

State: done

Decisions made. The pinned LlamaIndex AG-UI adapter forwards the run to the backend. The existing FunctionAgent binds server-validated viewer tools and relays their navigation via typed AG-UI events. Browser handlers apply the same viewer state changes as manual navigation.

Result: In v2 on PDF page 3, the question about D-RTK 3 produced `V16.01.00.02`. The first activity call was `read_document` with the selected document, v2 ID and `page: 3`. The citation returned the viewer from page 4 to page 3. Live `show_document_version` opened archived v1 and left v2 active. A live reference to the selected Markdown section returned `V14.03.00.09` and its section link opened anchor `ace8148e527950539867652ffddb930c` after reload. Browser runs with a mocked model exercised all six tools and rejected page 999 without moving the viewer. Offline tests rejected mismatched thread and version state.

## Phase 4, step 7, 2026-12-10

State: done

Commands. `uv run --locked python -m unittest discover -s tests` exited 0 with 48 tests. `pnpm --dir frontend lint` and `WORKSPACE_BACKEND_URL=http://127.0.0.1:8003 pnpm --dir frontend build` exited 0. Playwright MCP ran the live and mocked walkthroughs. The build printed the existing CopilotKit notice about its own caller-identity-gated thread endpoints. The conversation picker uses the app's scoped conversation endpoints.

Result: All mandatory Phase 4 checks passed. The disposable collections, alias and test servers were removed, and project Qdrant readiness returned HTTP 200. Browser captures, SQLite verification records and build logs are under `/tmp/knowledge-workspace-phase4.tvz5X3/`.

## Phase 5, step 1, 2026-12-10

State: done

Result. The Lab resolves index IDs within the selected KB and intersects experiment searches with the frozen version manifest and ready membership in that index. The production resolver continues to use the active production collection. Offline tests cover foreign KBs, out-of-scope versions, arbitrary collection names, and rejection of an experiment index in a Copilot request before any provider call. Migration tests reopened a prior SQLite record with its index, notes and intact foreign keys. Direct LLM trials can store a null index reference.

Decisions made. The builder offers the pinned Qwen3 embedding model and Phase 0 Qdrant BM25 sparse policy. The physical collections use 1,024-dimensional cosine dense vectors and BM25 with IDF. Search controls, the configured OpenRouter model and prompt guidance are trial inputs. Only one sparse recipe is configured, so there was no alternative sparse-only build to exercise.

## Phase 5, step 2, 2026-12-10

State: done

Result. Preview and build share the sentence and Markdown-then-sentence paths. The preview reads canonical Markdown, returns ordered chunks and token distributions, and flags table fragments that have lost their header. Offline tests ruled out parser and embedding calls during preview. The structural fixture retained its headers, and the sentence split raised warnings. The live DJI original downloaded byte-for-byte after the Lab runs and promotion.

## Phase 5, step 3, 2026-12-10

State: done

Commands. `HF_HUB_OFFLINE=1 PYTHONPATH=. uv run --locked python /tmp/knowledge-workspace-phase5.5KJf7e/preflight.py /tmp/knowledge-workspace-phase5.5KJf7e` exited 0. Both disposable collections supported the pinned named dense and sparse vectors. An identical chunk received different node IDs `b697c6da-a3c3-5c3c-aeb6-49dbcb788600` and `44ac964a-858e-5e56-a749-5f1ecaff7c1e`.

| Experiment collection | Build job | Preview chunks | Ready Qdrant count | Frozen versions |
| --- | --- | ---: | ---: | ---: |
| `test_phase5_exp_t512_o0` | `ab132a49b7b8476b894023bc1f35c939` | 39 | 39 | 1 |
| `test_phase5_exp_t128_o32` | `c1ad71a582a84a208c2110f8c85edc5a` | 140 | 140 | 1 |

Result. Both jobs initially failed when the worker passed a SQLite row into the chunker. Converting it to a mapping fixed the failure. Playwright retried both original jobs, and each reached Ready on attempt 2 after exact per-version and aggregate Qdrant validation. A Markdown source queued after both builds appeared in production, bringing its total to 65 points. Both experiments still contained only DJI version `60eaeae0029441a5b89afeb7c4d8f031`. `PYTHONPATH=. uv run --locked python /tmp/knowledge-workspace-phase5.5KJf7e/verify.py` exited 0, confirming exact live counts and disjoint node IDs, the unchanged original PDF, and a query for the later source that returned its version only in production.

Result. Playwright confirmed deletion of the 128/32 experiment. Qdrant confirmed the collection was removed. The production pointer and all three ranked IDs, scores and passages stayed identical. Saved comparisons retained the deleted experiment's evidence. Offline tests interrupted deletion and retried successfully, rejected production deletion, and checked that confirmed source deletion invalidated dependent indexes while preserving their original manifests.

Decisions made. Promotion rebuilds the entire current ready and archived corpus with the selected recipe, then publishes a new production config. The selected Lab collection keeps its frozen membership. Playwright cancelled the prompt with zero activation requests, then confirmed job `14e5fa53ac0f46be8cab54437962849d`. It reached Ready with 40 points across two versions. The alias and SQLite pointer both selected new production config `c33d3128482853e0a9018030efc06dcc`. The 512/0 experiment still had its original 39 points and one version. Offline tests verified rejection without confirmation, alias rollback after a forced publication failure, retry and subsequent ingestion into the promoted config.

## Phase 5, step 4, 2026-12-10

State: done

Result. Search Test uses the existing dense, BM25 and native RRF retrieval path. Its inclusive threshold applies to ranked scores within the selected mode. A threshold of 999 returned no results in Playwright. Clearing it restored rank 1. Offline tests verified threshold equality, top-k clamping and scope across all three modes. A mocked clock returned 125 ms. Search time includes query encoding and retrieval. Context tokens count the retrieved passage text and its evidence labels with the index tokenizer. Fixed RAG reports the context it sends after applying the evidence budget. Agentic RAG records actual retrieval calls and counts their returned evidence separately from provider token usage.

## Phase 5, step 5, 2026-12-10

State: done

Result. Live comparison `29965f8e696f4a909c4f28de8255f5a7` asked for the 2025-08-28 DJI Matrice 4 aircraft firmware. All three configurations ran keyword top-3 Retrieval Only. Their top hits came from page 1, with zero generative usage.

| Configuration | Rank 1 score | Search latency (ms) | Context tokens |
| --- | ---: | ---: | ---: |
| Production, 256/0 | 76.58028 | 260.226 | 481 |
| Experiment, 128/32 | 101.37293 | 259.363 | 376 |
| Experiment, 512/0 | 56.758545 | 259.476 | 481 |

Result. Live comparison `9c894b1f03dd4400b97c17e98568309b` used the same query. Fixed and Agentic RAG both returned `V14.03.00.09` with a verified citation to the exact DJI PDF version and page 1. Direct LLM reported insufficient knowledge. Offline tests covered an unavailable indexed trial alongside a successful direct trial, retrieval without a generative request, Direct LLM with no production index, current-run citations, and reopening saved comparisons in their original column order.

| Mode | Actual retrieval | Context tokens | OpenRouter input / output tokens |
| --- | --- | ---: | ---: |
| Fixed RAG | One keyword search, top-3 | 481 | 512 / 128 |
| Direct LLM | None | 0 | 35 / 330 |
| Agentic RAG | `list_products`, `search_chunks`, `read_document`. Search used hybrid top-10. | 2,622 | 14,999 / 394 |

Open issues. Hosted Langfuse verification is conditional on credentials, which are blank in this workspace. The application ran with tracing disabled. A fake client verified one observation per persisted trial with a shared comparison identifier and sanitized metrics.

## Phase 5, step 6, 2026-12-10

State: done

Result. Playwright exercised the four Lab tabs, previews, build progress, failed jobs and retry, search, three-column comparison, delete and promotion confirmations, saved history and notes. The saved note “Fixed RAG cited page 1 during acceptance.” survived reopening the run. An intercepted empty catalog verified the loading indicator, empty index list and disabled build button. Lab navigation and history left the production setting unchanged. Only confirmed promotion changed it.

## Phase 5, step 7, 2026-12-10

State: done

Commands. `uv run --locked python -m unittest discover -s tests` exited 0 with 54 tests. `pnpm --dir frontend lint` and `WORKSPACE_BACKEND_URL=http://127.0.0.1:8005 pnpm --dir frontend build` exited 0. The pre-commit hook reran the same unittest and lint checks successfully. The build emitted the existing CopilotKit caller-identity notice for its built-in thread endpoints. The app uses its own conversation endpoints.

| Phase 5 requirement | Result |
| --- | --- |
| Chunking Preview | PASS |
| Isolated Index Builder and frozen versions | PASS |
| Index listing, safe deletion and confirmed promotion | PASS |
| Search Test with ranks, scores, scope and measurements | PASS |
| All four comparison modes | PASS |
| Comparison records, history and editable notes | PASS |
| Retrieval Lab UI and live workflows | PASS |
| Tracing when configured | PASS with a fake client. Hosted verification awaits credentials. |

Result. All mandatory Phase 5 criteria passed. The disposable Qdrant collections, alias and temporary servers were removed. Project Qdrant readiness at `http://127.0.0.1:6333/readyz` returned HTTP 200. The isolated SQLite data, live verification scripts, Playwright capture and logs are under `/tmp/knowledge-workspace-phase5.5KJf7e/`.

## Copilot run traces, 2026-12-10

State: done

Result. Agent Activity is attached to each new Copilot answer or failed attempt. Expanding it loads the SQLite trace for that response. The trace shows chronological provider calls, serialized input messages, output, selected tools, full tool results and provider token usage. Failed attempts stay visible after a retry or reload. Earlier runs can still show their saved tool summaries.

Decisions made. Capture the serialized messages and streamed response fields at the existing OpenRouter HTTP client. The configured request, model and agent budgets remain the same. Trace storage excludes HTTP credentials and provider error bodies. It redacts configured API credentials if they appear in captured text.

Verification. A live `deepseek/deepseek-v4.1-flash-1017` agent run returned reasoning on two of three calls. OpenRouter returned 60 and 38 reasoning characters with five and four structured reasoning details. LlamaIndex preserved those 98 characters as thinking deltas and blocks. The first call returned no reasoning. Playwright exercised a mocked HTTP 429 after a successful tool call, then inspected the full tool result and the successful retry. Both traces remained attached after reload. The offline suite passed all 55 tests. Frontend lint and TypeScript checks passed.
## Phase 4d, step 0, 2026-12-11

State: blocked before the master fast-forward. The owner's checkout is on `7eff0c0a41a339a6e3c56c00b32ea2edca7e3781`. The repair candidate is `c5c9e928d5684587a8f037faef5fc1c351019bf0` on `fix/phase-4d-citation-behavior`, in the sibling `knowledge-workspace-4d-master-fix` worktree. The [revised plan](plans/phase-4d.md) is on the experiment branch.

| Verification on the repair candidate | Result |
| --- | --- |
| `uv run --locked python -m unittest discover -s tests` | Exit 0, 54 passed. The pre-commit hook also ran all 54 successfully. |
| `pnpm --dir frontend lint` and `pnpm --dir frontend exec tsc --noEmit` | Both exited 0. |
| Mocked provider requests through `POST /agent/run` | Two single-call responses with optional tool choice and zero tool calls. The greeting and the answer with an unknown `[E999]` marker each streamed and persisted verbatim. The latter produced an unsupported citation with a null link. |
| Owner checkout `git status --short --branch` compared with `git diff --name-only master fix/phase-4d-citation-behavior` | Seven modified paths in common. No merge or rebase was attempted. |

**Overlapping paths**

- `backend/agent/records.py`
- `backend/agent/stream.py`
- `backend/api/conversations.py`
- `backend/storage/database.py`
- `frontend/components/copilot.tsx`
- `tests/test_agent.py`
- `tests/test_foundation.py`

**Decisions made**

- Persist `missing_citations` separately from answer text and token usage. A delivered answer without any in-text citation marker gets 1. An answer containing a marker gets 0. The validation record tracks unsupported markers independently. Earlier rows and failed attempts without a delivered answer have no measurement.
- Keep new plain-text evidence markers and existing structured citation markers clickable when verified. The citation validator returns the model's plain text verbatim and preserves the answer field of the existing structured response format.
- Apply the file-level stop even where different lines might merge cleanly. The isolated candidate remains available. Creating the original-arm worktree, rebasing the experiment, ingesting the three URLs and collecting trial runs all depend on the fast-forward. There are zero experimental ingestions and zero measured runs, so no failed runs or comparative results are available.

## Phase 4d, owner-trace integration, 2026-12-11

State: blocked during cherry-pick. The original checkout passed all 55 unittests, frontend lint and TypeScript checks before the owner changes were committed on `owner-trace` at `029afb2af992fad58ddf080a50c7bd9d0d7d02d6`. At initial inspection 12 tracked files had 187 insertions and 48 deletions. The 12 untracked files were AGENTS.md, CODE_STANDARDS.md, PROCESS.md, backend/agent/trace.py, frontend/components/agent-activity.tsx and the phase briefs for 0, 1, 2, 4, 4d, 5 and 6. The owner commit also contains the requested ignore rules.

Decisions made. Added `.env.*`, `!.env.example`, `data-*/`, `results/`, `secrets/`, `*.pem` and `*.key` to the existing ignore rules. Staging was limited to the explicitly inspected source and documentation files and .gitignore.

Result. The cherry-pick of `c5c9e928d5684587a8f037faef5fc1c351019bf0` remains pending with the conflict resolutions staged. The pre-commit unittest suite ran 55 tests and exited 1 with one error in `test_version_clarification_and_uncited_answer`. Its positional assertion reads the trailing `workspace.trace` custom event as a snapshot and raises `KeyError: 'snapshot'`. The earlier assertion checking verbatim answer text passed. The event stream emits STATE_SNAPSHOT, then workspace.trace, then RUN_FINISHED.

The requested stop on failure applied before the cherry-pick commit, subsequent checks or fast-forward. Master is still `7eff0c0a41a339a6e3c56c00b32ea2edca7e3781`. There were no corpus ingestions or measured runs.

## Phase 4d, integrated baseline and isolated worktrees

Master and detached original: `0ebf25b3748a8b6fcdee3a4daae7271131bd6b93`. Rebased experimental plan: `6058c41d0646fb91060f41fda46dc00dee286c30`. Owner checkout clean. Suite 55/55, lint and typecheck exit 0. Mock requests preserved a zero-tool greeting and a zero-tool [E999] answer with unsupported unlinked evidence, correct metrics and exact persisted trace.

**Decisions made**

Select STATE_SNAPSHOT by type in the clarification/uncited test. The backend dispatches on LlamaIndex event classes. Copilot subscribes to typed callbacks and associates workspace.trace by message ID. Backend last-message indexing selects the incoming user turn. Intentional terminal-event assertions in protocol tests still hold. No production consumer needed a change. Use automatic URL titles for the experimental corpus and keep existing upload filenames for sources without a URL.

Before isolated startup, the owner SQLite SHA-256 was `9e33fe4dfd37d8b6ea2a222113e66cbdc729b00069962d25353e23f25b15748b` with no WAL/journal. The production alias selected `dji_production_7fc6762ee5b35b9681e1580549e1683f` with 44 points, 256 tokens, overlap 0.

## Phase 4d, steps 1–4, 2026-12-11

State: done on the experiment branch. The detached original used the integrated master SHA recorded above. Both HTTP processes ran on loopback, with separate linked checkouts, separate `data-4d/app.db` files and separate Qdrant aliases. Both health requests returned 200. The two current sets of document and version IDs are disjoint. The original product assignments and conversation writes are absent from the experimental database. The owner database was accessed only by the filesystem fingerprint check.

The experimental database passed `PRAGMA foreign_key_check`. Inspection of every table and column found zero product tables or columns. Three active versions use URL-derived titles. The browser displayed the same titles as the first actual provider request. The application keeps original source spans, full heading paths, version IDs and neighbor links. The five experimental tools accept titles, heading paths or current-run labels. The current-run validator keeps an unsupported label visible and unlinked.

The paired index audit visited all 86 experimental points and all three version-local neighbor chains. The largest stored string was 256 Qwen tokens. For the first cited Matrice 400 search hit, the saved search result after its label, restored node text, Qwen document input and BM25 callback input matched byte for byte. Recomputed BM25 dimensions and weights matched the stored vector; the largest absolute dense-coordinate difference was 2.36 × 10⁻⁷. The sparse encoder applies Han bigrams and dotted firmware normalization after this shared input. The [index audit](../results/index-audit.json) includes the actual strings.

**Decisions made**

- Bind the title to the logical document at import inside the SQLite transaction. Preserve upload filenames for inputs with no URL. Strip locales and HTML extensions from URL titles and resolve collisions per knowledge base.
- Count the heading prefix within the chunk budget and retain the full source path in the private payload. Pagination uses a one-based child ordinal for outlines and the previous character continuation for reads.
- Use the merged trace event and typed AG-UI snapshot for integration tests. Replaced the old positional snapshot assertion. A second test fixture initially encoded the two newline separators as literal backslashes. Corrected the fixture against the captured Top-5 wire request.
- The live Q9 document run emitted parallel tool requests and returned the same E1 label from concurrent reads. It ended at the tool-call limit without delivering an answer. After measurement, serialized tool execution per run and added a concurrent-label regression. No successful measured turn had a repeated issued label. Post-run checks also covered direct leaf outlines (a size-only response), restored private search timing and effective parameters for the Lab, hardened launcher destination checks, and excluded generated page annotations from quoted chunk evidence. Scored calls were never repeated or prompt-tuned.

## Phase 4d, steps 5–6, ingestion and measured trials, 2026-12-11

State: done. Implementation and deterministic regression commit on the experiment branch: `230857fae54e68a07feebd74819ab83358ed4dfb`. Both HTTP backends ran native ingestion against the same three official URLs. The registered baseline product `matrice_5t` (`21d2f0234e464dd38c1f9c5d4c8a7c5a`) covers the first two rows. `matrice_400` (`ac8da2aa6ee34bbfa93c86c1c97450f6`) covers the third. Every job reached Ready on its first attempt. The raw source hashes and parsed Markdown bodies matched pairwise. Application front matter is arm-specific.

| URL-derived title | Original chunks | Document-centric chunks | Markdown body characters |
| --- | ---: | ---: | ---: |
| matrice-5t | 6 | 6 | 1,366 |
| matrice-5t/specs | 43 | 46 | 10,555 |
| matrice-400/specs | 34 | 34 | 8,717 |
| Total | 83 | 86 | 20,638 |

The physical collection names are `test_4d_original_119bb5b42d855d0bb635a3e21dcf6ec9` and `test_4d_document_2cec6e1fb22856cc95ce1bb607922b7f`. Top-5 shared the latter. Settings were 256 tokens, overlap 0, Markdown then sentence splitting, normalized 1,024-dimensional `Qwen/Qwen3-Embedding-0.6B` at `f57bff507cba2367b3afbfbc9847736d3f2479cb`, Qdrant BM25 with `han_bigrams_dotted_firmware` v1, and hybrid reciprocal rank fusion. Both agents used `deepseek/deepseek-v4.1-flash-1017`, temperature 0.1, 120 seconds, 10 tool calls, 16,000 evidence tokens and 2,048 maximum output tokens. [Corpus hashes, paths, IDs and index membership](../results/corpus-audit.json)

The runner executed all 30 arm/question cells as specified: 29 applicable cells, 31 measured turns, 27 delivered answers, four recorded failures. Q1–Q9 used fresh conversations. For each agent the two Q10 turns share a thread. Fixed Top-5 has no Q10. Raw final model output equaled delivered text on all 27 successful turns.

**Reproduction**

- From the intended linked checkout launch `uv run --locked python <experiment-worktree>/eval/server.py` with `EVAL_ARM=original` or `document`, `EVAL_DATA_DIR=$PWD/data-4d`, `EVAL_DB=$PWD/data-4d/app.db`, the matching `EVAL_COLLECTION=test_4d_original` or `test_4d_document`, port 8014 or 8015 in `EVAL_PORT`, and the owner checkout in `EVAL_SETTINGS_ROOT`. The original imports its detached code. Credentials stay in settings.
- On an empty isolated store, `uv run --locked python eval/ingest_corpus.py http://127.0.0.1:8014` and the same command on 8015 each completed three jobs. The measured stores and ignored result files remain available locally. The temporary servers were shut down after verification.
- `uv run --locked python eval/compare.py <arm> <url> <that-arm-db>` wrote a row per turn. `python -m eval.costs ../knowledge-workspace`, `python -m eval.audit_corpus`, `python -m eval.audit_index`, `python -m eval.audit_tools` and `python -m eval.report` ran under the same locked uv environment. Cost verification uses the existing generation IDs. It makes no model requests.

## Phase 4d, step 7, measured comparison, 2026-12-11

State: measured comparison complete. The verified implementation and evaluation harness are at `81fc2560b1792c52544d494e9158c78ac16ed8a3` on `experiment/document-centric-rag`. The owner master and original arm are both at `0ebf25b3748a8b6fcdee3a4daae7271131bd6b93`. Formal owner grades are pending. All four failures are included in the totals. Cost and token coverage count provider calls with reported figures. The first original Q1 call had no returned generation ID, HTTP status or usage, so its charge and tokens are unknown.

| Cases | Arm | Turns | Answered | Tool calls | Fixed retrievals | LLM calls | Input tokens | Output tokens | Usage coverage | Total sec | Median sec | Known USD | Cost coverage |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q1–Q9 | top5 | 9 | 9 | 0 | 9 | 9 | 7790 | 3046 | 9/9 | 22.49 | 2.74 | 0.00186988 | 9/9 |
| Q1–Q9 | original | 9 | 6 | 35 | 0 | 31 | 156689 | 5705 | 30/31 | 73.39 | 7.43 | 0.01494455 | 30/31 |
| Q1–Q9 | document-centric | 9 | 8 | 20 | 0 | 20 | 43435 | 4088 | 20/20 | 34.45 | 3.23 | 0.00417250 | 20/20 |
| Q10 | original | 2 | 2 | 9 | 0 | 8 | 34880 | 1472 | 8/8 | 18.0 | 9.0 | 0.00313024 | 8/8 |
| Q10 | document-centric | 2 | 2 | 2 | 0 | 4 | 7359 | 450 | 4/4 | 6.21 | 3.1 | 0.00047764 | 4/4 |

**Observed outcomes**

| Case | Fixed Top-5 | Original agent | Document-centric agent |
| --- | --- | --- | --- |
| Q1 · 400 range | Correct principal ranges. Added strong-interference range starts at 5 km; the page says 1.5 km. | Chat error, zero executed tools. | Returned both regulatory ranges and their conditions. |
| Q2 · 5T range | Returned 40 km IC and 20 km CE/SRRC/MIC. | Evidence-token limit after eight tools. | Returned the two source ranges with the page's IC qualifier. |
| Q3 · absent 350 RTK | Reported missing model. | Reported missing model. | Reported missing model and identified its additional examples as different models. |
| Q4 · compare flight times | Returned 59 minutes for both. | Returned 59 minutes for both. | Returned 59 minutes for both. |
| Q5 · whole transmission section | Partial. Omitted both range subsections and download rates, and left a frequency band incomplete. | Read the section and returned all eight parameter groups. | Search followed by a section read. Returned all eight parameter groups. |
| Q6 · English question | Answered in English with 40 km FCC and 20 km CE/SRRC/MIC. | Answered in English with the two ranges. | Returned the two ranges in Chinese. |
| Q7 · inventory | Interpreted “文件” as file formats and listed exFAT/JPEG/MP4. | Listed three documents; both evidence markers were flagged unsupported. | Listed the three inventory titles, zero tools. |
| Q8 · greeting | Direct greeting after the automatic retrieval. | Direct greeting, zero tools. | Direct greeting, zero tools. |
| Q9 · what do you know | Retrieved navigation and trademark fragments and incorrectly generalized that no specific 400 parameters were available. | Evidence-token limit after five tools. | Tool-call limit after ten tools. |
| Q10.1 · 400 flight time | N/A | Returned 59 minutes. | Returned 59 minutes. |
| Q10.2 · 5T follow-up | N/A | Resolved 5T and returned 59 minutes. | Resolved 5T and returned 59 minutes. |

The `tool calls this run` column counts executed model tools. Q1–Q6 in fixed Top-5 are the only delivered factual answers with zero model tool calls. Each had one automatic hybrid retrieval. No agent answered a factual turn without a tool in this sample. The original Q1 failure is distinguishable from a zero-tool answer. Each eligible cell ran once. The original and document-centric agents differ in product handling, prompt, tools and chunk inputs together. These measurements cannot attribute the outcome to a single change.

| Failed turn | Run ID | Recorded outcome |
| --- | --- | --- |
| Original Q1 | `1a88c826b6724127924867d15a4d665c` | Chat request failed. No provider response metadata. |
| Original Q2 | `4f42f6b4b45f4065887d246777030670` | Evidence-token limit. |
| Original Q9 | `19807b23d10c407ba89a01a6cb69acf9` | Evidence-token limit. |
| Document-centric Q9 | `6891705c3555494085088c448fb8761a` | Tool-call limit. Parallel reads duplicated E1 in this failed trace. |

**Trace and size checks**

The first actual system messages were 382 tokens for original, 212 for document-centric and 56 for Top-5, using the same pinned Qwen tokenizer. The experimental inventory added 29 tokens. Provider-reported inputs also include message formatting, tool schemas, evidence and conversation history.

| Output | Largest measured live | Offline boundary fixture |
| --- | --- | --- |
| Search | 1,786 Qwen tokens | 1,830 tokens, 7 of 8 long hits and a truncation notice |
| Outline | 550 Qwen tokens, 40 lines | 352 tokens, 40 lines, continuation from child 40 |
| Read | 1,975 characters | 3,946 characters, at a complete table row with a continuation |

All five tools were inspected at the provider-message boundary. The live runs selected search, outline and read_section. A mock provider exercised those three plus read_document, expand and an unknown-title error. The model saw plain text, evidence labels, heading paths and documented continuation controls. The provider function-call envelope carries its own protocol identifiers. Citation records and the UI retain the exact version and source span. Locally retained evidence is outside Git as requested.

- [Merged per-turn table](../results/merged.md), [side-by-side answers](../results/answers.md), [cost and latency totals](../results/metrics.md).
- [Original trials](../results/original.json), [document-centric trials](../results/document-centric.json), [fixed Top-5 trials](../results/top5.json).
- Full experimental traces for [Q1](../results/trace-Q1.json), [Q3](../results/trace-Q3.json), [Q5](../results/trace-Q5.json) and [Q7](../results/trace-Q7.json).
- [Exact tool text and token counts](../results/tool-samples.json), [mock tool trace](../results/fixture-tool-trace.json), [boundary sizes](../results/boundary-audit.json), [encoder replay](../results/index-audit.json).

**Verification**

- `uv run --locked python -m unittest discover -s tests` exited 0 in both worktrees. Original 55/55. Experimental 64/64. The experimental suite includes title/collision rules, real Qdrant sparse-callback capture against an in-memory collection, label ordering, section pagination, provenance, version-local expansion, the five wire contracts and the one-call fixed arm.
- Frontend lint and TypeScript exited 0 on integrated master and the experimental branch. The experimental production build exited 0.
- Playwright restored the measured Q7 conversation, verified the three actual titles, restored Q1, and opened its first citation at version `e262c6a2c23543589c7d3978721cb134`. Settings contained the production index controls. A separate HTTP-mocked upload and retry survived reload, required no product field, and issued no product requests while visiting Workspace, Retrieval Lab and Settings.
- At the final integrity check the owner's `data/app.db` still had SHA-256 `9e33fe4dfd37d8b6ea2a222113e66cbdc729b00069962d25353e23f25b15748b`. No WAL or journal was present. `dji_production` still pointed to `dji_production_7fc6762ee5b35b9681e1580549e1683f` with exactly 44 points. Owner master and detached original both had clean Git status.

**Decisions made**

- Preserve all measured failures and report known costs with coverage. OpenRouter returned generation charges for 71 of 72 provider calls across the three arms. The missing receipt belongs to original Q1. The merged table records its cost as unknown.
- Leave owner grades pending and record post-run source checks separately. Single trials do not establish a general accuracy ranking. No answer key was created and no prompt was changed in response to these measurements.
- Keep the experimental implementation and reproducible evaluation scripts in Git. Preserve full trial traces and derived reports in this worktree’s ignored `results/` folder.

## Document-centric workspace model selection, 2026-12-11

The local preview is available at [the Document-centric workspace](http://127.0.0.1:3015/workspace). The API runs on port 8015. The three existing source versions were indexed and validated in a persistent Qdrant v1.20.3 service on port 16333. Matrice 5T has 6 overview and 46 specification chunks. Matrice 400 has 34 specification chunks.

| Check | Result |
| --- | --- |
| `uv run --locked python -m unittest discover -s tests` | 65 passed. The workspace test checks the outgoing model on every LLM call, the next turn's default, history and rejection of an unknown model. |
| `pnpm --dir frontend lint`, `pnpm --dir frontend exec tsc --noEmit`, `pnpm --dir frontend build` | Passed. |
| Playwright on port 3015 | DeepSeek answered an inventory question in run `13b9f6d1-e95a-4494-9e24-0ffeacbce6b0`. In the same conversation GLM answered a Matrice 400 question with linked evidence in run `059acec4-4913-402c-9a98-271a2cd21c66`. The requested and provider-returned model matched for all three LLM calls. After reloading, both turn labels and the GLM selection were present. |

**Decisions made**

- Offer the two models already exercised on these documents. The configured default is the first choice, and each run takes an independent selection. Store the preference in the browser and the requested model in the existing message record.
- The existing Docker listener on 6333 timed out. The preview uses the project-pinned Qdrant release with isolated on-disk storage under `data-4d/qdrant-service`. The [README](../README.md) includes restart commands.

## Conversational follow-ups, 2026-12-12

Run `596c08be-e9f4-4ce8-b491-ec849550a301` received four prior replies containing `[E1]` and made zero tool calls. Both citations in its answer were unsupported. The revised prompt allows attributed recall and requests fresh retrieval for verification, updated information, original sources and new facts. The backend strips citation markers from prior user and assistant messages only in the model input.

Live GLM checks in one conversation on the Document-centric workspace:

| Turn | Tool calls | LLM calls | Result | Run ID |
| --- | ---: | ---: | --- | --- |
| New Matrice 400 signal-range question | 1 | 2 | FCC 40 km, CE/SRRC/MIC 20 km, two verified citations | `a6fddeb4adeb4e66ba766abb91ae7a09` |
| Identical question | 0 | 1 | Attributed both values to the previous conversation, no markers or links | `aa676a3146454174a3aea01b94951cd1` |
| Verify those distances against the current original specifications | 1 | 2 | Three verified citations to the Matrice 400 specifications | `f34763b7c1f14786ad7fbaef41f0905e` |
| Ask about a previously undiscussed flight time | 2 | 3 | 59 minutes, three verified citations | `bb4f38e5b8db4f56998b3636d621090c` |

The saved history returned the original messages, with 2, 0, 3 and 3 citations respectively. All eight source links opened. The full unittest suite passed 66 tests, and frontend lint and typecheck passed.

**Decisions made**

- The existing agent decides between recall and retrieval in its normal call. An answer without citation markers or declarations passes through verbatim with an empty citation list. The existing missing-citation metric still records marker absence, including intentional recall. An unknown marker remains unsupported and unlinked.
- An intermediate live run (`a00007a61051457696f721b314c77a51`) recovered from a search error by reading a section, but omitted citations. The OS temporary directory had lost the BM25 model files. Restored the same model revision in the persistent FastEmbed model directory, explicitly instructed the agent to include the label for every retrieved fact, and repeated the four-turn check above. Tool counts are observed outcomes, not fixed routing rules.

## Document-centric workspace interface and citation storage, 2026-12-12

State: done on the current project's `master` branch. Before this change, `master` and `experiment/document-centric-rag` both pointed to `3500393`. The first interface commit was fast-forwarded into `master`. Final implementation and verification used the main checkout.

The workspace has a persistent English / 简体中文 selector, separate conversation-switching and creation controls, and IME-aware message submission. Current Sources shows the original import URL or first uploaded filename and the recorded document creation date. Upload Sources and Upload Progress follow the collapsible list.

**Decisions made**

- Read the normal citation passage from the version's canonical Markdown using character offsets. Page annotations are removed with the same rules used for the indexed body. Compare the complete contextualized text before validating quotes. Repeated or reconstructed table fragments can lack a unique contiguous span. Only those unanchored chunks need the original body fallback. Existing indexes remain readable and newly built indexes omit the redundant field on anchored points.
- The citation card fetches the exact node through the Chunk Viewer API, scoped to the knowledge base, document and cited version. New citations record readable labels and source offsets. Saved conversations can resolve older labels and use the saved quotation when the cited node is no longer available.

| Check | Result |
| --- | --- |
| `uv run --locked python -m unittest discover -s tests` | Exit 0, 68 tests. Coverage includes missing or stale duplicate bodies, mismatched source spans, generated page markers, unsupported prefix quotes, unanchored table evidence and cross-version node lookup. |
| `pnpm --dir frontend lint`, `pnpm --dir frontend exec tsc --noEmit`, `pnpm --dir frontend build` | All exited 0. |
| Read-only audit of the existing Document-centric Qdrant index | For all 86 nodes across three versions, slicing canonical Markdown by the stored offsets reproduced the previous raw body exactly. |
| Playwright, existing corpus | Restored a Matrice 400 conversation. The citation card displayed the readable version and exactly matched the stored contextualized chunk. Navigation, trace inspection and language persistence passed. |
| Playwright, main checkout with temporary SQLite, in-memory Qdrant and fixture provider | File and URL uploads reached Ready and appeared without reloading. Verified filename, clickable URL, recorded date, section order and collapse, version navigation, new chat, session restore and exact citation display. Shift + Enter inserted a newline, composition events submitted zero times and Enter submitted one turn. |

## Matrice 400 FAQ import recovery, 2026-12-12

The original FAQ snapshot and parsed Markdown were present after the first import failed at the chunking stage (07:50:49 UTC). The worker recorded a generic ingestion error. The precise exception from that attempt is unknown. A read-only replay produced 25 chunks from the same Markdown with the pinned, locally cached tokenizer. A separate replay with network access confirmed that tokenizer initialization issued Hugging Face Hub metadata requests despite the cached revision.

The provisioned preview was restarted with `HF_HUB_OFFLINE=1` and the existing FastEmbed cache. Retrying the original job through the API completed at 07:53:30 UTC. The frontend proxy returned the active `matrice-400/faq · v1` version and 25 chunks. A hybrid search restricted to that version returned three hits.

## Document-centric image indexing, 2026-12-12

The Matrice 400 Quick Start Guide contained 53 embedded PNGs in the parsed Markdown.
Their base64 data entered the tokenizer and produced 1,891 chunks for an eight-page
PDF. The updated chunk builder removes inline image encodings before it counts
tokens. Ingestion, index rebuilds and the Retrieval Lab use the same builder.

**Decisions made**

- Preserve the original file, canonical Markdown and parser page markers. Map
  retained text back to canonical character ranges. A repeated table header
  and its data rows can each have their own range. Only fragments that cannot
  be recovered from the source still use a stored body.
- Use fresh node IDs when an index rebuild removes embedded image data. A saved
  citation can continue showing its validated quote if its old node is gone.
- Verify the replacement in a separate Qdrant collection before changing the
  active version's points. For the guide, all 48 replacement chunks cover the
  retained source text and all 48 citations validate against the original
  Markdown. Ten table chunks use separate header and data ranges.

The active guide index now contains 48 chunks. All 1,891 old point IDs were
removed. The other four documents retained all 111 points, including identical
payloads and vectors. The PDF and canonical Markdown matched their pre-rebuild
SHA-256 digests. The temporary verification collection was removed.

| Check | Result |
| --- | --- |
| `uv run --locked python -m unittest discover -s tests` and `pnpm --dir frontend lint` | Both exited 0. All 71 regression tests passed, including exact citation recovery around image data and repeated table headers. |
| `POST /chunking/preview` through the workspace on port 3015 | All 48 preview passages exactly matched their active stored chunks. Each stored chunk had a verified citation and a page range within the eight-page PDF. |
| `POST /retrieval/test` restricted to the guide, query `电源按键` | Hybrid, keyword and semantic searches each returned three passages. Every returned passage matched its stored node and passed citation validation. |
| Playwright on port 3015 | Opened the original PDF and rendered its first two pages, opened Markdown, and compared all 48 displayed chunks to their stored text while navigating the Chunk Viewer. |

## Phase 5d, step 1, 2026-12-12

New Docling exports omit picture bytes and preserve independently serialized captions and text. All ingestion formats pass through the shared image cleaner before heading extraction. Legacy files use its read-time projection in the workspace and retrieval tools. Existing stored chunk citations still resolve in their original coordinate space. Wrapped image data uses a line map for historical section anchors.

**Decisions made.** Keep existing version files and active indexes in place so old search nodes, archived or experimental versions and saved quotes remain usable. Map legacy direct-read evidence back to the unchanged source. Use cleaned-text offsets for continuation within a tool read.

**Verification.** `uv run --locked python -m unittest discover -s tests` exited 0 with 73 passing tests. On the provisioned guide, the readable Markdown was 24,201 characters, down from 460,893. Reading “Quick Start Guide” returned the “In the Box” text in one 2,152-character response. All 48 existing chunk passages verified against the saved version. The PDF kept its original SHA-256 digest.

## Phase 5d, step 2, 2026-12-12

Workspace and Retrieval Lab agentic runs close retrieval when ten tool calls have executed, the admitted evidence reaches the existing token cap, or the next result would exceed it. On exhaustion, the selected model receives one tool-free completion with the question, conversation context and exact admitted evidence from the current turn. Citation validation applies to the final answer. Empty, unverifiable or timed-out final output produces an evidence-gap answer in the question's language.

**Decisions made.** Reserve 20% of the existing 120-second run deadline for finalization once a run requests retrieval. Direct conversational responses can use the full deadline. Preserve the stop reason and evidence count in the saved workspace trace. Continue to report genuine provider errors.

**Verification.** `uv run --locked python -m unittest discover -s tests` exited 0 with 76 passing tests. A sequential loop and a 12-request parallel batch each executed exactly ten tools and one tool-free final model call. Exact and overflowing evidence limits, an empty-evidence final call, a slow retrieval, a slow final response and the Lab path were exercised. The next turn's first request omitted the previous raw tool text. Existing history and provider-error checks passed.

## Phase 5d, live replay and illustration handling, 2026-12-12

Playwright submitted the original question in a fresh conversation with GLM. Run `1e40d958-5c6d-4bae-9824-be93513426f4` used ten tools and 5,210 evidence tokens. Its ninth and final model call had tools disabled and received all six admitted evidence-bearing results. It returned a Chinese answer with four verified citations in 40.6 seconds. The answer referred the user to the original illustration for unverified names and quantities. There were no oversized read errors, but the model still tried repeated expansions and direct reads.

To make the cause of the evidence gap visible earlier, ingestion now keeps Docling's small figure-location comment. Direct reads identify an omitted illustration at its position in the returned passage. The notice is separate from quotable source text. Legacy files derive the same location from the existing embedded image. The expand tool's description also gives a valid example evidence label.

## Phase 5d, step 3, 2026-12-12

State: done on the main checkout and the provisioned Document-centric workspace.

| Check | Observed result |
| --- | --- |
| Actual Docling reparse of the original guide with the pinned local models | Eight page markers, 53 figure-location comments and 24,047 characters of readable Markdown. The “In the Box” passage included the shipping note. The parsed output contained no embedded image data and the PDF hash stayed the same. The reparse used memory and did not overwrite the existing version. |
| Playwright replay after adding the illustration notice | GLM answered “matrice 400 物品清单” in 22.345 seconds in run `467badc7-f6f3-41a7-a633-5203bb2e31c1`. Seven model calls, six tools, 4,709 evidence tokens and five verified citations. The read contained a figure notice. The answer stated that complete names and quantities could not be verified from text. There was no oversized read or budget error. |
| Trace and conversation follow-up | During the guide run, subsequent model requests included the earlier raw tool results. The follow-up `74d4b6d5-07af-475e-81fa-04c0db53521a` received the user and assistant history, with zero raw tool messages or prior evidence passages in the request. It answered in one model call with zero retrieval calls. |
| Browser navigation | The cited section opened at its Markdown anchor, the eight-page original rendered, and the Markdown viewer showed the guide with zero data-URI images. |
| `uv run --locked python -m unittest discover -s tests` and `pnpm --dir frontend lint` | Both exited 0. All 76 tests passed. |

The first live replay exercised budget exhaustion directly. The second finished before the limit. Tool choices and counts are observations of those runs.

## Technical Sales Copilot interface and repository check, 2026-12-15

The Sales Workspace presents industrial presales questions alongside product documents and versioned evidence. The English and Chinese interfaces use the same four editable starter questions for specifications, model comparisons, operating limits and document revisions. Choosing a question fills the composer for editing.

| Check | Observed result |
| --- | --- |
| Playwright, production frontend and local test library | Opened the saved Matrice 400 range conversation and its source in Document Viewer. The citation opened at `matrice-400/specs · v1` with the transmission heading and both regulatory ranges. Semantic, keyword and hybrid search each returned three chunks for the same version-scoped query. The three README screenshots came from this session. |
| Playwright, language and fresh-install states | Checked both languages, suggestion editing, navigation, reload and a 390-pixel viewport. A separate empty-library fixture with chat unconfigured displayed generic suggestions and a disabled composer. Changing language refreshes the route cache so prefetched pages use the selected browser title. |
| Repository data | Checked tracked files and ignore rules for local sources, parsed files, SQLite, Qdrant storage, model caches, results, traces, logs and private settings. The tracked environment template has empty values. The HTML specification fixture is synthetic and the trace fixture generates mock events. |

## Document-centric GLM retest, 2026-12-16

The Document-centric Agent at `4ab8fb5` ran the [original ten questions](../eval/compare.py) once with `z-ai/glm-5.3-flash`. The three v1 source files and Markdown bodies matched the original benchmark hashes. The run used a temporary SQLite copy, scoped retrieval to the same 86 indexed chunks, and warmed hybrid search before timing. Q1–Q9 each used a fresh conversation. Q10 used one new conversation for both turns. All 19 model calls had matching requested and returned model IDs, token counts and OpenRouter charge records.

| Cases | Answers delivered | Model calls | Tool calls | Input / output tokens | Verified citations | Cost (USD) | Total / median latency (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Q1–Q9 | 9/9 | 15 | 7 | 25,206 / 3,447 | 10 | 0.00404591 | 52.12 / 5.48 |
| Q10, two turns | 2/2 | 4 | 2 | 7,061 / 361 | 4 | 0.00041061 | 10.22 / 5.11 |
| All turns | 11/11 | 19 | 9 | 32,267 / 3,808 | 14 | 0.00445652 | 62.33 / 5.48 |

The project author reviewed all 11 delivered answers and judged them correct. All 14 cited quotations matched the corresponding source Markdown verbatim. Q5 covered all eight transmission parameter groups, Q6 answered in English, and Q9 listed the three document titles in 3.334 seconds with one model call and zero tools. Q10 retrieved the 59-minute flight time and test conditions for each model in its respective turn.

Every measured turn finished within budget. The [separate packing-list replay](#phase-5d-live-replay-and-illustration-handling-2026-12-12) exercised tool-free finalization at the ten-call limit. All 15 Agent regression tests passed during the retest. Comparing this single pass with the [original DeepSeek benchmark](#phase-4d-step-7-measured-comparison-2026-12-11) includes both model and implementation changes.

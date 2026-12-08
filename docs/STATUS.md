# Status

Phase 0 is blocked at reader verification. The Python dependency lock and pinned Qdrant server are verified. Later phases are pending.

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

## Phase 0 verification results

| Brief item | Result |
| --- | --- |
| 1. Pins | Python lock and installation succeeded, and the pinned Qdrant server responded. Qwen model loading and the client check are pending. |
| 2. Web reader | Blocked. Browser baseline has 167 Matrice 4 Series rows and 149 Dock 2 rows. All three readers emitted zero Markdown table rows. |
| 3. PDF to Markdown | Blocked. All four page markers are reproducible. Both cross-page issue tables were exported as page-local fragments. |
| 4. Qdrant hybrid search | Pending. The locked spike environment is available. The disposable server can be restarted with the recorded command. |
| 5. Node relationships | Pending. The locked LlamaIndex environment is available. |
| 6. Tokenizer | Pending. The candidate snapshot exists locally. The Qwen3 tokenizer and splitter have yet to be exercised together. |
| 7. Embedding | Pending. The existing cache was measured. Model load, normalization and retrieval rank remain unverified. |
| 8. OpenRouter tool calling | Pending. Both required settings are present in `.env`. No API request was made. |
| 9. CopilotKit, AG-UI and LlamaIndex | Pending. The local Node and pnpm versions were observed. The integration and endpoint still need a live check. |
| 10. Markdown sections | Pending. The fixture probe still needs to run. |

Needs owner: Decisions on the web and PDF table formats above.

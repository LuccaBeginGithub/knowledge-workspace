# Tech stack

Use LlamaIndex components and integrations wherever they exist. Do not write a general RAG algorithm, agent loop, vector store wrapper or fusion algorithm.

| Module | Choice |
| --- | --- |
| Frontend | Next.js, React, TypeScript, Tailwind CSS, shadcn/ui, pnpm |
| Copilot UI and protocol | CopilotKit, AG-UI |
| Backend | FastAPI, Python (uv) |
| RAG and agent | LlamaIndex, `FunctionAgent` |
| LLM | OpenRouter through `llama_index.llms.openrouter`; `OPENROUTER_API_KEY` and `MODEL_NAME` from `.env` |
| Parsing | LlamaIndex `DoclingReader` for PDF, DOCX, PPTX and XLSX. `BeautifulSoupWebReader` snapshot adapter with the verified DJI spec extractor for HTML. `SimpleDirectoryReader` for Markdown and TXT. |
| Markdown structure | `markdown-it-py` |
| Chunking | `MarkdownNodeParser`, then `SentenceSplitter` with the Qwen3 tokenizer |
| Dense embedding | `Qwen/Qwen3-Embedding-0.6B` via `HuggingFaceEmbedding`, 1024 dims, normalized |
| Sparse encoding | Qdrant BM25 through `QdrantVectorStore(enable_hybrid=True)` with versioned Chinese bigram and dotted-firmware normalization |
| Vector database | Qdrant server in Docker Compose |
| Application database | SQLite |
| Files | Local filesystem under `data/` |
| Observability | Langfuse (optional) |
| Tests | `unittest`; Playwright MCP for browser checks |

## Pins

Candidate pins carried over from the pilot. Phase 0 confirms each resolves, then replaces this table with the resolved versions. If a pin does not resolve, stop and report.

| Item | Candidate | Resolved |
| --- | --- | --- |
| CPython | 3.12.16 | 3.12.16 |
| uv | 0.13.8 | 0.13.8 |
| Qdrant image | `qdrant/qdrant:v1.20.3` | `qdrant/qdrant:v1.20.3` |
| Docling | `docling==2.156.0` | `docling==2.156.0` |
| Embedding model revision | `f57bff507cba2367b3afbfbc9847736d3f2479cb` | `f57bff507cba2367b3afbfbc9847736d3f2479cb` |
| LlamaIndex packages | | core 0.14.26, readers-docling 0.6.0, readers-web 0.8.0, vector-stores-qdrant 0.11.0, embeddings-huggingface 0.9.0, llms-openrouter 0.7.0 |
| Retrieval and Markdown dependencies | | qdrant-client 1.20.0, FastEmbed 0.9.1, markdown-it-py 4.3.0, sentence-transformers 6.3.0 |
| Python AG-UI and HTTP | | llama-index-protocols-ag-ui 0.7.0, ag-ui-protocol 1.0.0, FastAPI 0.165.2, uvicorn 0.56.0 |
| File upload and plain file reading | | python-multipart 0.0.34, llama-index-readers-file 0.8.0 |
| CopilotKit and AG-UI client | | CopilotKit runtime and react-core 1.91.0, AG-UI client/core 1.0.5, LlamaIndex bridge 0.3.0, Zod 3.25.76 |
| Node and pnpm | | Node v22.14.0, pnpm 10.6.4 |
| Next.js and React | | Next.js 16.5.1, React 19.3.1, TypeScript 6.0.3 |

## Commands

Create these in Phase 1 and keep them working. Fix this list if a command turns out wrong.

```bash
uv sync --locked
docker compose up -d qdrant
uv run --locked uvicorn backend.main:app --reload
uv run --locked python -m unittest discover -s tests
cd frontend && pnpm install --frozen-lockfile && pnpm dev
```

## Configuration

`config.yaml` holds application parameters. `.env` holds secrets (`OPENROUTER_API_KEY`, `MODEL_NAME`, `QDRANT_URL`, `LANGFUSE_*`). `.env.example` keeps them blank. Only `backend/config.py` reads either file. Both `.env` and `data/` stay out of version control.

Set `WORKSPACE_BACKEND_URL` in the Next.js server environment to change the FastAPI address. It defaults to `http://127.0.0.1:8000`. The browser uses same-origin workspace and Copilot routes. PDF pages are rendered on demand with the PDFium binding already used by Docling.

## Sparse index compatibility

`qdrant.sparse_preprocessing` selects `han_bigrams_dotted_firmware` version 1. Both BM25 callbacks use the shared preprocessor in `backend/retrieval/sparse.py`. It emits overlapping Han bigrams and replaces the dots in recognized firmware identifiers with underscores before BM25 tokenization. Dense embedding and the sparse callback receive the same contextualized chunk with inline image data omitted. BM25 normalization applies only within the sparse encoder.

`index_configs.sparse_preprocessing` records the policy used to build each collection. Sparse queries must select that stored policy for the target index. When the configured policy differs from the active index, startup queues a rebuild from stored Markdown. A new policy version needs an encoder implementation and regression fixtures. The rebuild uses a separate physical collection and publishes the `dji_production` alias after validation. A failed rebuild retains the current index.

The agent snapshots the active physical collection and authorized document versions at run start. Semantic and keyword modes query their named vectors directly. Hybrid mode uses dense and sparse prefetches with native Qdrant RRF. [Qdrant native RRF](https://qdrant.tech/documentation/tutorials-and-examples/cloud-inference-hybrid-search/#run-hybrid-search)

## Reader limits

Docling exports pictures as short Markdown comments. The shared cleaner also handles data-URI images from HTML and Markdown uploads. It locates illustrations for the reader and excludes their bytes from the index. For older files it maps the cleaned text to the stored source offsets and section anchors.

The guarded URL client fetches static HTTP(S) bytes with destination checks on every redirect. The reader extracts content from the saved response without executing JavaScript. Empty HTML shells and detected challenge pages fail with a readable reason. A page that exposes some text in its initial HTML may yield only that text. Browser fallback is deferred and `parsing.browser_fallback` is set to `false`.

Docling 2.156.0 selects RapidOCR 3.10.1 with the PP-OCRv6 small recognizer on ONNX Runtime. `ocr_languages: [zh, en]` selects the `ch` route because it recognized Simplified Chinese and English together on the same line in an image-only PDF. Other multi-language lists fail explicitly. The scan also reproduced an extra digit in a percentage, so the result verifies script coverage and leaves transcription accuracy as a limitation. [RapidOCR model list](https://github.com/RapidAI/RapidOCRDocs/blob/main/docs/model_list.md)

## Downloads and cost

Qwen3-Embedding-0.6B is about 1.2 GB. Docling layout and table models add a few hundred MB. State the expected size in `docs/STATUS.md` before a first download, and record actual cache sizes afterwards. Do not call paid APIs in loops.

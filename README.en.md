# Knowledge Workspace

[Project home](./README.md) · [简体中文](./README.zh-CN.md) · [Architecture](#architecture) · [Run locally](#run-locally)

Knowledge Workspace is a single-user knowledge base for manuals, web pages and notes. Ask Copilot a question, then open a citation to check the passage in the document version it used. To see how that passage was found, run the same query in the Retrieval Lab.

## From sources to answers

![The workspace lists imported sources on the left, displays the Matrice 400 Quick Start Guide packing list in the center, and shows a saved conversation in Chinese on the right](./docs/images/workspace.png)

The packing list in this guide uses illustrations to identify the items. With the original PDF beside the conversation, you can check those illustrations when the extracted text alone cannot identify every item.

- **Manage sources.** Import PDF, DOCX, PPTX, XLSX, Markdown and TXT files, or supply a URL for a static web page or PDF. The source list shows the original filename or URL and upload date. Upload Progress tracks each import. Duplicate content is detected, and updated documents can retain earlier versions.
- **Read documents.** Switch between the original, the parsed Markdown with its outline, and the indexed chunks. The original PDF preserves the illustrations. The index retains readable text, captions, tables and source locations.
- **Ask Copilot.** Use the conversation dropdown to reopen a chat or **New Chat** to start one. Choose a model for each turn, then open **Agent activity** to inspect the model used, tool calls and retrieved evidence. The browser remembers your choice of English or Simplified Chinese. Documents and messages stay in their original language.

### Check a citation

Opening the transmission-range citation shows the document `matrice-400/specs · v1`, its heading path and the full chunk. The passage gives both the test conditions and the regional limits. With no interference or obstructions, it lists 40 km for FCC and 20 km for CE/SRRC/MIC. The citation card and Chunk Viewer display the same stored text. If an older chunk has been replaced, its citation can still show the saved, validated quotation.

<img src="./docs/images/citation.png" width="540" alt="Citation card with the document version, heading path and transmission distances for each regional standard">

### Reproduce a search

In the Retrieval Lab, select `matrice-400/specs · v1`, enter the source heading `最大信号有效距离（无干扰、无遮挡）`, choose Hybrid and set **Top-k** to 3. This search returned three chunks. The transmission passage shown above ranked first. Switch to keyword or semantic search to compare the rankings, latency and context tokens. The lab also lets you preview chunking settings and build experimental indexes.

<details>
<summary>View the search settings and first result</summary>

![Retrieval Lab scoped to the specifications document, with a hybrid search ranking the FCC and CE transmission distances first](./docs/images/retrieval-lab.png)

</details>

## Architecture

| Stage | Implementation |
| --- | --- |
| Workspace | Next.js and React render the sources, reader and conversation panes. Workspace actions reach FastAPI over REST. CopilotKit receives streamed answers and tool events over AG-UI. |
| Ingestion and storage | A background worker saves originals and parses them to Markdown. Docling handles PDFs and Office files, with RapidOCR for scanned text. Originals and Markdown live in `data/original/` and `data/parsed/`. SQLite stores document versions, jobs, conversations and run records in `data/app.db`. |
| Indexing and retrieval | The indexer splits Markdown by heading and sentence, keeping the document title, heading path and body together. It removes embedded image data before indexing. Qdrant stores Qwen3 dense vectors and BM25 sparse vectors. Hybrid search combines their rankings with reciprocal rank fusion (RRF). |
| Answers and citations | A LlamaIndex FunctionAgent calls a model through OpenRouter. It can search active document versions, inspect an outline, read a section or document, and expand neighboring chunks. The backend checks each quoted passage against evidence from that turn and records its version and source location. |

Each question has its own tool-call, evidence-token and time budgets. When retrieval reaches a limit, Copilot uses the evidence gathered so far to answer or explain what it could not verify. See the [application configuration](./config.yaml) for model choices, retrieval defaults and budgets, and the [tech stack](./TECH_STACK.md) for dependency versions.

## Run locally

**If this machine already has the Matrice 400 library**, open the [existing workspace](http://127.0.0.1:3015/workspace). It uses its own data directory and index. For a fresh installation, follow the steps below to start a workspace on port 3000.

### Fresh installation

Install Python 3.12.16, uv 0.13.8, Node.js 22.14.0, pnpm 10.6.4 and Docker with Compose. Run the following commands from the repository root.

```sh
uv sync --locked
pnpm --dir frontend install --frozen-lockfile
test -f .env || cp .env.example .env
```

To enable chat, set `OPENROUTER_API_KEY` and a tool-capable `MODEL_NAME` in the root `.env`. With these fields empty, you can still import, read and search documents. First-time indexing downloads the Qwen3 embedding model (about 1.2 GB). Parsing PDFs or Office files may also download Docling and OCR models.

Start Qdrant and the API in the first terminal.

```sh
docker compose up -d qdrant
uv run --locked uvicorn backend.main:app --reload
```

Start the frontend in a second terminal.

```sh
WORKSPACE_BACKEND_URL=http://127.0.0.1:8000 pnpm --dir frontend dev
```

Open the [local workspace](http://127.0.0.1:3000/workspace), import a file and wait for its job to finish. You can then inspect its chunks or ask a question. The API also exposes a [health check](http://127.0.0.1:8000/health) and [interactive documentation](http://127.0.0.1:8000/docs).

<details>
<summary>Restart the existing local Matrice 400 library</summary>

This installation uses the files, SQLite database and Qdrant storage in the adjacent worktree under `../knowledge-workspace-4d/data-4d/`. If its services have stopped, run each block in a separate terminal, starting each one in the main repository root.

**1. Qdrant** (HTTP port 16333)

```sh
cd ../knowledge-workspace-4d/data-4d/qdrant-service
QDRANT__SERVICE__HOST=127.0.0.1 QDRANT__SERVICE__HTTP_PORT=16333 \
QDRANT__SERVICE__GRPC_PORT=16334 QDRANT__TELEMETRY_DISABLED=true ./qdrant
```

**2. FastAPI** (port 8015, using the existing model cache and the main checkout’s chat settings)

```sh
cd ../knowledge-workspace-4d
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 \
HF_HUB_OFFLINE=1 FASTEMBED_CACHE_PATH="$HOME/.cache/fastembed" \
UV_PROJECT_ENVIRONMENT=../knowledge-workspace/.venv \
EVAL_ARM=document EVAL_DATA_DIR=data-4d EVAL_DB=data-4d/app.db \
EVAL_COLLECTION=test_4d_document EVAL_PORT=8015 EVAL_SETTINGS_ROOT=../knowledge-workspace \
EVAL_QDRANT_URL=http://127.0.0.1:16333 uv run --locked python eval/server.py
```

**3. Frontend** (port 3015, using the main checkout’s frontend build)

Run `pnpm --dir frontend build` before the first `start`.

```sh
WORKSPACE_BACKEND_URL=http://127.0.0.1:8015 pnpm --dir frontend start -p 3015
```

</details>

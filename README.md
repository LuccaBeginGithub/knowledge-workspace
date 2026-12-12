# Knowledge Workspace

## Try the Document-centric workspace

The current project on `master` includes the Document-centric implementation.
Open [the local Document-centric workspace](http://127.0.0.1:3015/workspace).
Use **Model** beside **Send** to choose DeepSeek or GLM for the next message.
You can switch during a conversation. The browser remembers your choice.
Each reply's **Agent activity** shows the model selected for that turn.
The OpenRouter default comes from `MODEL_NAME`; additional choices come
from `agent.workspace_models` in `config.yaml`.

Use the language selector in the navigation bar to choose English or 简体中文.
The selection persists across pages and reloads. Sources lists the documents first,
with the original URL or filename and recorded upload date. Collapse **Current Sources**
to bring **Upload Sources** and **Upload Progress** into view.

Select a conversation by title to reopen it, or choose **New Chat** to start another.
Enter sends a message after IME composition finishes. Shift + Enter inserts a newline.
Open a chunk citation to see its document title, version and the full stored chunk.
If an older index has been replaced and its chunk is unavailable, the card shows
the saved, validated quotation.

Open **Original** to see a PDF's illustrations. The parsed Markdown keeps captions,
descriptive alt text, tables and text extracted by OCR. Ingestion removes embedded
image data before indexing and section processing. Search, outlines and direct
reads use this readable text. Older versions use a cleaned view over the stored
Markdown so their existing chunk citations, page ranges and section anchors still work.
For indexes built before image filtering, rebuild the index to update search results.

Each question can use up to 10 tool calls and 16,000 evidence tokens within 120 seconds.
Once a run uses retrieval, the last 24 seconds are reserved for answering. Reaching
a retrieval limit closes the tools and gives the selected model one final call with
the evidence gathered so far. If the answer cannot be verified, Copilot reports the
gap. Agent traces retain the tool evidence for inspection. The next question receives
the conversation history and starts with its own evidence.

Ask a follow-up to recall an earlier answer. Copilot identifies the
conversation as its source. Ask it to verify the answer against the
documents to get fresh, clickable citations.

The provisioned workspace uses its own SQLite database, source files and
index in `knowledge-workspace-4d/data-4d/`. To restart it, run each
command in a separate terminal from the `knowledge-workspace-4d` worktree. The backend terminal
needs working OpenRouter connectivity and should bypass the proxy for loopback.
The provisioned preview already has its model files. Its offline Hub setting
loads them from disk. A fresh installation needs to populate its model cache first.

```sh
(cd data-4d/qdrant-service && QDRANT__SERVICE__HOST=127.0.0.1 QDRANT__SERVICE__HTTP_PORT=16333 QDRANT__SERVICE__GRPC_PORT=16334 QDRANT__TELEMETRY_DISABLED=true ./qdrant)

HF_HUB_OFFLINE=1 FASTEMBED_CACHE_PATH="$HOME/.cache/fastembed" EVAL_ARM=document EVAL_DATA_DIR=data-4d EVAL_DB=data-4d/app.db EVAL_COLLECTION=test_4d_document EVAL_PORT=8015 EVAL_SETTINGS_ROOT=../knowledge-workspace EVAL_QDRANT_URL=http://127.0.0.1:16333 uv run --locked python eval/server.py

WORKSPACE_BACKEND_URL=http://127.0.0.1:8015 pnpm --dir frontend start -p 3015
```

## Development setup

Use Python 3.12.16, uv 0.13.8, Node.js 22.14.0 and pnpm 10.6.4.

```sh
uv sync --locked
pnpm --dir frontend install --frozen-lockfile
git config core.hooksPath .githooks
docker compose up -d qdrant
uv run --locked uvicorn backend.main:app --reload
```

In a second terminal, run `pnpm --dir frontend dev` and open
[the local workspace](http://127.0.0.1:3000/workspace).

Create a local `.env` from `.env.example` if you want to enable chat. Set
`OPENROUTER_API_KEY` and `MODEL_NAME` to a tool-capable model. Blank chat
settings leave the workspace available. Blank `QDRANT_URL` uses the Compose
service on loopback. Optional Langfuse tracing uses
`uv sync --locked --extra observability` and the three `LANGFUSE_*` settings.

Run `uv run --locked python -m unittest discover -s tests` for the offline
test suite and `pnpm --dir frontend build` for a production frontend build.

Use [the local API docs](http://127.0.0.1:8000/docs) to upload a file or submit a URL,
then look up the returned job ID. Upload a changed file through the document's
versions route with an explicit version and confirmation.

Copilot searches the active versions by default. To explicitly include history
in a run, open `/workspace?historyVersionId=<version_id>` and ask your question.
Repeat the parameter for additional versions.

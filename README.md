# Knowledge Workspace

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

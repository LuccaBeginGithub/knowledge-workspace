# Knowledge Workspace

[简体中文](./README.zh-CN.md) · [Project home](./README.md) · [Development status](./docs/STATUS.md)

## Overview

Knowledge Workspace is a single-user retrieval-augmented generation (RAG) application for technical documents. It keeps the source, reader and conversation side by side so a reader can check an answer against the document version that supports it. In the Matrice 400 example below, the packing list identifies items through illustrations. Copilot can cite the shipping note and point the reader to the original PDF for item names and quantities the extracted text cannot establish.

![The Matrice 400 packing-list illustration beside the library and a conversation about what is in the box](./docs/images/workspace.png)

## Key Features

- **Versioned source library.** Import PDF, DOCX, PPTX, XLSX, Markdown, TXT or a static web page or PDF URL. Track import progress, detect duplicates and keep earlier versions alongside the active one.
- **Document reader and Copilot.** Inspect original PDF pages, Markdown outlines and indexed chunks. Open a citation to see the complete passage with its heading and version. Saved conversations, per-turn model selection, tool traces and a Chinese/English interface support review.
- **Retrieval Lab.** Preview chunking, build an experimental index for selected versions, and compare keyword, semantic or hybrid results by rank, latency and context tokens. Each experiment gets a separate Qdrant collection and reuses the same originals, Markdown and SQLite database. The workspace continues to use the active production index.

The citation below keeps the test conditions with the numbers. In `matrice-400/specs · v1`, the unobstructed, interference-free transmission range is 40 km under FCC and 20 km under CE/SRRC/MIC.

<img src="./docs/images/citation.png" width="540" alt="Citation showing the Matrice 400 specifications version, transmission heading, test conditions and regional range limits">

## Architecture & Design Decisions

Next.js and React call FastAPI over REST. CopilotKit streams agent events over AG-UI. A background worker saves originals and produces canonical Markdown, using Docling for PDF and Office files and RapidOCR for scanned PDF text. SQLite tracks documents, versions, jobs, conversations and traces. Qdrant holds the derived chunk index. A LlamaIndex FunctionAgent uses OpenRouter for generation. [Tech stack](./TECH_STACK.md)

1. **Document-centric retrieval.** The earlier design required product registration and product/document lookups. In one import, an unregistered product ID blocked a valid source until the product was registered. The current agent receives the active document titles up front. Five tools accept readable titles, heading paths or evidence labels. Each indexed chunk carries its document title, heading path and body, so the model can identify its source on the first search. In the measured inventory question it listed all three documents with zero tool calls.
2. **Hybrid retrieval.** Dense search uses Qwen3 embeddings for meaning across wording and languages. The initial BM25 fixture missed `充电` and also retrieved a neighboring firmware version for `V13.01.00.10`. The sparse encoder now applies overlapping Chinese character bigrams and normalizes that identifier to `V13_01_00_10` in documents and queries. Hybrid search merges dense and sparse rankings using Qdrant’s reciprocal rank fusion (RRF). The Lab can query either branch alone. [Query implementation](./backend/retrieval/search.py)
3. **Agentic retrieval.** A chunk search can answer a single specification question. For a whole parameter group, the agent can take a heading path from search or `outline` and use `read_section` to read it in source order. When a hit ends mid-passage, `expand` uses its evidence label to fetch neighboring chunks from the same version. An explicit whole-document request can use the paginated `read_document`. [Document tools](./backend/agent/tools.py)
4. **Retrieval budget control.** Early runs could exhaust their budget after collecting evidence and deliver no answer. Retrieval now closes after 10 tool calls, at 16,000 admitted evidence tokens, or before accepting a result that would exceed that cap. Once retrieval starts, the last 24 seconds of the 120-second deadline are reserved for answering. On exhaustion the model gets one tool-free call with the admitted evidence. If it cannot produce a verifiable answer, the application reports the evidence gap. [Run workflow](./backend/agent/workflow.py)
5. **Version-aware retrieval.** At run start a snapshot captures the physical collection, eligible document versions and active version pointers. Workspace search uses those active versions. The backend recovers anchored passages from that version’s Markdown and checks quotations against evidence from the current turn. Verified citations carry the version and available source spans. Applying an experiment’s settings rebuilds all ready and archived versions in a separate production collection. Validation precedes the production alias switch, and a failed publication can restore the previous target. [Run scope](./backend/retrieval/scope.py) · [Citation validation](./backend/agent/citations.py) · [Index publication](./backend/ingestion/pipeline.py)

## Evaluation & Optimization

The December 11, 2026 comparison used three official DJI pages with matching source bytes and Markdown bodies. Fixed Top-5 did one hybrid retrieval and one tool-free completion per question, using the Document-centric index. Both agents used `deepseek/deepseek-v4.1-flash-1017` with the same budgets. Q1–Q9 each began a fresh conversation. Q10 tested a two-turn follow-up for the agents only. [Corpus](./eval/corpus.toml) · [Recorded comparison and per-question outcomes](./docs/STATUS.md#phase-4d-step-7-measured-comparison-2026-12-11)

| Cases | Method | Answers delivered | Tool calls | Model calls | Input / output tokens | Known cost (USD) | Total / median latency (s) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Q1–Q9 | Fixed Top-5 | 9/9 | 0 | 9 | 7,790 / 3,046 | 0.00186988 | 22.49 / 2.74 |
| Q1–Q9 | Original Agent | 6/9 | 35 | 31 | 156,689 / 5,705 | 0.01494455 | 73.39 / 7.43 |
| Q1–Q9 | Document-centric Agent | 8/9 | 20 | 20 | 43,435 / 4,088 | 0.00417250 | 34.45 / 3.23 |
| Q10 | Original Agent | 2/2 | 9 | 8 | 34,880 / 1,472 | 0.00313024 | 18.00 / 9.00 |
| Q10 | Document-centric Agent | 2/2 | 2 | 4 | 7,359 / 450 | 0.00047764 | 6.21 / 3.10 |

On Q1–Q9 the Document-centric Agent used 11 fewer model calls and 15 fewer tool calls than the Original Agent. Recorded input tokens fell 72.3%, known cost fell 72.1%, and total latency fell from 73.39 to 34.45 seconds. The totals include failed turns. Latency includes the HTTP request, response handling and retrieval of the run record. The provider returned usage and cost for 30 of the Original Agent’s 31 calls in this group and for every other measured call.

**What the comparison establishes.** “Delivered” counts turns that produced an answer. For the full transmission section, Fixed Top-5 delivered a partial answer, while both agents read the section and returned all eight parameter groups. The Document-centric Agent answered one English question in Chinese and hit the tool limit on Q9. Each eligible case ran once, formal answer grades were pending, and the prompt, tools, product handling and chunk inputs changed together. The sample cannot establish accuracy, a general speedup or the contribution of any one change.

| Engineering check | Observed result |
| --- | --- |
| Image-heavy PDF | 53 Base64-encoded images in an eight-page guide produced **1,891 chunks**. Removing image bytes before tokenization while retaining text, captions and source locations reduced this to **48**. All 48 citations validated against the original Markdown, including ten table chunks with separate header and row spans. The PDF and canonical Markdown hashes matched before and after. [Image indexing audit](./docs/STATUS.md#document-centric-image-indexing-2026-12-12) |
| Sparse retrieval and index recovery | Reopening a six-version fixture with a legacy BM25 policy triggered an isolated rebuild. The rebuilt index recovered the missing Chinese match and returned only the intended firmware file for the exact version query. All 12 source and Markdown hashes matched. A separate forced publication failure verified alias rollback and retry. [Rebuild record](./docs/STATUS.md#phase-2-final-acceptance-matrix) · [Publication checks](./docs/STATUS.md#phase-5-step-3-2026-12-10) |
| Finishing at the tool limit | In a later live replay, GLM reached ten tool calls, used the reserved final call, and delivered four verified citations in 40.6 seconds. It identified the packing-list details that required the illustration. This replay followed the benchmark and is separate from its totals. [Replay record](./docs/STATUS.md#phase-5d-live-replay-and-illustration-handling-2026-12-12) |

<details>
<summary>Real Retrieval Lab result for the Matrice 400 range query</summary>

In a browser check on the same version, each mode ranked the transmission passage first. Switching from semantic to keyword search and submitting again swapped the second and third results.

![Hybrid search scoped to the Matrice 400 specifications, with the transmission passage ranked first](./docs/images/retrieval-lab.png)

</details>

## Quick Start

Use Python 3.12.16, uv 0.13.8, Node.js 22.14.0, pnpm 10.6.4 and Docker with Compose. From the repository root, install the dependencies and start Qdrant.

```sh
uv sync --locked
pnpm --dir frontend install --frozen-lockfile
test -f .env || cp .env.example .env
docker compose up -d qdrant
```

For chat, set `OPENROUTER_API_KEY` and a tool-capable `MODEL_NAME` in the root `.env`. Import, reading and retrieval also work with these fields empty. Start the API and frontend in separate terminals from the repository root.

```sh
uv run --locked uvicorn backend.main:app --reload
```

```sh
pnpm --dir frontend dev
```

Open the [workspace](http://127.0.0.1:3000/workspace) and import a document. First-time indexing downloads the embedding model (about 1.2 GB). For the existing Matrice 400 installation, see the [local workspace runbook](./docs/local-workspace.md).

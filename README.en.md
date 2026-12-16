# Technical Sales Copilot — AI Technical Presales Assistant for Industrial Products

[简体中文](./README.md) · [Development status](./docs/STATUS.md)

## Overview

Customers buying industrial products often ask about specifications, differences between models, operating conditions and technical limits. With information spread across manuals, many similar models to choose from and documents under revision, sales staff spend time searching for answers or checking the same details with R&D. Customers wait longer for answers, and engineers spend more time responding to repeat questions.

The project grew out of firsthand experience working at an industrial products company. It uses agentic retrieval-augmented generation (Agentic RAG) to bring a product knowledge base, technical Q&A and source verification into one presales workspace.

**Business goals**

- **Respond to customers faster.** Look up specifications and technical limits with a question in plain language.
- **Reduce repeat questions to R&D.** Give sales staff direct access to technical information they can verify in the documentation.
- **Support product selection.** Compare models, specifications and the conditions under which each product can be used.
- **Reduce the risk of incorrect answers.** Use versioned documents and verifiable citations to avoid relying on outdated information or confusing one model’s specifications with another’s.

Development and testing used DJI’s publicly available technical documentation for industrial drones and docking stations. These documents present retrieval challenges such as Chinese and English technical terms, complex tables, similar model names and firmware version numbers.

This independently developed, single-user prototype has yet to be deployed in an enterprise setting. The test knowledge base is used only for local validation and is excluded from the repository.

![Technical presales consultation workspace](./docs/images/workspace.png)

## Key Features

- **Product Knowledge** imports PDF, DOCX, PPTX, XLSX, Markdown, TXT and static web or PDF URLs. Import Progress tracks jobs. The library detects duplicates and retains earlier versions.
- **Technical Copilot and Document Viewer** put the customer’s question beside original pages, Markdown and indexed passages. Check a parameter and its operating limits, compare models, or inspect revisions in the version list. Agent Activity shows the tools and evidence behind a turn. The interface supports English and Simplified Chinese.
- **Retrieval Lab** previews chunking and compares semantic, keyword and hybrid results by rank, latency and context tokens on selected document versions.

For the unobstructed, interference-free range in `matrice-400/specs · v1`, the citation preserves both regional values with their conditions (40 km under FCC and 20 km under CE/SRRC/MIC).

<img src="./docs/images/citation.png" width="540" alt="Versioned Matrice 400 citation with the transmission heading, regional distances and test conditions">

## Architecture & Design Decisions

The import worker produces canonical Markdown using Docling for PDF and Office documents and RapidOCR for scanned PDF text. The document index can be rebuilt from those files. At query time the frontend uses REST for document views and CopilotKit/AG-UI to stream the agent’s response. [Tech stack](./TECH_STACK.md)

```mermaid
flowchart LR
    UI["Sales Workspace / Next.js"] --> API["FastAPI"]
    API --> W["Import and parse"]
    W --> F["Files: originals and Markdown"]
    W -->|Chunks and vectors| Q[(Qdrant)]
    API -->|Versions, jobs and conversations| S[(SQLite)]
    W --> S
    API -->|Chat and run snapshot| A["LlamaIndex FunctionAgent"]
    A -->|Search / neighbors| Q
    A -->|Outline / read| F
    A -->|Generation| M[OpenRouter]
```

1. **Document-centric retrieval.** An unregistered product ID once blocked an otherwise valid import. Removing the mandatory Product Registry lets a rep add a manual directly. The agent receives active document titles at the start of each turn. Tools accept a title, heading path or evidence label, and each chunk carries its title, heading path and body. A search hit therefore identifies the model’s source without a separate product lookup.
2. **Hybrid retrieval.** Qwen3 dense vectors help match a customer’s wording to the manual. For exact terms, BM25 uses overlapping Chinese character bigrams and normalizes dotted firmware identifiers such as `V13.01.00.10` to `V13_01_00_10` on both documents and queries. Qdrant combines the dense and sparse rankings with reciprocal rank fusion (RRF). [Search implementation](./backend/retrieval/search.py)
3. **Agentic retrieval.** `search` locates a single specification. If the operating conditions continue in the next chunk, `expand` fetches neighbors from the same version. For a complete parameter group, `outline` and `read_section` follow the manual’s heading structure and row order. An explicit request to review a whole manual can use the paginated `read_document`. [Document tools](./backend/agent/tools.py)
4. **Retrieval budget control.** In the first benchmark, Q9 reached ten tool calls and ended before the user received an answer. The agent now closes retrieval at the tool limit, when the evidence reaches 16,000 tokens, or when the next result would exceed that budget. Once retrieval starts, it reserves 24 seconds of the 120-second deadline for a final model call using the evidence collected in that turn. The backend checks the citations and reports insufficient evidence if it cannot verify a quotation. [Run workflow](./backend/agent/workflow.py)
5. **Version-aware retrieval.** Specifications change. Each run snapshots the physical collection, eligible versions and active version pointers. Workspace search uses those active versions. Earlier releases remain available in Document Viewer. The backend recovers anchored passages from the cited version’s Markdown and validates quotations against the current turn’s evidence. [Run scope](./backend/retrieval/scope.py) · [Citation validation](./backend/agent/citations.py)
6. **Isolated index experiments.** A chunk size that suits a spec sheet may split a manual’s tables. The Lab builds a separate Qdrant collection for selected versions, reusing the originals, Markdown and SQLite database. Promoting a recipe rebuilds all ready and archived versions in a new production collection. Validation precedes the alias switch, and a failed publication can restore the previous target. [Index publication](./backend/ingestion/pipeline.py)

## Evaluation & Optimization

The first benchmark compared three methods using `deepseek/deepseek-v4.1-flash-1017`. Both indexes had identical source bytes and Markdown bodies for three official DJI pages, and both agents had the same budgets. Fixed Top-5 used the Document-centric index for one hybrid search and one tool-free completion per question. A later run tested the updated Document-centric Agent with `z-ai/glm-5.3-flash` on the same document versions and ten questions. Q1–Q9 each began a fresh conversation. Q10 tested two turns in one conversation for the agents only. [Corpus](./eval/corpus.toml) · [Original comparison](./docs/STATUS.md#phase-4d-step-7-measured-comparison-2026-12-11) · [GLM retest](./docs/STATUS.md#document-centric-glm-retest-2026-12-16)

| Cases | Method | Answers delivered | Tool calls | Model calls | Input / output tokens | Known cost (USD) | Total / median latency (s) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Q1–Q9 | Fixed Top-5 · DeepSeek | 9/9 | 0 | 9 | 7,790 / 3,046 | 0.00186988 | 22.49 / 2.74 |
| Q1–Q9 | Original Agent · DeepSeek | 6/9 | 35 | 31 | 156,689 / 5,705 | 0.01494455 | 73.39 / 7.43 |
| Q1–Q9 | Document-centric · DeepSeek | 8/9 | 20 | 20 | 43,435 / 4,088 | 0.00417250 | 34.45 / 3.23 |
| Q1–Q9 | Document-centric · GLM | 9/9 | 7 | 15 | 25,206 / 3,447 | 0.00404591 | 52.12 / 5.48 |
| Q10 | Original Agent · DeepSeek | 2/2 | 9 | 8 | 34,880 / 1,472 | 0.00313024 | 18.00 / 9.00 |
| Q10 | Document-centric · DeepSeek | 2/2 | 2 | 4 | 7,359 / 450 | 0.00047764 | 6.21 / 3.10 |
| Q10 | Document-centric · GLM | 2/2 | 2 | 4 | 7,061 / 361 | 0.00041061 | 10.22 / 5.11 |

**Original comparison.** On Q1–Q9 the Document-centric Agent used 11 fewer model calls and 15 fewer tool calls than the Original Agent. Recorded input tokens fell 72.3% and known cost fell 72.1%. On Q5, both agents read all eight transmission parameter groups. Fixed Top-5 omitted the range and download-rate groups. The table includes failed turns and measures elapsed time from the HTTP request through retrieval of the run record. One Original Agent call on Q1 lacked a usage and cost receipt.

**GLM retest.** All 11 turns across the ten questions returned answers. GLM answered the English question (Q6) in English. On Q9 (“What do you know?”), it listed the three documents from the inventory in 3.33 seconds with one model call and zero tool calls. Across all 11 turns, tool calls fell from 22 in the first Document-centric run to 9, model calls fell from 24 to 19, and cost fell 4.2%. Total elapsed time rose from 40.66 to 62.33 seconds.

**Human review.** The project author reviewed all 11 GLM answers and judged each correct. All 14 citations also passed the automated check, and every quotation matched the corresponding Markdown version verbatim. “Answers delivered” counts turns that returned a response. Each case ran once, and both the model and the code changed between the two Document-centric runs. The observations apply to this sample.

| Engineering check | Observed result |
| --- | --- |
| Image-heavy PDF | 53 Base64-encoded images in an eight-page guide produced **1,891 chunks**. Removing image bytes before tokenization while retaining text, captions and source locations reduced this to **48**. All 48 citations validated against the original Markdown, including ten table chunks with separate header and row spans. The PDF and canonical Markdown hashes matched before and after. [Image indexing audit](./docs/STATUS.md#document-centric-image-indexing-2026-12-12) |
| Sparse retrieval and index recovery | Reopening a six-version fixture with a legacy BM25 policy triggered an isolated rebuild. The rebuilt index recovered the missing Chinese match and returned only the intended firmware file for the exact version query. All 12 source and Markdown hashes matched. [Rebuild record](./docs/STATUS.md#phase-2-final-acceptance-matrix) |
| Version isolation and publication | A forced v3 import failure left v2 active and queryable. Citation checks covered lookups of a chunk from the wrong version. An injected publication failure verified alias rollback and retry. [Version checks](./docs/STATUS.md#phase-2-final-acceptance-matrix) · [Citation checks](./docs/STATUS.md#document-centric-workspace-interface-and-citation-storage-2026-12-12) · [Publication checks](./docs/STATUS.md#phase-5-step-3-2026-12-10) |
| Finishing at the tool limit | Every turn in the ten-question GLM retest finished within budget. In a separate replay of the Matrice 400 packing-list question, GLM reached ten tool calls and used the reserved final call. It answered in 40.6 seconds with four verified citations and identified the details that required the illustration. [Replay record](./docs/STATUS.md#phase-5d-live-replay-and-illustration-handling-2026-12-12) |

<details>
<summary>Real Retrieval Lab result for the Matrice 400 range query</summary>

In a browser check on the same version, each mode ranked the transmission passage first. Switching from semantic to keyword search and submitting again swapped the second and third results.

![Sales Copilot Retrieval Lab with hybrid search scoped to the Matrice 400 specifications, with the transmission passage ranked first](./docs/images/retrieval-lab.png)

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

Open [Sales Workspace](http://127.0.0.1:3000/workspace) and add your own industrial product manual or specifications URL. First-time indexing downloads the embedding model (about 1.2 GB). Local test installation details are in the [workspace runbook](./docs/local-workspace.md).

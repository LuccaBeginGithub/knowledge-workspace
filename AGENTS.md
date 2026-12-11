# AGENTS.md

Knowledge Workspace + Agentic RAG: a single-user knowledge base website. Users upload PDF, DOCX and URL sources. The backend parses them to Markdown, indexes chunks in Qdrant (dense and BM25), and a LlamaIndex `FunctionAgent` answers with citations. A Retrieval Lab runs manual chunking and retrieval experiments.

## Read before any work

| File | Purpose |
| --- | --- |
| [SPEC.md](SPEC.md) | One-page overview and decisions that apply to every phase |
| [PROCESS.md](PROCESS.md) | How to work: planning, implementing, stop-and-report, testing, commits |
| [CODE_STANDARDS.md](CODE_STANDARDS.md) | How to write code |
| [TECH_STACK.md](TECH_STACK.md) | Libraries, pins, commands |
| `docs/phases/phase-N-*.md` | The brief for the phase you are asked about. It is self-contained. |
| [docs/STATUS.md](docs/STATUS.md) | Results of earlier phases |
| `docs/plans/phase-N.md` | The checklist you write when asked to plan a phase |

Do not read other phase briefs. For work done in earlier phases, read the code and STATUS.md.

## Precedence

1. The owner's latest instruction.
2. The phase brief.
3. SPEC.md, PROCESS.md and CODE_STANDARDS.md.

If they conflict, or something cannot be done as written, stop and report as PROCESS.md describes. Do not substitute a library, model, parser or source.

## Scope

Work only on the phase you are asked about. Do not start the next phase. Do not build anything the brief lists as not in the phase.

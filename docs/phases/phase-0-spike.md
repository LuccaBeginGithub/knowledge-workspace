# Phase 0: Verification spike

**Goal:** confirm the risky assumptions before the app is built on them. Throwaway scripts in `spikes/`, no app code. The output is a report in `docs/STATUS.md`.

## Context

The app will parse Chinese-first DJI enterprise documents (PDF and web pages with spec tables) to Markdown, chunk them with LlamaIndex, index them in Qdrant with a dense vector and a BM25 sparse vector, and run a LlamaIndex `FunctionAgent` through OpenRouter, with a Next.js CopilotKit front end over AG-UI. Each item below is an assumption that later phases depend on.

## Items to verify

For each item, record the exact calls or settings that worked, or the evidence of failure.

1. **Pins.** `uv lock` resolves LlamaIndex, its Docling, Qdrant, HuggingFace embedding and OpenRouter integrations, FastEmbed, markdown-it-py and sentence-transformers. Record versions and the Qdrant server image tag. Report any candidate pin in `TECH_STACK.md` that does not resolve.
2. **Web reader.** Fetch the Chinese DJI spec page(s) with the candidate LlamaIndex web readers. Report which reader keeps spec tables intact as Markdown, with row counts, and whether JavaScript-rendered content needs the browser reader.
3. **PDF to Markdown.** Run the Docling reader on the Known Issues PDF. Report page count, table rows, heading levels, and whether page markers of the form `<!-- page: N -->` can be inserted reliably. Check that a table spanning two pages stays one table.
4. **Qdrant hybrid search.** On a disposable collection (prefix `test_`), write dense and `Qdrant/bm25` sparse vectors through `QdrantVectorStore(enable_hybrid=True, fastembed_sparse_model="Qdrant/bm25")`. Run semantic, keyword and hybrid queries on a small Chinese and English sample. Report which fusion method is used and whether it is RRF. Report whether Chinese words, `M4T` and `V13.01.00.10` match in keyword mode. If Chinese keyword matching fails, list sparse alternatives and their cost. Report whether a second collection with the same setup can be created.
5. **Node relationships.** Run `MarkdownNodeParser` then `SentenceSplitter` on sample Markdown. Report whether previous and next node links are correct across sections and across split nodes, and whether they would be correct if the final node order were recomputed.
6. **Tokenizer.** Confirm `SentenceSplitter` can count tokens with the Qwen3 tokenizer instead of the default. Report chunk token min, median and max at chunk sizes 256 and 512.
7. **Embedding.** Load `Qwen/Qwen3-Embedding-0.6B` with `HuggingFaceEmbedding`. Report download size, dimension (expected 1024), normalization, device and how the query prompt is applied. For one English question against Chinese chunks with dense search, report the rank of the correct chunk.
8. **OpenRouter tool calling.** One tool call through `OpenRouter(is_function_calling_model=True)` with `MODEL_NAME` from `.env`. Report whether the model supports tool calling and streaming.
9. **CopilotKit, AG-UI and LlamaIndex.** Report the supported integration path and versions, whether streamed tool events work, and the endpoint shape for `POST /agent/run`.
10. **Markdown sections.** Run markdown-it-py on a sample with repeated headings and tables. Report the heading token line ranges, and how a section end (next heading of the same or higher level) can be found.

## Output

A report in `docs/STATUS.md` with one result per item and a list of decisions needed from the owner. Fill the Resolved column of the pins table in `TECH_STACK.md`.

## Stop

Stop after the report. Do not build app code. If an item fails, list options and ask.

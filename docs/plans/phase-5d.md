# Phase 5d — Markdown cleaning and agent budget handling

## Starting point

The Document-centric agent exposes five retrieval tools. Search reads contextualized Qdrant nodes. Expand reads neighboring nodes, or maps a section's Markdown offsets to indexed nodes. Both verify their evidence against the version's Markdown. The outline tool is named `outline`; it and both read tools open the stored Markdown. Docling currently exports embedded images. Only the chunk builder removes their encoded data. In the failing guide, the first image after “In the Box” was 35,784 characters long.

Workspace and Retrieval Lab agentic runs both use the same tool counters. The workspace currently cancels a run with a 422 budget event, and the Lab raises an error. The current tests require that old behavior. Saved conversation history includes user and assistant messages; raw tool results belong to the trace of an individual run.

## Implementation and checks

1. **Canonical text and compatibility**
   - [ ] Generate image-free Markdown before heading extraction, page indexing and chunking. Preserve tables, textual captions, OCR text and page markers. Verify the original file bytes and rendered PDF.
   - [ ] Use the same clean text for outlines, direct reading and indexing. Preserve existing document versions, stored quotations, section links and canonical source offsets. Verify a legacy guide and a newly ingested fixture, including an image between text passages and a continued read.
2. **Finish within existing budgets**
   - [ ] Stop retrieval at the call, evidence or retrieval-time boundary and reserve part of the existing deadline for a final model call with tools disabled. Give it only the question, appropriate conversation context and admitted evidence from this run. Verify citations and provide a localized evidence-gap answer where needed.
   - [ ] Exercise workspace and Lab paths. Test sequential and parallel tool exhaustion, exact and exceeded evidence budgets, empty evidence, deadline handling, and admission of raw evidence within a run without replay across user turns. Keep ordinary provider errors distinguishable.
3. **Verify the provisioned workspace**
   - [ ] Run `uv run --locked python -m unittest discover -s tests` and frontend lint. Open the guide in Playwright, check the cleaned Markdown and original PDF, and ask “matrice 400 物品清单” using the same workspace model as the failed turn. Inspect the actual tool path, evidence tokens, submitted model messages, citations and final response. Record the outcome in STATUS and update the user documentation.

For legacy Markdown, prefer preserving existing immutable source coordinates over rewriting files underneath live production or experiment indexes. No changes to configured budget values, embedding or retrieval models are required. A live model chooses its own tool path, so the budget-exhaustion checks will also use deterministic mocked provider responses.

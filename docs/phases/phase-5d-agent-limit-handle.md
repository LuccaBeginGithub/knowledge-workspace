# Markdown Cleaning and Agent Budget Handling

Implement two focused improvements.

## 1. Clean Markdown during ingestion

First confirm the actual data sources used by all retrieval tools, including search, expand, get_document_outline, read_section and read_document.

Since Markdown is the common textual representation, remove embedded images and Base64 image data during Markdown generation, before chunking and section processing.

- Preserve textual content, tables, OCR-extracted text, captions and page provenance.
- Preserve the original uploaded files.
- Use the same cleaned Markdown for chunk indexing and direct section/document reads.
- Do not implement separate image-filtering logic in every retrieval tool.
- Handle existing documents safely, preserving or rebuilding source offsets, section anchors and index references as necessary.

Verify that the Matrice 400 quick-start guide's "In the Box" section no longer fails because of the oversized embedded image block.

If the requested information exists only inside an image and is unavailable as text, report that limitation rather than repeatedly retrieving unrelated passages.

## 2. Budget-aware finalization

Tool-call and evidence-token limits should stop retrieval, not prevent the agent from answering.

When a retrieval budget is exhausted:

- Disable further retrieval tools.
- Give the model a final opportunity to answer using already available evidence.
- Preserve valid citations.
- Clearly indicate incomplete information when necessary.
- Return a meaningful insufficient-evidence response if nothing can be verified.

Reserve sufficient time for final answer generation within the existing run timeout.

Do not return HTTP 422 merely because the retrieval budget has been exhausted.

Keep the existing budget values unchanged.

## 3. Verification

Reproduce the original question:

"matrice 400 物品清单"

Inspect the actual model trace and verify Markdown readability, tool execution, evidence consumption and final answer behavior.

Add regression tests for tool-call exhaustion and evidence-budget exhaustion.

Confirm that raw tool evidence is retained across LLM calls within the same run but is not automatically replayed across separate user turns.

Do not introduce additional memory systems, agents, retrieval tools or unrelated architectural changes.
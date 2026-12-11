# Phase 4: Knowledge workspace UI

**Goal:** manage sources, inspect every representation of a document, and follow citations.

Use the backend from Phases 1 to 3 and the results in `docs/STATUS.md`. If an endpoint the UI needs is missing, list it in the plan and add it minimally.

## Layout

Workspace page with three areas: Sources Manager (left), Document Viewer (centre), Copilot (right). Separate pages for Settings and a stub for the Retrieval Lab.

## Requirements

1. **Sources Manager.** Drag-and-drop file upload, URL form, product selection (with confirmation when metadata extraction reports a conflict), upload of a new version for an existing document, delete. Prompts for the duplicate cases: identical file skipped, same file under another name, same name with different content (possible new version), v2-looking name (link to existing document), same URL. Poll job status while any job is not terminal. Show the failure reason for failed jobs and a retry button.
2. **Document viewer tabs.**
   - Original: PDF with page navigation and download; HTML snapshot view.
   - Markdown: the parsed document with a heading outline.
   - Chunks: each chunk's text and metadata with previous and next links.
   - Versions: version history with active and archived status and the ability to open an archived version.
3. **Settings.** Product Registry editor (name, aliases, parent) and the production index config (chunk size, overlap, embedding model shown read-only if no alternative is configured). Changing the index config triggers a Reindex after a confirmation that explains it rebuilds the production index from existing Markdown.
4. **Copilot.** Streamed answer, conversation list, new-chat. An Agent Activity panel shows each tool call: tool name, arguments, result summary and duration. Never show model reasoning. Citations render as clickable `[C1]` markers. An invalid citation shows as plain text with a warning and no link. Errors show a safe message with a retry button.
5. **Citation jump.** A PDF citation opens the original at the cited page in the cited version. A section citation opens the Markdown tab scrolled to the section. A citation with neither shows the quoted text and its document and version.
6. **Shared state** sent to the agent as the user navigates: `knowledge_base_id`, `active_document_id`, `active_version_id`, `active_page`, `active_section_id`, `selected_sources`, `selected_text`, `thread_id`. This lets the agent resolve "this page", "this parameter" and "this file".
7. **Frontend tools** the agent can call: `open_document`, `navigate_to_page`, `show_parsed_document`, `navigate_to_section`, `show_chunks`, `show_document_version`.
8. **States.** Every page has empty, loading and error states. The API address is configuration. No secrets reach the browser.

## Not in this phase

Retrieval Lab functionality, authentication, PDF bounding box highlighting, new backend features beyond missing endpoints.

## The plan must prove

- `pnpm build` and `pnpm lint` exit zero.
- Browser walkthrough with the Playwright MCP server: upload a document, watch the status, open Original, Markdown and Chunks.
- Ask a question, click a citation, and land on the right PDF page and the right Markdown section.
- Open an archived version through `show_document_version`.
- A failed URL shows its reason. A duplicate upload shows the duplicate prompt.
- With the viewer on page 3, "what does this page say about X?" uses the shared state (check the tool arguments in the activity panel).
- An invalid citation (use a mocked agent response) is shown without a link.

## Stop and ask if

The Markdown viewer cannot map a citation to a section because section IDs change between loads.

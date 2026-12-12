from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pypdfium2 import PdfiumError

from backend.ingestion.image_text import IndexText
from backend.retrieval.scope import RetrievalError
from backend.retrieval.sections import parse_markdown_sections
from backend.storage.views import artifact, pdf_page_count

Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
Page = Annotated[int, Field(ge=1)]


class WorkspaceState(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    knowledge_base_id: Identifier
    thread_id: Identifier
    active_document_id: Identifier | None = None
    active_version_id: Identifier | None = None
    active_page: Page | None = None
    active_section_id: Identifier | None = None
    selected_sources: list[Identifier] = Field(default_factory=list, max_length=100)
    selected_text: str = Field(default="", max_length=2000)


def workspace_state(payload, scope, root):
    raw = (payload.forwarded_props or {}).get("workspaceState")
    if raw is None:
        return None
    try:
        state = WorkspaceState.model_validate(raw)
    except ValidationError:
        raise RetrievalError("Invalid workspace state.") from None
    if state.knowledge_base_id != scope.kb_id or state.thread_id != payload.thread_id:
        raise RetrievalError("The workspace state belongs to a different conversation or knowledge base.")
    if state.selected_sources:
        scope.select(document_ids=state.selected_sources, history=True)
    if state.active_document_id:
        row = scope.document_version(state.active_document_id, state.active_version_id)
        if state.active_page is not None:
            check_page(root, row, state.active_page)
        if state.active_section_id is not None:
            check_section(root, row, state.active_section_id)
        return state.model_copy(update={"active_version_id": row["version_id"]})
    if state.active_version_id or state.active_page or state.active_section_id:
        raise RetrievalError("Select a document before specifying a viewer location.")
    return state


def check_page(root, row, page):
    try:
        path = artifact(root, row, "original_path")
        count = pdf_page_count(path) if path.suffix.lower() == ".pdf" else 0
    except (OSError, PdfiumError, ValueError):
        raise RetrievalError("The PDF is unavailable.") from None
    if page > count:
        raise RetrievalError("That page is outside the selected PDF.")


def check_section(root, row, section_id):
    try:
        markdown = artifact(root, row, "markdown_path").read_text(encoding="utf-8")
    except (OSError, ValueError):
        raise RetrievalError("The parsed Markdown is unavailable.") from None
    view = IndexText.from_markdown(markdown)
    sections = parse_markdown_sections(view.text, row["version_id"], source_lines=view.source_lines(markdown))
    if section_id not in {section.section_id for section in sections}:
        raise RetrievalError("Unknown section ID for this document version.")


def navigation_tools(scope, root, state):
    document = state.active_document_id
    version = state.active_version_id

    def navigate(tab, document_id=None, version_id=None, *, page=None, section_id=None):
        nonlocal document, version
        target = document_id or document
        if target is None:
            raise RetrievalError("Select or identify a document first.")
        selected = version if document_id is None and version_id is None else version_id
        row = scope.document_version(target, selected)
        if page is not None:
            check_page(root, row, page)
        if tab == "Original":
            try:
                artifact(root, row, "original_path")
            except (OSError, ValueError):
                raise RetrievalError("The original file is unavailable.") from None
        if tab == "Markdown":
            if section_id is not None:
                check_section(root, row, section_id)
            else:
                try:
                    artifact(root, row, "markdown_path")
                except (OSError, ValueError):
                    raise RetrievalError("The parsed Markdown is unavailable.") from None
        document, version = target, row["version_id"]
        return {"navigation": {"document_id": document, "version_id": version, "tab": tab,
                               "page": page, "section_id": section_id}}

    def open_document(document_id: Identifier, version_id: Identifier | None = None):
        """Open the original of a document in the viewer."""
        return navigate("Original", document_id, version_id)

    def navigate_to_page(page: Page, document_id: Identifier | None = None, version_id: Identifier | None = None):
        """Open a specific PDF page in the viewer."""
        return navigate("Original", document_id, version_id, page=page)

    def show_parsed_document(document_id: Identifier | None = None, version_id: Identifier | None = None):
        """Show the parsed Markdown in the viewer."""
        return navigate("Markdown", document_id, version_id)

    def navigate_to_section(section_id: Identifier, document_id: Identifier | None = None,
                            version_id: Identifier | None = None):
        """Scroll the Markdown viewer to a section ID returned by the outline tool."""
        return navigate("Markdown", document_id, version_id, section_id=section_id)

    def show_chunks(document_id: Identifier | None = None, version_id: Identifier | None = None):
        """Show the indexed chunks for a document version in the viewer."""
        return navigate("Chunks", document_id, version_id)

    def show_document_version(document_id: Identifier, version_id: Identifier):
        """Open an exact active or archived file version in the viewer."""
        return navigate("Original", document_id, version_id)

    return (open_document, navigate_to_page, show_parsed_document, navigate_to_section, show_chunks, show_document_version)

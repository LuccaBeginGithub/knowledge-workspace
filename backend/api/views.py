from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Request
from fastapi.responses import HTMLResponse, Response
from pypdfium2 import PdfiumError

from backend.api.ingestion import KB, visible_version
from backend.storage.database import connect
from backend.storage.views import SNAPSHOT_CSP, artifact, markdown_outline, pdf_page_count, render_pdf_page, snapshot_html

router = APIRouter()
NOSNIFF = {"X-Content-Type-Options": "nosniff"}


def source(request, kb_id, document_id, version_id, field):
    with connect(request.app.state.database, rows=True, read_only=True) as connection:
        row = visible_version(connection, kb_id, document_id, version_id)
    try:
        return row, artifact(request.app.state.settings.data_dir, row, field)
    except (OSError, ValueError):
        raise HTTPException(404, "Stored document file is missing.") from None


@router.get("/documents/{document_id}/view")
def document_view(request: Request, document_id: str, version_id: str | None = None, kb_id: KB = "default"):
    row, path = source(request, kb_id, document_id, version_id, "original_path")
    kind = path.suffix.lower().lstrip(".")
    try:
        pages = pdf_page_count(path) if kind == "pdf" else None
    except (PdfiumError, OSError):
        raise HTTPException(422, "The PDF could not be opened.") from None
    return {"version_id": row["version_id"], "filename": row["filename"], "kind": kind, "page_count": pages}


@router.get("/documents/{document_id}/pages/{page}")
def document_page(request: Request, document_id: str, page: Annotated[int, Path(ge=1)],
                  version_id: str | None = None, kb_id: KB = "default"):
    _, path = source(request, kb_id, document_id, version_id, "original_path")
    if path.suffix.lower() != ".pdf":
        raise HTTPException(422, "This source has no PDF pages.")
    try:
        return Response(render_pdf_page(path, page), media_type="image/png", headers=NOSNIFF)
    except IndexError:
        raise HTTPException(404, "Page is outside this PDF.") from None
    except (PdfiumError, OSError):
        raise HTTPException(422, "The PDF page could not be rendered.") from None


@router.get("/documents/{document_id}/snapshot")
def document_snapshot(request: Request, document_id: str, version_id: str | None = None, kb_id: KB = "default"):
    _, path = source(request, kb_id, document_id, version_id, "original_path")
    if path.suffix.lower() != ".html":
        raise HTTPException(422, "This source has no HTML snapshot.")
    return HTMLResponse(snapshot_html(path), headers=NOSNIFF | {"Content-Security-Policy": SNAPSHOT_CSP})


@router.get("/documents/{document_id}/outline")
def outline(request: Request, document_id: str, version_id: str | None = None, kb_id: KB = "default"):
    row, path = source(request, kb_id, document_id, version_id, "markdown_path")
    return markdown_outline(path.read_text(encoding="utf-8"), row["version_id"])

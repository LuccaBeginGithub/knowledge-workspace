from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from backend.ingestion import jobs
from backend.ingestion.indexes import CHUNK_OVERLAPS, CHUNK_SIZES, active_index, desired_index
from backend.ingestion.jobs import IngestionError
from backend.storage.database import connect
from backend.storage.files import BLOCK_SIZE, FILE_TYPES, VERSION, atomic_write, stage_path
from backend.storage.views import artifact

router = APIRouter()
KB = Annotated[str, Query(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
Version = Annotated[str, Field(pattern=VERSION.pattern)]


class URLInput(BaseModel):
    url: str = Field(min_length=1, max_length=4096)
    version: Version = "v1"
    product_ids: list[str] | None = None


class RetryInput(BaseModel):
    product_ids: list[str] | None = None


class ReindexInput(BaseModel):
    chunk_size: int | None = None
    chunk_overlap: int | None = None


def ensure_kb(connection, kb_id):
    if connection.execute("SELECT 1 FROM knowledge_bases WHERE kb_id=?", (kb_id,)).fetchone() is None:
        raise HTTPException(404, "Knowledge base not found")


def document(connection, kb_id, document_id):
    row = connection.execute("SELECT * FROM documents WHERE kb_id=? AND document_id=?",
                             (kb_id, document_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Document not found")
    return row


def submit(request, kb_id, operation, parameters):
    with connect(request.app.state.database) as connection:
        ensure_kb(connection, kb_id)
        job_id = jobs.enqueue(request.app.state.database, kb_id, operation, parameters,
                              connection=connection)
    request.app.state.ingestion_wake.set()
    return {"job_id": job_id, "state": "Pending"}


def upload(request, kb_id, file, version, product_ids, doc_id=None):
    if not VERSION.fullmatch(version):
        raise HTTPException(422, "Use an explicit file version such as v1 or v2")
    filename = file.filename or ""
    if not filename or len(filename) > 255 or Path(filename).name != filename or "\\" in filename or "\x00" in filename:
        raise HTTPException(422, "Invalid filename")
    extension = Path(filename).suffix.removeprefix(".").lower()
    if extension not in FILE_TYPES:
        raise HTTPException(415, "Unsupported source format")
    database = request.app.state.database
    with connect(database) as connection:
        ensure_kb(connection, kb_id)
        if doc_id:
            document(connection, kb_id, doc_id)
    job_id = uuid4().hex
    settings = request.app.state.settings
    target = stage_path(settings.data_dir, job_id)
    limit = settings.parameters["parsing"]["max_file_size_mb"] * 1024 * 1024
    parameters = dict(filename=filename, extension=extension, version=version,
                      product_ids=product_ids, document_id=doc_id)
    try:
        parameters["raw_hash"] = atomic_write(target, iter(lambda: file.file.read(BLOCK_SIZE), b""), limit,
                                              hash_bytes=True)
        with connect(database) as connection:
            jobs.enqueue(database, kb_id, "ingest", parameters, job_id=job_id, connection=connection)
        return {"job_id": job_id, "state": "Pending"}
    except ValueError as error:
        target.unlink(missing_ok=True)
        raise HTTPException(413, str(error)) from None
    except Exception:
        target.unlink(missing_ok=True)
        raise


@router.post("/documents/upload", status_code=202)
async def upload_document(request: Request, file: Annotated[UploadFile, File()],
                          version: Annotated[str, Form()] = "v1",
                          product_ids: Annotated[list[str] | None, Form()] = None, kb_id: KB = "default"):
    job = await run_in_threadpool(upload, request, kb_id, file, version, product_ids)
    request.app.state.ingestion_wake.set()
    return job


@router.post("/documents/url", status_code=202)
async def add_url(request: Request, payload: URLInput, kb_id: KB = "default"):
    return submit(request, kb_id, "ingest", payload.model_dump())


@router.post("/documents/{document_id}/versions", status_code=202)
async def upload_version(request: Request, document_id: str, file: Annotated[UploadFile, File()],
                         version: Annotated[str, Form()], confirmed: Annotated[bool, Form()],
                         product_ids: Annotated[list[str] | None, Form()] = None, kb_id: KB = "default"):
    if not confirmed:
        raise HTTPException(409, "Confirm the new file version")
    job = await run_in_threadpool(upload, request, kb_id, file, version, product_ids, document_id)
    request.app.state.ingestion_wake.set()
    return job


@router.get("/jobs/{job_id}")
def get_job(request: Request, job_id: str, kb_id: KB = "default"):
    job = jobs.get_job(request.app.state.database, kb_id, job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    return job


@router.get("/jobs")
def list_jobs(request: Request, kb_id: KB = "default", limit: Annotated[int, Query(ge=1, le=100)] = 30):
    with connect(request.app.state.database, read_only=True, rows=True) as connection:
        ensure_kb(connection, kb_id)
        return jobs.list_jobs(connection, kb_id, limit)


@router.post("/jobs/{job_id}/retry", status_code=202)
async def retry_job(request: Request, job_id: str, payload: RetryInput | None = None, kb_id: KB = "default"):
    settings = request.app.state.settings
    try:
        retried = jobs.retry(request.app.state.database, kb_id, job_id,
                             settings.parameters["ingestion"]["retry_count"], payload.product_ids if payload else None)
    except IngestionError as error:
        raise HTTPException(409, str(error)) from None
    if not retried:
        raise HTTPException(404, "Job not found")
    request.app.state.ingestion_wake.set()
    return {"job_id": job_id, "state": "Pending"}


@router.post("/indexes/reindex", status_code=202)
async def reindex(request: Request, payload: ReindexInput | None = None, kb_id: KB = "default"):
    try:
        overrides = payload.model_dump(exclude_none=True) if payload else {}
        config = desired_index(request.app.state.settings, overrides)
    except IngestionError as error:
        raise HTTPException(422, str(error)) from None
    return submit(request, kb_id, "reindex", {"config": config})


@router.get("/indexes/production")
def production_index(request: Request, kb_id: KB = "default"):
    with connect(request.app.state.database, read_only=True, rows=True) as connection:
        ensure_kb(connection, kb_id)
        active = active_index(connection, kb_id)
    config = active if active is not None else desired_index(request.app.state.settings)
    return {key: config[key] for key in ("chunk_size", "chunk_overlap", "embedding_model")} | {
        "index_config_id": active["index_config_id"] if active is not None else None,
        "chunk_sizes": CHUNK_SIZES, "chunk_overlaps": CHUNK_OVERLAPS,
    }


@router.get("/documents")
def list_documents(request: Request, kb_id: KB = "default"):
    with connect(request.app.state.database, rows=True) as connection:
        ensure_kb(connection, kb_id)
        rows = connection.execute(
            "SELECT d.*,v.version AS active_version FROM documents d LEFT JOIN document_versions v "
            "ON v.version_id=d.active_version_id WHERE d.kb_id=? ORDER BY d.created_at,d.document_id", (kb_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def visible_version(connection, kb_id, doc_id, version_id):
    active = document(connection, kb_id, doc_id)["active_version_id"]
    row = connection.execute(
        "SELECT * FROM document_versions WHERE document_id=? AND version_id=? AND status IN ('ready','archived')",
        (doc_id, version_id or active),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Document version not found")
    return row


@router.get("/documents/{document_id}/versions")
def versions(request: Request, document_id: str, kb_id: KB = "default"):
    with connect(request.app.state.database, rows=True) as connection:
        document(connection, kb_id, document_id)
        rows = connection.execute(
            "SELECT version_id,version,filename,title,status,source_url,lang,created_at FROM document_versions "
            "WHERE document_id=? ORDER BY created_at,rowid", (document_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def serve_file(request, kb_id, document_id, version_id, field, *, inline=False):
    with connect(request.app.state.database, rows=True) as connection:
        version = visible_version(connection, kb_id, document_id, version_id)
    try:
        path = artifact(request.app.state.settings.data_dir, version, field)
    except (OSError, ValueError):
        raise HTTPException(404, "Stored document file is missing") from None
    if field == "markdown_path":
        return FileResponse(path, media_type="text/markdown", headers={"X-Content-Type-Options": "nosniff"})
    is_pdf = path.suffix.lower() == ".pdf"
    return FileResponse(path, filename=version["filename"],
                        media_type="application/pdf" if is_pdf else "application/octet-stream",
                        content_disposition_type="inline" if is_pdf and inline else "attachment",
                        headers={"X-Content-Type-Options": "nosniff"})


@router.get("/documents/{document_id}/original")
def original(request: Request, document_id: str, version_id: str | None = None, kb_id: KB = "default",
             inline: bool = False):
    return serve_file(request, kb_id, document_id, version_id, "original_path", inline=inline)


@router.get("/documents/{document_id}/parsed")
def parsed(request: Request, document_id: str, version_id: str | None = None, kb_id: KB = "default"):
    return serve_file(request, kb_id, document_id, version_id, "markdown_path")


@router.get("/documents/{document_id}/chunks")
def chunks(request: Request, document_id: str, version_id: str | None = None, kb_id: KB = "default"):
    with connect(request.app.state.database, rows=True) as connection:
        version = visible_version(connection, kb_id, document_id, version_id)
        config = active_index(connection, kb_id)
    if config is None:
        return []
    try:
        return request.app.state.ingestion.indexes.chunks(config, kb_id, document_id, version["version_id"])
    except Exception:
        raise HTTPException(503, "The stored chunks could not be read") from None


@router.delete("/documents/{document_id}", status_code=202)
async def delete(request: Request, document_id: str, confirmed: bool = False, kb_id: KB = "default"):
    with connect(request.app.state.database, rows=True) as connection:
        document(connection, kb_id, document_id)
        experiment_use = connection.execute(
            "SELECT 1 FROM index_configs i JOIN index_versions iv USING(index_config_id) "
            "JOIN document_versions v USING(version_id) WHERE i.kb_id=? AND i.purpose='experiment' "
            "AND v.document_id=? LIMIT 1", (kb_id, document_id),
        ).fetchone()
    if experiment_use and not confirmed:
        raise HTTPException(409, "A version belongs to an experiment index. Confirm deletion to continue.")
    return submit(request, kb_id, "delete", {"document_id": document_id})

import asyncio
import json
import logging
from pathlib import Path
from uuid import uuid4

from backend.storage.database import connect

logger = logging.getLogger(__name__)
STAGES = ("Pending", "Fetching", "Deduplicating", "Parsing", "Extracting Metadata",
          "Chunking", "Embedding", "Indexing", "Validating", "Ready")
TERMINAL = ("Ready", "Failed", "Skipped")
PUBLIC_COLUMNS = ("job_id,kb_id,document_id,version_id,state,progress,error,attempts,operation,result_json,"
                  "created_at,updated_at")


class IngestionError(ValueError):
    """An ingestion failure whose message can be shown to the owner."""


def enqueue(database: Path, kb_id: str, operation: str, parameters: dict, *, job_id=None, connection=None):
    job_id = job_id or uuid4().hex
    query = ("INSERT INTO ingestion_jobs(job_id,kb_id,state,operation,request_json) "
             "VALUES (?,?,'Pending',?,?)")
    args = (job_id, kb_id, operation, json.dumps(parameters))
    if connection is None:
        with connect(database) as writer:
            writer.execute(query, args)
    else:
        connection.execute(query, args)
    return job_id


def claim(database: Path):
    with connect(database, rows=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        job = connection.execute(
            "SELECT * FROM ingestion_jobs WHERE state='Pending' "
            "ORDER BY COALESCE(json_extract(request_json,'$.sparse_rebuild'),0) DESC, created_at,rowid LIMIT 1",
        ).fetchone()
        if job is not None:
            connection.execute(
                "UPDATE ingestion_jobs SET state='Fetching', attempts=attempts+1,updated_at=CURRENT_TIMESTAMP "
                "WHERE job_id=?", (job["job_id"],),
            )
    return dict(job) if job is not None else None


def update(database: Path, job_id: str, state: str, *, error=None, result=None, connection=None):
    progress = STAGES.index(state) * 100 // (len(STAGES) - 1) if state in STAGES else None
    query = ("UPDATE ingestion_jobs SET state=?, progress=COALESCE(?,progress), error=?, result_json=?, "
             "updated_at=CURRENT_TIMESTAMP WHERE job_id=?")
    args = (state, progress, error, json.dumps(result) if result is not None else None, job_id)
    if connection is None:
        with connect(database) as writer:
            writer.execute(query, args)
    else:
        connection.execute(query, args)


def get_job(database, kb_id, job_id):
    with connect(database, read_only=True, rows=True) as connection:
        row = connection.execute(
            f"SELECT {PUBLIC_COLUMNS} FROM ingestion_jobs WHERE kb_id=? AND job_id=?", (kb_id, job_id),
        ).fetchone()
    return public_job(row) if row else None


def list_jobs(connection, kb_id, limit):
    rows = connection.execute(
        f"SELECT {PUBLIC_COLUMNS} FROM ingestion_jobs WHERE kb_id=? "
        "ORDER BY state IN ('Ready','Failed','Skipped'), updated_at DESC, rowid DESC LIMIT ?", (kb_id, limit),
    ).fetchall()
    return [public_job(row) for row in rows]


def public_job(row):
    job = dict(row)
    job["result"] = json.loads(job.pop("result_json") or "null")
    return job


def retry(database, kb_id, job_id, limit, product_ids=None):
    with connect(database, rows=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        job = connection.execute("SELECT * FROM ingestion_jobs WHERE kb_id=? AND job_id=?", (kb_id, job_id)).fetchone()
        if job is None:
            return False
        if job["state"] != "Failed" or job["attempts"] > limit:
            raise IngestionError("Job cannot be retried")
        if product_ids is not None:
            parameters = json.loads(job["request_json"])
            parameters["product_ids"] = product_ids
            connection.execute("UPDATE ingestion_jobs SET request_json=? WHERE job_id=?",
                               (json.dumps(parameters), job_id))
        update(database, job_id, "Pending", connection=connection)
    return True


def recover(database: Path):
    with connect(database) as connection:
        connection.execute(
            "UPDATE ingestion_jobs SET state='Pending', attempts=MAX(attempts-1,0) "
            "WHERE state NOT IN ('Pending','Ready','Skipped','Failed')",
        )


def run_one(runtime):
    job = claim(runtime.database)
    if job is None:
        return False
    try:
        runtime.run(job)
    except Exception as error:
        message = str(error) if isinstance(error, IngestionError) else {
            "Parsing": "The source could not be parsed.",
            "Embedding": "Embedding failed.",
            "Indexing": "Qdrant indexing failed.",
            "Validating": "The candidate index did not pass validation.",
        }.get(get_job(runtime.database, job["kb_id"], job["job_id"])["state"], {
            "delete": "Document cleanup stopped before completion. Retry the deletion job.",
            "reindex": "The candidate index could not be rebuilt.",
            "experiment_activate": "The experiment settings could not be activated.",
            "experiment_delete": "The experiment collection could not be deleted. Retry the deletion job.",
        }.get(job["operation"], "The ingestion job could not be completed."))
        logger.warning("job_id=%s category=ingestion_failed", job["job_id"])
        with connect(runtime.database) as connection:
            if job["operation"] == "ingest":
                connection.execute(
                    "UPDATE document_versions SET status='failed' WHERE version_id=? AND status='processing'",
                    (job["job_id"],),
                )
            update(runtime.database, job["job_id"], "Failed", error=message, connection=connection)
    return True


async def worker(runtime, wake: asyncio.Event, stop: asyncio.Event):
    while not stop.is_set():
        wake.clear()
        if await asyncio.to_thread(run_one, runtime):
            continue
        await wake.wait()

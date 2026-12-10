from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request

from backend.api.ingestion import KB, ensure_kb, submit
from backend.experiments.indexes import lab_recipe, preview, public_index, selected_versions
from backend.experiments.models import ChunkRecipe, Comparison, Confirmation, Notes, SearchTest
from backend.experiments.retrieval import resolve_scope, search_test
from backend.experiments.runs import run_comparison, run_detail
from backend.ingestion import jobs
from backend.ingestion.indexes import CHUNK_OVERLAPS, CHUNK_SIZES, CHUNK_STRATEGIES, desired_index, experiment_config
from backend.ingestion.jobs import IngestionError
from backend.retrieval.scope import RetrievalError
from backend.storage.database import connect

router = APIRouter()


@router.get("/indexes")
def indexes(request: Request, kb_id: KB = "default"):
    state = request.app.state
    with connect(state.database, rows=True, read_only=True) as db:
        ensure_kb(db, kb_id)
        active_id = db.execute("SELECT active_index_config_id FROM knowledge_bases WHERE kb_id=?", (kb_id,)).fetchone()[0]
        rows = db.execute(
            "SELECT i.*,(SELECT COALESCE(SUM(v.chunk_count),0) FROM index_versions v "
            "WHERE v.index_config_id=i.index_config_id AND v.status='ready') AS chunk_count "
            "FROM index_configs i WHERE kb_id=? ORDER BY (i.index_config_id=?) DESC,i.rowid DESC",
            (kb_id, active_id),
        ).fetchall()
        versions = db.execute(
            "SELECT v.version_id,v.version,v.document_id,v.title,v.status,d.name FROM document_versions v "
            "JOIN documents d USING(document_id) WHERE d.kb_id=? AND v.status IN ('ready','archived') "
            "ORDER BY d.name,v.created_at,v.rowid", (kb_id,),
        ).fetchall()
        products = db.execute("SELECT product_id,name FROM products WHERE kb_id=? ORDER BY name", (kb_id,)).fetchall()
    defaults = desired_index(state.settings)
    return {"active_index_config_id": active_id, "indexes": [public_index(row) for row in rows],
            "versions": [dict(row) for row in versions], "products": [dict(row) for row in products],
            "choices": {"chunk_sizes": CHUNK_SIZES, "chunk_overlaps": CHUNK_OVERLAPS, "strategies": CHUNK_STRATEGIES,
                        "embedding_models": [defaults["embedding_model"]], "sparse_models": [defaults["sparse_model"]],
                        "llm_models": [state.settings.model_name] if state.settings.chat_configured else [],
                        "max_top_k": state.settings.parameters["retrieval"]["max_top_k"], "defaults": defaults}}


@router.post("/chunking/preview")
def chunk_preview(request: Request, payload: ChunkRecipe, kb_id: KB = "default"):
    state = request.app.state
    try:
        recipe = lab_recipe(state.settings, payload)
        with connect(state.database, rows=True, read_only=True) as db:
            ensure_kb(db, kb_id)
            rows = selected_versions(db, kb_id, payload.version_ids)
        return preview(state.ingestion, kb_id, rows, recipe)
    except IngestionError as error:
        raise HTTPException(422, str(error)) from None
    except (OSError, ValueError):
        raise HTTPException(422, "The selected Markdown could not be previewed.") from None


@router.post("/indexes/build", status_code=202)
async def build(request: Request, payload: ChunkRecipe, kb_id: KB = "default"):
    state = request.app.state
    try:
        recipe = lab_recipe(state.settings, payload)
        job_id = uuid4().hex
        with connect(state.database, rows=True) as db:
            db.execute("BEGIN IMMEDIATE")
            ensure_kb(db, kb_id)
            rows = selected_versions(db, kb_id, payload.version_ids)
            config = state.ingestion.indexes.candidate(kb_id, job_id, recipe,
                                                       manifest=[row["version_id"] for row in rows], connection=db)
            jobs.enqueue(state.database, kb_id, "experiment_build", {"index_config_id": config["index_config_id"]},
                         job_id=job_id, connection=db)
    except IngestionError as error:
        raise HTTPException(422, str(error)) from None
    state.ingestion_wake.set()
    return {"job_id": job_id, "state": "Pending", "index_config_id": config["index_config_id"]}


@router.delete("/indexes/{index_id}", status_code=202)
async def remove(request: Request, index_id: str, kb_id: KB = "default"):
    with connect(request.app.state.database, rows=True, read_only=True) as db:
        config = experiment_config(db, kb_id, index_id)
        if config is None or db.execute("SELECT 1 FROM knowledge_bases WHERE active_index_config_id=?",
                                        (index_id,)).fetchone():
            raise HTTPException(409, "Only experiment indexes can be deleted.")
    return submit(request, kb_id, "experiment_delete", {"index_config_id": index_id})


@router.post("/indexes/{index_id}/activate", status_code=202)
async def activate(request: Request, index_id: str, payload: Confirmation, kb_id: KB = "default"):
    if not payload.confirmed:
        raise HTTPException(409, "Confirm the production rebuild.")
    with connect(request.app.state.database, rows=True, read_only=True) as db:
        config = experiment_config(db, kb_id, index_id)
        if config is None or config["deleted_at"] or config["status"] != "ready":
            raise HTTPException(409, "The experiment must be ready to activate.")
    return submit(request, kb_id, "experiment_activate", {"index_config_id": index_id})


@router.post("/retrieval/test")
def retrieval(request: Request, payload: SearchTest, kb_id: KB = "default"):
    state = request.app.state
    try:
        scope = resolve_scope(state.database, kb_id, payload)
        return search_test(state.ingestion.indexes, scope, state.settings, payload.query, payload)
    except RetrievalError as error:
        raise HTTPException(422, str(error)) from None
    except Exception:
        raise HTTPException(503, "The selected collection could not be searched.") from None


@router.post("/experiments/run")
async def comparison(request: Request, payload: Comparison, kb_id: KB = "default"):
    state = request.app.state
    with connect(state.database, read_only=True) as db:
        ensure_kb(db, kb_id)
    return await run_comparison(state, kb_id, payload)


@router.get("/experiments")
def experiments(request: Request, kb_id: KB = "default", limit: Annotated[int, Query(ge=1, le=100)] = 30):
    with connect(request.app.state.database, rows=True, read_only=True) as db:
        ensure_kb(db, kb_id)
        rows = db.execute(
            "SELECT comparison_id,query,min(created_at) AS created_at,count(*) AS trial_count,"
            "count(error) AS failed_count FROM experiment_runs WHERE kb_id=? GROUP BY comparison_id "
            "ORDER BY max(rowid) DESC LIMIT ?", (kb_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


@router.get("/experiments/{identifier}")
def experiment(request: Request, identifier: str, kb_id: KB = "default"):
    with connect(request.app.state.database, rows=True, read_only=True) as db:
        rows = db.execute("SELECT * FROM experiment_runs WHERE kb_id=? AND comparison_id=? "
                          "ORDER BY json_extract(parameters,'$.trial_position'),rowid",
                          (kb_id, identifier)).fetchall()
        if rows:
            return {"comparison_id": identifier, "query": rows[0]["query"], "trials": [run_detail(row) for row in rows]}
        row = db.execute("SELECT * FROM experiment_runs WHERE kb_id=? AND run_id=?", (kb_id, identifier)).fetchone()
        if row is not None:
            return run_detail(row)
    raise HTTPException(404, "Experiment run not found.")


@router.patch("/experiments/{run_id}")
def notes(request: Request, run_id: str, payload: Notes, kb_id: KB = "default"):
    with connect(request.app.state.database) as db:
        changed = db.execute("UPDATE experiment_runs SET notes=? WHERE kb_id=? AND run_id=?",
                             (payload.notes, kb_id, run_id)).rowcount
        if not changed:
            raise HTTPException(404, "Experiment run not found.")
    return {"notes": payload.notes}

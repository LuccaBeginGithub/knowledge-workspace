import sqlite3

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.storage.database import connect

router = APIRouter()


@router.get("/health")
async def health(request: Request):
    state = request.app.state
    try:
        with connect(state.database, read_only=True) as connection:
            sqlite_ready = connection.execute("SELECT 1 FROM knowledge_bases LIMIT 1").fetchone() == (1,)
    except sqlite3.Error:
        sqlite_ready = False

    try:
        response = await state.health_client.get(f"{state.settings.qdrant_url.rstrip('/')}/readyz")
        qdrant_ready = response.is_success
    except httpx.RequestError:
        qdrant_ready = False

    return JSONResponse(
        {
            "sqlite": "ok" if sqlite_ready else "unavailable",
            "qdrant": "ok" if qdrant_ready else "unavailable",
            "chat_configured": state.settings.chat_configured,
        },
        status_code=200 if sqlite_ready and qdrant_ready else 503,
    )

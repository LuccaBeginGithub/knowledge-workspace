import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from backend.agent.trace import trace_request, trace_response
from backend.api.agent import router as agent_router
from backend.api.conversations import router as conversations_router
from backend.api.health import router as health_router
from backend.api.ingestion import router as ingestion_router
from backend.api.lab import router as lab_router
from backend.api.products import router as products_router
from backend.api.views import router as views_router
from backend.ingestion import jobs
from backend.ingestion.indexes import Indexes
from backend.ingestion.pipeline import Pipeline
from backend.config import Settings, load_settings
from backend.storage.database import initialize

logger = logging.getLogger(__name__)


def start_tracing(settings: Settings):
    if not settings.parameters["observability"]["langfuse_enabled"]:
        return None
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        logger.info("Langfuse tracing disabled because keys are blank")
        return None
    try:
        from langfuse import Langfuse
    except ImportError:
        logger.info("Langfuse tracing disabled because the observability extra is unavailable")
        return None
    return Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
        base_url=settings.langfuse_host or None,
    )


def create_app(
    settings: Settings | None = None,
    *,
    health_transport: httpx.AsyncBaseTransport | None = None,
    chat_transport: httpx.AsyncBaseTransport | None = None,
    ingestion_namespace: str = "dji_production",
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings or load_settings()
        app.state.database = initialize(app.state.settings.data_dir)
        app.state.ingestion = Pipeline(app.state.settings, app.state.database,
                                       Indexes(app.state.settings, app.state.database, ingestion_namespace))
        app.state.ingestion_wake = wake = asyncio.Event()
        stop = asyncio.Event()
        jobs.recover(app.state.database)
        app.state.ingestion.queue_preprocessing_rebuilds()
        task = asyncio.create_task(jobs.worker(app.state.ingestion, wake, stop))
        app.state.tracing = start_tracing(app.state.settings)
        try:
            async with (
                httpx.AsyncClient(timeout=2, transport=health_transport) as health_client,
                httpx.AsyncClient(
                    transport=chat_transport, timeout=app.state.settings.parameters["agent"]["max_run_seconds"],
                    event_hooks={"request": [trace_request], "response": [trace_response]},
                ) as chat_client,
            ):
                app.state.health_client = health_client
                app.state.chat_client = chat_client
                yield
        finally:
            stop.set()
            wake.set()
            await task
            if app.state.tracing is not None:
                app.state.tracing.shutdown()

    app = FastAPI(lifespan=lifespan)
    app.include_router(health_router)
    app.include_router(agent_router)
    app.include_router(conversations_router)
    app.include_router(ingestion_router)
    app.include_router(lab_router)
    app.include_router(products_router)
    app.include_router(views_router)
    return app


app = create_app()

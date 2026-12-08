import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from backend.api.agent import router as agent_router
from backend.api.health import router as health_router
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
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings or load_settings()
        app.state.database = initialize(app.state.settings.data_dir)
        app.state.tracing = start_tracing(app.state.settings)
        try:
            async with (
                httpx.AsyncClient(timeout=2, transport=health_transport) as health_client,
                httpx.AsyncClient(transport=chat_transport, timeout=app.state.settings.parameters["agent"]["max_run_seconds"]) as chat_client,
            ):
                app.state.health_client = health_client
                app.state.chat_client = chat_client
                yield
        finally:
            if app.state.tracing is not None:
                app.state.tracing.shutdown()

    app = FastAPI(lifespan=lifespan)
    app.include_router(health_router)
    app.include_router(agent_router)
    return app


app = create_app()

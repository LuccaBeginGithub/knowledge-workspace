from ag_ui.core import RunAgentInput
from ag_ui.encoder import EventEncoder
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from backend.agent.stream import run_events

router = APIRouter()


@router.get("/agent/models")
def workspace_models(request: Request):
    return request.app.state.settings.workspace_models


@router.post("/agent/run")
async def run_agent(payload: RunAgentInput, request: Request):
    state = request.app.state
    encoder = EventEncoder()

    async def stream():
        async for event in run_events(payload, state.settings, state.chat_client, state.tracing,
                                      state.database, state.ingestion.indexes):
            yield encoder.encode(event)

    return StreamingResponse(stream(), media_type="text/event-stream")

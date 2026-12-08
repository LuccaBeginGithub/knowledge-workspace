import json

import httpx
from fastapi import FastAPI
from llama_index.llms.openrouter import OpenRouter
from llama_index.protocols.ag_ui.router import get_ag_ui_workflow_router


def double(value: int) -> int:
    """Double an integer."""
    return 2 * value


def scripted_chat(request):
    payload = json.loads(request.content)
    assert request.url.path == "/chat/completions" and payload["stream"]
    tool_messages = [message for message in payload["messages"] if message["role"] == "tool"]
    if tool_messages:
        assert tool_messages[-1]["tool_call_id"] == "call_phase0"
        assert tool_messages[-1]["content"] == "42"
        deltas = [{"role": "assistant", "content": "The result is "}, {"content": "42."}]
        finish = "stop"
    else:
        assert payload["tools"][0]["function"]["name"] == "double"
        deltas = [
            {"role": "assistant", "tool_calls": [{
                "index": 0, "id": "call_phase0", "type": "function",
                "function": {"name": "double", "arguments": '{"value":'},
            }]},
            {"tool_calls": [{"index": 0, "function": {"arguments": "21}"}}]},
        ]
        finish = "tool_calls"
    frames = [
        {"id": "fixture", "object": "chat.completion.chunk", "created": 1, "model": "phase0-fixture",
         "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
        for delta, reason in [*((delta, None) for delta in deltas), ({}, finish)]
    ]
    return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                          text="".join(f"data: {json.dumps(frame)}\n\n" for frame in frames) + "data: [DONE]\n\n")


mock_client = httpx.AsyncClient(transport=httpx.MockTransport(scripted_chat))
llm = OpenRouter(model="phase0-fixture", api_key="fixture", api_base="http://fixture.invalid",
                 async_http_client=mock_client, is_function_calling_model=True, max_retries=0)
app = FastAPI()
app.include_router(get_ag_ui_workflow_router(llm=llm, backend_tools=[double]), prefix="/agent")

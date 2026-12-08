import asyncio
import json

import httpx

RUN_INPUT = {
    "threadId": "fixture-thread",
    "runId": "fixture-run",
    "messages": [{"id": "fixture-message", "role": "user", "content": "Double 21."}],
}
TEST_KEY = "fixture-key-should-never-leak"
RAW_BODY = "fixture-provider-body-should-never-leak"


class Frames(httpx.AsyncByteStream):
    def __init__(self, deltas, finish, delay):
        self.deltas = deltas
        self.finish = finish
        self.delay = delay

    async def __aiter__(self):
        for delta, reason in [*((part, None) for part in self.deltas), ({}, self.finish)]:
            await asyncio.sleep(self.delay)
            frame = {
                "id": "fixture-completion",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "fixture-model",
                "choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
            }
            yield f"data: {json.dumps(frame)}\n\n".encode()
        yield b"data: [DONE]\n\n"


def mock_chat(request, *, mode=None, delay=0):
    payload = json.loads(request.content)
    assert request.url.path.endswith("/chat/completions")
    assert payload["temperature"] == 0.1 and payload["stream"]
    assert [tool["function"]["name"] for tool in payload["tools"]] == ["double"]
    tool = next((item for item in reversed(payload["messages"]) if item["role"] == "tool"), None)
    if mode == "429" or (mode == "late-429" and tool):
        return httpx.Response(
            429, json={"error": {"message": f"Authorization: Bearer {TEST_KEY}, {RAW_BODY}"}},
            headers={"x-request-id": "fixture-rate-limit"},
        )
    if mode == "timeout":
        raise httpx.ReadTimeout(f"{TEST_KEY}: {RAW_BODY}", request=request)
    if mode == "empty":
        deltas, finish = [{"role": "assistant"}], "stop"
    elif tool:
        assert tool["tool_call_id"] == "fixture-call" and tool["content"] == "42"
        deltas, finish = [{"role": "assistant", "content": "The result is "}, {"content": "42."}], "stop"
    else:
        deltas = [
            {"role": "assistant", "tool_calls": [{
                "index": 0, "id": "fixture-call", "type": "function",
                "function": {"name": "double", "arguments": '{"value":'},
            }]},
            {"tool_calls": [{"index": 0, "function": {"arguments": "21}"}}]},
        ]
        finish = "tool_calls"
    return httpx.Response(
        200, headers={"Content-Type": "text/event-stream"}, stream=Frames(deltas, finish, delay),
    )

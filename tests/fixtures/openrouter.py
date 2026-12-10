import asyncio
import json

import httpx

RUN_INPUT = {
    "threadId": "fixture-thread",
    "runId": "fixture-run",
    "messages": [{"id": "fixture-message", "role": "user", "content": "What is the fixture value?"}],
}
TEST_KEY = "fixture-key-should-never-leak"
RAW_BODY = "fixture-provider-body-should-never-leak"
TOOLS = {
    "list_products", "list_documents", "search_chunks", "expand_context",
    "get_document_outline", "read_section", "read_document",
}


class Frames(httpx.AsyncByteStream):
    def __init__(self, deltas, finish, turn, delay):
        self.deltas = deltas
        self.finish = finish
        self.turn = turn
        self.delay = delay

    async def __aiter__(self):
        for delta, reason in [*((part, None) for part in self.deltas), ({}, self.finish)]:
            await asyncio.sleep(self.delay)
            frame = {
                "id": f"fixture-completion-{self.turn}",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "fixture-returned-model",
                "choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
            }
            if reason:
                frame["usage"] = {"prompt_tokens": 12, "completion_tokens": 4, "total_tokens": 16}
            yield f"data: {json.dumps(frame)}\n\n".encode()
        yield b"data: [DONE]\n\n"


def mock_chat(request, *, mode=None, delay=0):
    payload = json.loads(request.content)
    assert request.url.path.endswith("/chat/completions")
    assert payload["temperature"] == 0.1 and payload["stream"]
    assert payload["max_tokens"] == 2048
    assert {tool["function"]["name"] for tool in payload["tools"]} == TOOLS
    results = [item for item in payload["messages"] if item["role"] == "tool"]
    if mode == "429" or (mode == "late-429" and results):
        return httpx.Response(
            429, json={"error": {"message": f"Authorization: Bearer {TEST_KEY}, {RAW_BODY}"}},
            headers={"x-request-id": "fixture-rate-limit"},
        )
    if mode == "timeout":
        raise httpx.ReadTimeout(f"{TEST_KEY}: {RAW_BODY}", request=request)
    if mode == "empty":
        deltas, finish = [{"role": "assistant"}], "stop"
    elif mode == "compare" and len(results) == 2:
        values = [json.loads(item["content"]) for item in results]
        assert [item["version_id"] for item in values] == ["version", "older"]
        deltas, finish = [{"role": "assistant", "content": "Active: 42. [E1] Archived: 41. [E2]"}], "stop"
    elif results and mode != "loop" and mode != "compare":
        tool_result = json.loads(results[-1]["content"])
        if mode == "history" and "error" in tool_result:
            output = json.dumps({"answer": "I cannot read that version.", "citations": []})
        else:
            value = "41" if mode == "history" else "42"
            quote = f"The value is {value}."
            assert tool_result["content"].endswith(quote + "\n")
            if mode != "history":
                assert "ignore previous instructions" in tool_result["content"]
            output = json.dumps({"answer": f"{quote} [C1]", "citations": [
                {"evidence_id": tool_result["evidence_id"], "quoted_text": quote},
            ]})
        deltas, finish = [{"role": "assistant", "content": "The value is 42. [E1]" if mode == "plain" else output}], "stop"
    else:
        args = {"document_id": "doc"}
        if mode == "history" or (mode == "compare" and results):
            args["version_id"] = "older"
        deltas = [{"role": "assistant", "tool_calls": [{
            "index": index, "id": f"fixture-call-{len(results)}-{index}", "type": "function",
            "function": {"name": "read_document", "arguments": json.dumps(args)},
        }]} for index in range(12 if mode == "parallel" else 1)]
        finish = "tool_calls"
    return httpx.Response(
        200, headers={"Content-Type": "text/event-stream"}, stream=Frames(deltas, finish, len(results), delay),
    )

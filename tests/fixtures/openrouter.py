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
TOOLS = {"search", "outline", "expand", "read_document", "read_section"}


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
    if not payload.get("tools"):
        assert "Retrieval has ended" in payload["messages"][0]["content"]
        answer = "The value is 42. [E1]"
        return httpx.Response(200, stream=Frames([{"role": "assistant", "content": answer}],
                              "stop", "final", 1 if mode == "slow-final" else 0))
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
    elif mode == "recall":
        deltas, finish = [{"role": "assistant", "content": "Based on our previous conversation, the value is 42."}], "stop"
    elif results and mode in {"clarify", "uncited", "prior-evidence"}:
        output = {
            "clarify": '{"clarification": "document_version"}',
            "uncited": '{"clarification": "document_version", "answer": "An uncited fact."}',
            "prior-evidence": "The value is 41. [E1]",
        }[mode]
        deltas, finish = [{"role": "assistant", "content": output}], "stop"
    elif results and mode != "loop":
        assert "The value is 42." in results[-1]["content"]
        output = "The value is 42. [E1]"
        deltas, finish = [{"role": "assistant", "content": "The value is 42. [E1]" if mode == "plain" else output}], "stop"
    else:
        name = "read_document"
        args = {"document": "Test"}
        if mode in {"clarify", "uncited", "prior-evidence"}:
            name = "outline"
        deltas = [{"role": "assistant", "tool_calls": [{
            "index": index, "id": f"fixture-call-{len(results)}-{index}", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)},
        }]} for index in range(12 if mode == "parallel" else 1)]
        finish = "tool_calls"
    return httpx.Response(
        200, headers={"Content-Type": "text/event-stream"},
        stream=Frames(
            ([{"role": "assistant", "reasoning": "Original provider reasoning ",
               "reasoning_details": [{"type": "reasoning.text", "text": "Original provider reasoning "}]},
              {"reasoning_content": f"continues. {TEST_KEY}"}] + deltas
             if mode == "trace" else deltas),
            finish, len(results), 2 if results and mode == "slow-retrieval" else delay,
        ),
    )

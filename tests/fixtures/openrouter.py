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
    elif mode == "compare" and len(results) == 3:
        values = [json.loads(item["content"]) for item in results[1:]]
        assert [item["version_id"] for item in values] == ["version", "older"]
        deltas, finish = [{"role": "assistant", "content": "Active: 42. [E1] Archived: 41. [E2]"}], "stop"
    elif results and mode in {"clarify", "uncited", "prior-evidence"}:
        output = {
            "clarify": '{"clarification": "document_version"}',
            "uncited": '{"clarification": "document_version", "answer": "An uncited fact."}',
            "prior-evidence": "The value is 41. [E1]",
        }[mode]
        deltas, finish = [{"role": "assistant", "content": output}], "stop"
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
        name = "read_document"
        args = {"document_id": "doc"}
        if mode in {"compare", "clarify", "uncited", "prior-evidence"} and not results:
            name, args = "list_documents", {"include_versions": True}
        elif mode == "compare":
            rows = json.loads(results[0]["content"])["documents"]
            assert {row["version"]: row["status"] for row in rows} == {"v1": "archived", "v2": "ready"}
            version = "v2" if len(results) == 1 else "v1"
            args["version_id"] = next(row["version_id"] for row in rows if row["version"] == version)
        elif mode == "history":
            args["version_id"] = "older"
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
            finish, len(results), delay,
        ),
    )

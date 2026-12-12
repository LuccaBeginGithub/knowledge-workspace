import json
from contextlib import asynccontextmanager
from contextvars import ContextVar

_active_trace = ContextVar("agent_trace", default=None)
_trace_call = "workspace_trace_call"


@asynccontextmanager
async def capture_calls(calls):
    token = _active_trace.set(calls)
    try:
        yield
    finally:
        _active_trace.reset(token)


async def trace_request(request):
    calls = _active_trace.get()
    if calls is None or request.method != "POST" or not request.url.path.endswith("/chat/completions"):
        return
    body = json.loads(request.content)
    call = {
        "tools_enabled": bool(body.get("tools")),
        "model_requested": body.get("model"), "messages": body.get("messages", []),
        "model_returned": None, "provider_id": None, "http_status": None, "finish_reason": None,
        "output": "", "reasoning": "", "reasoning_details": [], "tool_calls": {}, "usage": None,
        "complete": False,
    }
    calls.append(call)
    request.extensions[_trace_call] = call


async def trace_response(response):
    if (call := response.request.extensions.get(_trace_call)) is None:
        return
    call["http_status"] = response.status_code
    if response.is_success:
        response.aiter_bytes = TraceStream(response.aiter_bytes, call).read


class TraceStream:
    """Read a copy of the SSE frames before the SDK converts them."""

    def __init__(self, stream, call):
        self.stream = stream
        self.call = call
        self.buffer = b""
        self.data = []

    async def read(self, *args, **kwargs):
        async for chunk in self.stream(*args, **kwargs):
            self.buffer += chunk
            lines = self.buffer.split(b"\n")
            self.buffer = lines.pop()
            for line in lines:
                self.line(line.rstrip(b"\r"))
            yield chunk
        if self.buffer:
            self.line(self.buffer.rstrip(b"\r"))
        self.line(b"")

    def line(self, line):
        if line.startswith(b"data:"):
            self.data.append(line[5:].removeprefix(b" "))
        if line or not self.data:
            return
        data = b"\n".join(self.data)
        self.data.clear()
        if data == b"[DONE]":
            self.call["complete"] = True
            return
        try:
            frame = json.loads(data)
        except (UnicodeError, ValueError):
            return
        if isinstance(frame, dict):
            record_frame(self.call, frame)


def record_frame(call, frame):
    for target, field in (("model_returned", "model"), ("provider_id", "id")):
        if isinstance(frame.get(field), str):
            call[target] = frame[field]
    if isinstance(frame.get("usage"), dict):
        usage = frame["usage"]
        counts = {key: usage[key] for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                  if type(usage.get(key)) is int}
        details = usage.get("completion_tokens_details")
        if isinstance(details, dict) and type(details.get("reasoning_tokens")) is int:
            counts["reasoning_tokens"] = details["reasoning_tokens"]
        if counts:
            call["usage"] = counts
    choices = frame.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return
    choice = choices[0]
    if isinstance(choice.get("finish_reason"), str):
        call["finish_reason"] = choice["finish_reason"]
    delta = choice.get("delta")
    if not isinstance(delta, dict):
        return
    if isinstance(delta.get("content"), str):
        call["output"] += delta["content"]
    reasoning = delta.get("reasoning")
    if not isinstance(reasoning, str):
        reasoning = delta.get("reasoning_content")
    if isinstance(reasoning, str):
        call["reasoning"] += reasoning
    if isinstance(delta.get("reasoning_details"), list):
        call["reasoning_details"].extend(delta["reasoning_details"])
    if isinstance(delta.get("tool_calls"), list):
        for tool in delta["tool_calls"]:
            if isinstance(tool, dict) and type(tool.get("index")) is int:
                record_tool(call["tool_calls"], tool)


def record_tool(tools, fragment):
    tool = tools.setdefault(fragment["index"], {"id": None, "name": "", "arguments": ""})
    if isinstance(fragment.get("id"), str):
        tool["id"] = fragment["id"]
    function = fragment.get("function")
    if isinstance(function, dict):
        for key in ("name", "arguments"):
            if isinstance(function.get(key), str):
                tool[key] += function[key]


def run_trace(calls, results, error, secrets):
    for call in calls:
        tools = call["tool_calls"]
        call["tool_calls"] = [tools[index] for index in sorted(tools)]

    def redact(value):
        if isinstance(value, str):
            for secret in secrets:
                if secret:
                    value = value.replace(secret, "[redacted]")
        if isinstance(value, list):
            return [redact(item) for item in value]
        if isinstance(value, dict):
            return {redact(key): redact(item) for key, item in value.items()}
        return value

    return redact({"calls": calls, "tool_results": results, "error": error})

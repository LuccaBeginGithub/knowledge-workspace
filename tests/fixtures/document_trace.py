"""Offline wire fixture for the five tools, including tools unused in measured runs."""
import json
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from backend.main import create_app
from fixtures.openrouter import Frames, RUN_INPUT, TOOLS


def scripted_trace(settings):
    sequence = [
        ("search", {"query": "fixture"}), ("expand", {"evidence": "E1"}),
        ("outline", {"document": "Test"}), ("read_section", {"document": "Test", "section": "Test"}),
        ("read_document", {"document": "Test"}), ("outline", {"document": "missing"}),
    ]
    requests = []

    def provider(request):
        payload = json.loads(request.content)
        requests.append(payload)
        position = len(requests) - 1
        if position < len(sequence):
            name, args = sequence[position]
            deltas = [{"role": "assistant", "tool_calls": [{"index": 0, "id": f"fixture-{position}",
                       "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}]
            finish = "tool_calls"
        else:
            deltas, finish = [{"role": "assistant", "content": "Fixture answer [E1]."}], "stop"
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                              stream=Frames(deltas, finish, position, 0))

    def row(node, body):
        return {"document_id": "doc", "version_id": "version", "node_id": node,
                "heading_path": ["Test"], "content": "Test > Test\n\n" + body, "raw_body": body}
    source, neighbor = row("private-origin", "First paragraph."), row("private-neighbor", "Next paragraph.")
    app = create_app(settings, chat_transport=httpx.MockTransport(provider))
    with patch("backend.agent.tools.hybrid_search", return_value=[source]), \
         patch("backend.agent.tools.neighbor_search", return_value=[source, neighbor]), \
         patch("backend.agent.tools.tokenizer", return_value=list), TestClient(app) as client:
        post = client.post("/agent/run", json=RUN_INPUT)
        events = [json.loads(line[6:]) for line in post.text.splitlines() if line.startswith("data: ")]
        ref = next(e["value"] for e in events if e.get("name") == "workspace.trace")
        trace = client.get(f"/conversations/fixture-thread/messages/{ref['messageId']}/trace").raise_for_status().json()
    assert {tool["function"]["name"] for tool in requests[0]["tools"]} == TOOLS
    return trace, requests

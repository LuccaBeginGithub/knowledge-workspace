import argparse
import json

import httpx


RUN_INPUT = {
    "threadId": "phase0-thread", "runId": "phase0-run", "state": {},
    "messages": [{"id": "user-1", "role": "user", "content": "Double 21."}],
    "tools": [], "context": [], "forwardedProps": {},
}


def verify_wire(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = [json.loads(line.removeprefix("data: ")) for line in response.iter_lines() if line.startswith("data: ")]
    types = [event["type"] for event in events]
    assert types[0] == "RUN_STARTED" and types[-1] == "RUN_FINISHED"
    assert events[0]["protocolVersion"] == "1.0"
    assert events[-1]["runId"] == RUN_INPUT["runId"] and events[-1]["threadId"] == RUN_INPUT["threadId"]
    call_at = types.index("TOOL_CALL_CHUNK")
    call = events[call_at]
    assert call["toolCallName"] == "double" and json.loads(call["delta"]) == {"value": 21}
    result_at = next(index for index, event in enumerate(events)
                     if any(message.get("toolCallId") == call["toolCallId"] and message.get("role") == "tool"
                            and message.get("content") == "42" for message in event.get("messages", [])))
    assert call_at < result_at < len(types) - 1
    return types, call["toolCallId"]


def verify_browser(url):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright, playwright.chromium.launch() as browser:
        page = browser.new_page()
        page.goto(url, wait_until="domcontentloaded")
        page.get_by_role("button", name="Run deterministic tool").click(timeout=90_000)
        output = page.get_by_test_id("events")
        page.wait_for_function("element => element.innerText.includes('RUN_FINISHED')", arg=output.element_handle())
        records = output.inner_text().splitlines()
        assert records[0] == "RUN_STARTED" and records[-1] == "RUN_FINISHED"
        expected = ["TOOL_CALL_START call_phase0 double", 'TOOL_CALL_ARGS call_phase0 {"value": 21}',
                    "TOOL_CALL_END call_phase0", "TOOL_SNAPSHOT call_phase0 42"]
        assert sorted(records.index(event) for event in expected) == [records.index(event) for event in expected]
        return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", default="http://127.0.0.1:8430/agent/run")
    parser.add_argument("--browser")
    args = parser.parse_args()
    with httpx.stream("POST", args.server, json=RUN_INPUT, headers={"Accept": "text/event-stream"}) as response:
        print(response.status_code, response.headers.get("content-type"), verify_wire(response))
    if args.browser:
        print("browser:", verify_browser(args.browser))

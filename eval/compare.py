"""Run a single pass for one arm. A saved turn is never reissued."""
import argparse
import json
import sqlite3
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import httpx

QUESTIONS = [
    ["Matrice 400 最大信号有效距离"], ["Matrice 5T 最大信号有效距离"], ["Matrice 350 RTK 最大信号有效距离"],
    ["Matrice 400 和 Matrice 5T 的最大飞行时间分别是多少"], ["列出 Matrice 400 规格里图传的所有参数"],
    ["What is the maximum signal range of the Matrice 400?"], ["有什么文件"], ["你好"], ["你知道什么"],
    ["Matrice 400 的最大飞行时间是多少", "那 Matrice 5T 呢？"],
]


def agent_turn(client, db, thread, question):
    run_id = uuid4().hex
    events = []
    payload = {"runId": run_id, "threadId": thread,
               "messages": [{"id": uuid4().hex, "role": "user", "content": question}]}
    with client.stream("POST", "/agent/run", json=payload) as stream:
        stream.raise_for_status()
        for line in stream.iter_lines():
            if line.startswith("data:"):
                events.append(json.loads(line[5:]))
    end = next(e for e in events if e["type"] in {"RUN_ERROR", "RUN_FINISHED"})
    trace_event = next((e["value"] for e in events if e.get("name") == "workspace.trace"), {})
    mid = trace_event.get("messageId")
    row = db.execute("SELECT m.*,c.thread_id FROM messages m JOIN conversations c USING(conversation_id) "
                     "WHERE m.message_id=? AND c.thread_id=?", (mid, thread)).fetchone()
    if row is None:
        return {"run_id": run_id, "error": end.get("code", "missing_run_record"), "tool_calls": [], "trace": {}}
    trace = client.get(f"/conversations/{thread}/messages/{mid}/trace").raise_for_status().json()
    calls = trace["calls"]
    return {"run_id": run_id, "message_id": mid, "answer": row["content"],
            "raw_answer": calls[-1]["output"] if calls else None, "error": row["error"],
            "tool_calls": json.loads(row["tool_calls"]), "usage": json.loads(row["token_usage"] or "null"),
            "citations": json.loads(row["citations"]), "missing_citations": row["missing_citations"],
            "backend_latency_ms": row["latency_ms"], "model": row["model_returned"], "trace": trace}


def save(path, rows):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("arm", choices=["original", "document-centric", "top5"])
    parser.add_argument("url")
    parser.add_argument("db", type=Path)
    args = parser.parse_args()
    checkout = Path(__file__).resolve().parents[1]
    original = args.arm == "original"
    arm_root = checkout.with_name(checkout.name + "-original") if original else checkout
    port = 8014 if original else 8015
    if args.db.resolve() != arm_root / "data-4d/app.db" or args.url.rstrip("/") != f"http://127.0.0.1:{port}":
        raise ValueError("The evaluation endpoint and database must belong to the selected arm.")
    root = checkout / "results"
    root.mkdir(exist_ok=True)
    path = root / (args.arm + ".json")
    rows = json.loads(path.read_text()) if path.exists() else []
    with sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True) as db, httpx.Client(base_url=args.url, timeout=155) as client:
        db.row_factory = sqlite3.Row
        for case, turns in enumerate(QUESTIONS, 1):
            thread = next((r["thread"] for r in rows if r["case"] == case), uuid4().hex)
            if args.arm == "top5" and case == 10:
                if not any(r["case"] == 10 for r in rows):
                    rows.append({"case": 10, "turn": None, "thread": thread, "status": "N/A"})
                    save(path, rows)
                continue
            for turn, question in enumerate(turns, 1):
                if any(r["case"] == case and r["turn"] == turn for r in rows):
                    continue
                started = perf_counter()
                if args.arm == "top5":
                    result = client.post("/eval/top5", json={"question": question, "thread": thread}).raise_for_status().json()
                else:
                    result = agent_turn(client, db, thread, question)
                count = len(result["tool_calls"])
                result.update(case=case, turn=turn, thread=thread, question=question, owner_label=None,
                              tool_calls_this_run=count, latency_ms=round((perf_counter()-started)*1000),
                              factual_zero_tool=case in {1, 2, 3, 4, 5, 6, 10} and not result["error"] and count == 0)
                rows.append(result)
                save(path, rows)
                print(args.arm, case, turn, result["error"] or "complete", count, flush=True)


if __name__ == "__main__":
    main()

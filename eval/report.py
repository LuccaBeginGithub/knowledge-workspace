"""Render the measured results without invoking a model or assigning owner grades."""
import json
from collections import Counter
from html import escape
from pathlib import Path
from statistics import median

from backend.config import load_settings
from backend.ingestion.chunks import tokenizer
from backend.ingestion.indexes import EMBEDDING_REVISION

ROOT = Path(__file__).resolve().parents[1] / "results"
ARMS = ("top5", "original", "document-centric")


def table(headers, rows):
    return "\n".join("| " + " | ".join(str(v).replace("|", "&#124;").replace("\n", "<br>") for v in row) + " |"
                     for row in (headers, ["---"]*len(headers), *rows))


def measure(turns):
    calls = [call for t in turns for call in t["trace"]["calls"]]
    usages = [c["usage"] for c in calls if c["usage"] is not None]
    costs = [c for t in turns for c in t["billing"]["calls"]]
    return [len(turns), sum(not t["error"] for t in turns), sum(t["tool_calls_this_run"] for t in turns),
            sum(t.get("fixed_retrievals", 0) for t in turns), len(calls),
            sum(u["prompt_tokens"] for u in usages), sum(u["completion_tokens"] for u in usages),
            f"{len(usages)}/{len(calls)}", round(sum(t["latency_ms"] for t in turns)/1000, 2),
            round(median(t["latency_ms"] for t in turns)/1000, 2),
            f'{sum(c["usd"] for c in costs if c["usd"] is not None):.8f}',
            f'{sum(c["usd"] is not None for c in costs)}/{len(calls)}']


def main():
    data = {a: json.loads((ROOT / (a + ".json")).read_text()) for a in ARMS}
    turns = []
    for a, records in data.items():
        for r in records:
            case = f'Q{r["case"]}' + (f'.{r["turn"]}' if r["case"] == 10 and r["turn"] else "")
            if r.get("status") == "N/A":
                turns.append([case, a, "N/A"] + ["—"]*11)
                continue
            usage = r["usage"] or {}
            citations = Counter(c["status"] for c in r["citations"])
            bill = r["billing"]
            cost = f'{bill["known_usd"]:.8f}' if bill["complete"] else "unknown"
            turns.append([case, a, r["error"] or "answered", r["tool_calls_this_run"],
                          "YES" if r["factual_zero_tool"] else "—", r.get("fixed_retrievals", 0),
                          " → ".join(t["name"] for t in r["tool_calls"]) or "—", usage.get("prompt_tokens", "unknown"),
                          usage.get("completion_tokens", "unknown"), r["latency_ms"], cost,
                          f'{citations["verified"]}/{citations["unsupported"]}',
                          r["missing_citations"] if r["missing_citations"] is not None else "—",
                          r["owner_label"] or "pending"])
    turns.sort(key=lambda row: (int(row[0][1:].split(".")[0]), row[0], ARMS.index(row[1])))
    header = ["Turn", "Arm", "Outcome", "tool calls this run", "Factual answer with zero tool calls",
              "Fixed retrievals", "Tool path", "Input tokens", "Output tokens", "Latency ms", "USD",
              "Verified/unsupported citations", "Missing citation metric", "Owner label"]
    (ROOT / "merged.md").write_text("# Phase 4d comparison\n\n" + table(header, turns) + "\n")
    answers = []
    for d in data["document-centric"]:
        row = [f'Q{d["case"]}.{d["turn"]}', d["question"]]
        for arm in ARMS:
            r = next((t for t in data[arm] if (t["case"], t["turn"]) == (d["case"], d["turn"])), None)
            row.append("N/A" if r is None else escape(r["answer"] or f'Failed ({r["error"]})'))
        answers.append(row)
    (ROOT / "answers.md").write_text("# Delivered answers side by side\n\n" + table(["Turn", "Question", *ARMS], answers) + "\n")
    summary = []
    for window, predicate in (("Q1–Q9", lambda r: r["case"] < 10), ("Q10", lambda r: r["case"] == 10)):
        for a, records in data.items():
            selected = [r for r in records if r.get("status") != "N/A" and predicate(r)]
            if selected:
                summary.append([window, a, *measure(selected)])
    summary_md = table(["Cases", "Arm", "Turns", "Answered", "Tool calls", "Fixed retrievals", "LLM calls",
                        "Input tokens", "Output tokens", "Usage coverage", "Total sec", "Median sec",
                        "Known USD", "Cost coverage"], summary)
    (ROOT / "metrics.md").write_text("# Arm totals\n\n" + summary_md +
        "\n\nUsage and cost coverage count provider calls. Latency includes HTTP, response handling and run-record retrieval. "
        "Missing usage and charges are excluded from sums. Q10 follows its preceding turn. Fixed Top-5 has no history.\n")
    enc = tokenizer(load_settings().parameters["embedding"]["model"], EMBEDDING_REVISION)
    agent = data["document-centric"]
    sample = {}
    largest = {}
    for r in agent:
        assert all("version_id" not in m["content"] for c in r["trace"]["calls"] for m in c["messages"]
                   if m["role"] in ("system", "tool") and isinstance(m.get("content"), str))
        for result in r["trace"]["tool_results"]:
            name, body = result["name"], result["content"]
            sample.setdefault(name, {"source": f'live Q{r["case"]}.{r["turn"]}', "text": body})
            size = largest.setdefault(name, {"tokens": 0, "chars": 0, "lines": 0})
            for k, value in (("tokens", len(enc(body))), ("chars", len(body)), ("lines", len(body.splitlines()))):
                size[k] = max(size[k], value)
        if r["case"] in (1, 3, 5, 7):
            (ROOT / f'trace-Q{r["case"]}.json').write_text(json.dumps(r["trace"], ensure_ascii=False, indent=2))
    fixture = json.loads((ROOT / "fixture-tool-trace.json").read_text())
    for result in fixture["trace"]["tool_results"]:
        sample.setdefault(result["name"], {"source": "offline fixture", "text": result["content"]})
    prompt_tokens = {a: len(enc(data[a][0]["trace"]["calls"][0]["messages"][0]["content"])) for a in ARMS}
    prompt_tokens["inventory"] = len(enc(agent[0]["trace"]["calls"][0]["messages"][1]["content"]))
    (ROOT / "tool-samples.json").write_text(json.dumps({"samples": sample, "live_maxima": largest,
                                      "qwen_prompt_tokens": prompt_tokens}, ensure_ascii=False, indent=2))
    print(summary_md)
    print(json.dumps({"live_maxima": largest, "qwen_prompt_tokens": prompt_tokens}))


if __name__ == "__main__":
    main()

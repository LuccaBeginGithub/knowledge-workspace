"""Save offline tool transcripts and cap measurements outside the scored set."""
import json
import sys
from pathlib import Path

from backend.config import load_settings
from backend.ingestion.chunks import tokenizer
from backend.ingestion.indexes import EMBEDDING_REVISION


def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "tests"))
    from fixtures.document_trace import scripted_trace
    from test_agent import AgentTests
    from test_document_centric import DocumentToolsTests

    results = root / "results"
    results.mkdir(exist_ok=True)
    agent = AgentTests()
    agent.setUp()
    try:
        trace, requests = scripted_trace(agent.settings)
        assert trace["error"] is None
        (results / "fixture-tool-trace.json").write_text(json.dumps(
            {"trace": trace, "schemas": requests[0]["tools"]}, ensure_ascii=False, indent=2))
    finally:
        agent.doCleanups()

    case = DocumentToolsTests()
    case.setUp()
    try:
        tools = case.tools
        tools.encode = tokenizer(load_settings().parameters["embedding"]["model"], EMBEDDING_REVISION)
        rows = [case.hit(i) | {"content": f"manual > Section {i}\n\n" + " word"*251} for i in range(8)]
        search, issued = tools.chunks(rows, tools.limits["search_tokens"])
        case.md.write_text("".join(f"# Heading {i}\n\ntext\n\n" for i in range(84)))
        outline = tools.outline("manual")[0]
        case.md.write_text("# Table\n\n| Name | Value |\n| --- | --- |\n" +
                           "".join(f"| {i} | " + "x"*80 + " |\n" for i in range(95)))
        read = tools.read_section("manual", "Table")[0]
        assert search.endswith("(truncated)") and "offset=40" in outline and "(continues, offset=" in read
        measurements = {"search_tokens": len(tools.encode(search)), "issued_labels": len(issued),
                        "offered_hits": len(rows), "outline_tokens": len(tools.encode(outline)),
                        "outline_lines": len(outline.splitlines()), "read_chars": len(read)}
        (results / "boundary-audit.json").write_text(json.dumps(measurements, indent=2))
    finally:
        case.doCleanups()


if __name__ == "__main__":
    main()

import json
import re
from urllib.parse import quote, urlencode

LABEL = re.compile(r"\[([EC]\d+)\]|【([EC]\d+)】")


def missing_citations(answer):
    """1 when the delivered answer has no citation marker, 0 otherwise."""
    return int(LABEL.search(answer) is None)


def is_version_clarification(raw):
    try:
        return json.loads(raw) == {"clarification": "document_version"}
    except ValueError:
        return False


def answer_object(raw):
    try:
        output = json.loads(raw)
    except ValueError:
        return None
    if isinstance(output, dict) and isinstance(output.get("answer"), str) and isinstance(output.get("citations"), list):
        return output
    return None


def validated_answer(raw, evidence, kb_id, gap=None):
    """Preserve uncited conversation replies and check citations against this turn's evidence."""
    output = answer_object(raw)
    answer = output["answer"] if output is not None else raw
    declarations = output["citations"] if output else []
    markers = LABEL.findall(answer)
    if not markers and not declarations:
        return answer, []
    items = {f"C{n}": item for n, item in enumerate(declarations, 1)}
    by_evidence = {item["evidence_id"]: item for item in declarations
                   if isinstance(item, dict) and isinstance(item.get("evidence_id"), str)}
    for ascii_label, wide_label in markers:
        key = ascii_label or wide_label
        if key not in items:
            if output is None and key.startswith("E"):
                items[key] = {"evidence_id": key, "quoted_text": evidence.get(key, {}).get("content")}
            else:
                items[key] = by_evidence.get(key) if key.startswith("E") else None

    citations = []
    for identifier, item in items.items():
        citation = {"citation_id": identifier, "status": "unsupported", "link": None}
        citations.append(citation)
        if not isinstance(item, dict) or not isinstance(item.get("evidence_id"), str):
            continue
        actual = evidence.get(item["evidence_id"])
        quoted = item.get("quoted_text")
        if not actual or not isinstance(quoted, str) or not quoted.strip() or quoted not in actual["content"]:
            continue
        fields = {key: actual.get(key) for key in (
            "document_id", "version_id", "node_id", "section_id", "heading_path", "page_start", "page_end",
            "start_line", "end_line", "start_offset", "end_offset",
        )}
        if "source_spans" in actual or "source_spans" in item:
            fields["source_spans"] = actual.get("source_spans")
        if any(key in item and item[key] != value for key, value in fields.items()):
            continue
        query = urlencode({"kb_id": kb_id, "version_id": fields["version_id"]})
        document = quote(fields["document_id"], safe="")
        citation.update({key: actual[key] for key in ("document_title", "version_label") if key in actual})
        citation.update(fields | {"status": "verified", "quoted_text": quoted,
                                  "link": f"/api/source/{document}?{query}"})
    return answer, citations

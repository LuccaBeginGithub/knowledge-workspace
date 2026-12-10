import json
import re
from urllib.parse import quote, urlencode


def is_version_clarification(raw):
    try:
        return json.loads(raw) == {"clarification": "document_version"}
    except ValueError:
        return False


def answer_object(raw):
    source = raw.strip()
    decoder = json.JSONDecoder()
    for match in re.finditer(r'\{\s*"(?:answer|citations)"\s*:', source):
        try:
            output, _ = decoder.raw_decode(source, match.start())
        except ValueError:
            continue
        if isinstance(output.get("answer"), str) and isinstance(output.get("citations"), list):
            return output
    return None


def validated_answer(raw, evidence, kb_id, gap):
    output = answer_object(raw)
    if output is None:
        items = []
        ids = {}

        def cite(match):
            key = match[1]
            if key not in ids:
                ids[key] = len(items) + 1
                items.append({"evidence_id": key, "quoted_text": evidence.get(key, {}).get("content")})
            return f"[C{ids[key]}]"

        output = {"answer": re.sub(r"(?:\[|【)(E\d+)(?:\]|】)", cite, raw), "citations": items}

    citations = []
    for number, item in enumerate(output["citations"], 1):
        identifier = f"C{number}"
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
            "start_line", "end_line",
        )}
        if any(key in item and item[key] != value for key, value in fields.items()):
            continue
        query = urlencode({"kb_id": kb_id, "version_id": fields["version_id"]})
        document = quote(fields["document_id"], safe="")
        citation.update(fields | {"status": "verified", "quoted_text": quoted,
                                  "link": f"/api/source/{document}?{query}"})
    answer = output["answer"].strip()
    verified = {item["citation_id"] for item in citations if item["status"] == "verified"}
    # The answer and its markers are plain text. Links exist only in verified records.
    labels = set(re.findall(r"\[(C\d+)\]", answer))
    for label in sorted(labels - {item["citation_id"] for item in citations}):
        citations.append({"citation_id": label, "status": "unsupported", "link": None})
    if not verified.intersection(labels):
        return gap, citations
    return answer, citations

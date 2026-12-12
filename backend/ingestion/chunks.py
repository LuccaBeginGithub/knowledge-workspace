import re
from functools import lru_cache, partial
from itertools import accumulate, pairwise
from uuid import NAMESPACE_URL, uuid5

from llama_index.core import Document
from llama_index.core.node_parser import MarkdownNodeParser, SentenceSplitter
from llama_index.core.schema import NodeRelationship, TextNode

from backend.ingestion.jobs import IngestionError
from backend.ingestion.readers import headings
from backend.ingestion.reader_tables import table_spans
from backend.retrieval.sections import parse_markdown_sections

HEADING_SEPARATOR = "\x1f"
PAGE = re.compile(r"^<!-- page: (\d+) -->$", re.M)
CONTINUATION = re.compile(r"<!-- source-page: (\d+) -->")


@lru_cache(maxsize=2)
def tokenizer(model, revision):
    from transformers import AutoTokenizer
    return partial(AutoTokenizer.from_pretrained(model, revision=revision).encode, add_special_tokens=False)


def _table_chunks(lines, splitter, count, budget):
    header = "\n".join(lines[:2])
    rows = []
    for row in lines[2:]:
        if count(header + "\n" + row) <= budget:
            if rows and count("\n".join([header, *rows, row])) > budget:
                yield "\n".join([header, *rows])
                rows.clear()
            rows.append(row)
            continue

        if rows:
            yield "\n".join([header, *rows])
            rows.clear()
        cells = re.split(r"(?<!\\)\|", row.strip().removeprefix("|").removesuffix("|"))
        label, *values = cells
        if not label.strip():
            raise IngestionError("An oversized table row has no label to preserve.")
        for index, value in enumerate(values):
            if not value.strip():
                continue
            empty = [""] * len(values)
            shell = header + "\n| " + " | ".join([label.strip(), *empty]) + " |"
            available = budget - count(shell) - 2
            if available <= 0:
                raise IngestionError("A table header and row label exceed the chunk size.")
            row_splitter = SentenceSplitter(chunk_size=available, chunk_overlap=0, tokenizer=splitter)
            for part in row_splitter.split_text(value.strip()):
                empty[index] = part
                fragment = header + "\n| " + " | ".join([label.strip(), *empty]) + " |"
                if count(fragment) > budget:
                    raise IngestionError("A labelled table fragment exceeds the chunk size.")
                yield fragment
    if rows:
        yield "\n".join([header, *rows])


def _split_section(text, sentence, encode, size):
    if len(encode(text)) <= size:
        yield text
        return
    spans = table_spans(text)
    if not spans:
        yield from sentence.split_text(text)
        return
    lines = text.splitlines()
    start = 0
    for begin, end in spans:
        prose = "\n".join(lines[start:begin]).strip()
        if prose:
            yield from sentence.split_text(prose)
        table = "\n".join(lines[begin:end])
        if len(encode(table)) <= size:
            yield table
        else:
            yield from _table_chunks(lines[begin:end], encode, lambda value: len(encode(value)), size)
        start = end
    prose = "\n".join(lines[start:]).strip()
    if prose:
        yield from sentence.split_text(prose)


def _provenance(canonical, piece, lower_bound, upper_bound):
    start = canonical.find(piece, lower_bound, upper_bound)
    if start < 0 or canonical.find(piece, start + 1, upper_bound) >= 0:
        return None, None, None, None
    end = start + len(piece)
    pages = [int(match.group(1)) for match in PAGE.finditer(canonical[:start])]
    inner = [int(match.group(1)) for match in PAGE.finditer(piece)]
    continuation = [int(match.group(1)) for match in CONTINUATION.finditer(piece)]
    preceding = [] if PAGE.match(piece) else pages[-1:]
    known = preceding + inner + continuation
    page_start = min(known) if known else None
    page_end = max(known) if known else None
    return start, end, page_start, page_end


def chunk_prefix(title, path):
    return " > ".join([title, *path[-3:]]) + "\n\n"


def build_chunks(canonical, metadata, config, encode):
    _, separator, body = canonical[4:].partition("\n---\n") if canonical.startswith("---\n") else ("", "", "")
    body = body if separator else canonical
    source = Document(id_=metadata["document_id"], text=body)
    size = config["chunk_size"]
    by_sentence = config.get("chunking_strategy") == "sentence"
    if by_sentence:
        sections = [(body, [])]
        headings_by_line = parse_markdown_sections(canonical, metadata["version_id"])
    else:
        sections = list(markdown_sections(source))
    nodes = []
    cursor = len(canonical) - len(body)
    prefix = partial(chunk_prefix, metadata["title"])

    for text, path in sections:
        start = canonical.find(text, cursor)
        end = start + len(text) if start >= 0 else 0
        if end:
            cursor = end
        paths = [item.heading_path for item in headings_by_line] if by_sentence else [path]
        reserve = max((len(encode(prefix(p))) for p in paths), default=len(encode(prefix([]))))
        available = size - reserve
        if available <= config["chunk_overlap"]:
            raise IngestionError("The document title and headings leave insufficient chunk space.")
        sentence = SentenceSplitter(chunk_size=available, chunk_overlap=config["chunk_overlap"], tokenizer=encode)
        pieces = sentence.split_text(text) if by_sentence else _split_section(text, sentence, encode, available)
        for piece in pieces:
            if len(encode(piece)) > size:
                raise IngestionError("A chunk exceeds the index token limit.")
            offset, stop, page_start, page_end = _provenance(canonical, piece, max(start, 0), end)
            if by_sentence:
                line = canonical.count("\n", 0, offset) if offset is not None else -1
                path = next((section.heading_path for section in reversed(headings_by_line)
                             if section.start_line <= line < section.end_line), [])
            visible_body = CONTINUATION.sub("", PAGE.sub("", piece)).strip()
            if not visible_body:
                continue
            indexed = prefix(path) + visible_body
            if len(encode(indexed)) > size:
                raise IngestionError("The prefixed chunk exceeds the configured token limit.")
            index = len(nodes)
            node_id = str(uuid5(NAMESPACE_URL, f'{config["index_config_id"]}/{metadata["version_id"]}/{index}'))
            nodes.append(TextNode(
                id_=node_id, text=indexed,
                metadata=metadata | {
                    **({"raw_body": piece} if offset is None else {}),
                    "heading_path": path, "chunk_index": index,
                    "start_offset": offset, "end_offset": stop, "page_start": page_start, "page_end": page_end,
                    "index_config_id": config["index_config_id"], "previous_node_id": None, "next_node_id": None,
                },
                relationships={NodeRelationship.SOURCE: source.as_related_node_info()},
            ))
    for before, after in pairwise(nodes):
        before.metadata["next_node_id"] = after.id_
        after.metadata["previous_node_id"] = before.id_
    for before, after in pairwise(nodes):
        before.relationships[NodeRelationship.NEXT] = after.as_related_node_info()
        after.relationships[NodeRelationship.PREVIOUS] = before.as_related_node_info()
    for node in nodes:
        node.excluded_embed_metadata_keys = list(node.metadata)
    if not nodes:
        raise IngestionError("The parsed document produced no chunks.")
    return nodes


def markdown_sections(source):
    parser = MarkdownNodeParser(header_path_separator=HEADING_SEPARATOR, include_prev_next_rel=False)
    for section in parser.get_nodes_from_documents([source]):
        text = section.text
        path = [part for part in section.metadata["header_path"].split(HEADING_SEPARATOR) if part]
        title = headings(text.splitlines()[0])
        if title:
            path.append(title[0][1])
        yield text, path


def table_header_warnings(canonical, nodes):
    lines = canonical.splitlines(keepends=True)
    positions = list(accumulate(map(len, lines), initial=0))
    warnings = []
    for start, end in table_spans(canonical):
        header = lines[start].strip()
        rows = [line.strip() for line in lines[start + 2:end]]
        if not rows:
            continue
        for node in nodes:
            left, right = node.metadata["start_offset"], node.metadata["end_offset"]
            overlap = left is not None and right is not None and left < positions[end] and right > positions[start + 2]
            if header not in node.text and (overlap or any(row and row in node.text for row in rows)):
                warnings.append({"chunk_index": node.metadata["chunk_index"], "table_line": start,
                                 "message": "A table fragment is missing its header."})
    return warnings

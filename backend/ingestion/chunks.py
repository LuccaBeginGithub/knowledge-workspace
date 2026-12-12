import re
from functools import lru_cache, partial
from itertools import accumulate, pairwise
from uuid import NAMESPACE_URL, uuid5

from llama_index.core import Document
from llama_index.core.node_parser import MarkdownNodeParser, SentenceSplitter
from llama_index.core.schema import NodeRelationship, TextNode

from backend.ingestion.image_text import IndexText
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
    for row_index, row in enumerate(lines[2:], 2):
        if count(header + "\n" + row) <= budget:
            if rows and count("\n".join([header, *rows, row])) > budget:
                yield "\n".join([header, *rows]), row_index - len(rows)
                rows.clear()
            rows.append(row)
            continue

        if rows:
            yield "\n".join([header, *rows]), row_index - len(rows)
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
                yield fragment, None
    if rows:
        yield "\n".join([header, *rows]), len(lines) - len(rows)


def _split_section(text, sentence, encode, size, by_sentence):
    if not by_sentence and len(encode(text)) <= size:
        yield text, []
        return
    spans = [] if by_sentence else table_spans(text)
    if not spans:
        yield from ((part, []) for part in sentence.split_text(text))
        return
    lines = text.splitlines()
    positions = list(accumulate(map(len, text.splitlines(keepends=True)), initial=0))
    start = 0
    for begin, end in spans:
        prose = "\n".join(lines[start:begin]).strip()
        if prose:
            yield from ((part, []) for part in sentence.split_text(prose))
        table = "\n".join(lines[begin:end])
        if len(encode(table)) <= size:
            yield table, []
        else:
            for fragment, first_row in _table_chunks(lines[begin:end], encode, lambda value: len(encode(value)), size):
                ranges = []
                if first_row is not None:
                    header, after_header = positions[begin], positions[begin + 2]
                    rows = positions[begin + first_row]
                    stop = rows + len(fragment) - (after_header - header)
                    ranges = [(header, stop)] if rows == after_header else [(header, after_header), (rows, stop)]
                yield fragment, ranges
        start = end
    prose = "\n".join(lines[start:]).strip()
    if prose:
        yield from ((part, []) for part in sentence.split_text(prose))


def _unique_range(text, piece, lower_bound, upper_bound):
    start = text.find(piece, lower_bound, upper_bound)
    if start < 0 or text.find(piece, start + 1, upper_bound) >= 0:
        return []
    return [(start, start + len(piece))]


def _page_range(text, ranges):
    pages = []
    for start, end in ranges:
        piece = text[start:end]
        if not PAGE.match(piece):
            preceding = PAGE.findall(text, 0, start)
            pages.extend(map(int, preceding[-1:]))
        pages.extend(map(int, PAGE.findall(piece)))
        pages.extend(map(int, CONTINUATION.findall(piece)))
    return min(pages, default=None), max(pages, default=None)


def chunk_prefix(title, path):
    return " > ".join([title, *path[-3:]]) + "\n\n"


def build_chunks(canonical, metadata, config, encode):
    projection = IndexText.from_markdown(canonical)
    index_text = projection.text
    _, separator, body = index_text[4:].partition("\n---\n") if index_text.startswith("---\n") else ("", "", "")
    body = body if separator else index_text
    source = Document(id_=metadata["document_id"], text=body)
    size = config["chunk_size"]
    by_sentence = config.get("chunking_strategy") == "sentence"
    if by_sentence:
        sections = [(body, [])]
        headings_by_line = parse_markdown_sections(index_text, metadata["version_id"])
    else:
        sections = list(markdown_sections(source))
    nodes = []
    cursor = len(index_text) - len(body)
    prefix = partial(chunk_prefix, metadata["title"])

    for text, path in sections:
        start = index_text.find(text, cursor)
        end = start + len(text) if start >= 0 else 0
        if end:
            cursor = end
        paths = [item.heading_path for item in headings_by_line] if by_sentence else [path]
        reserve = max((len(encode(prefix(p))) for p in paths), default=len(encode(prefix([]))))
        available = size - reserve
        if available <= config["chunk_overlap"]:
            raise IngestionError("The document title and headings leave insufficient chunk space.")
        sentence = SentenceSplitter(chunk_size=available, chunk_overlap=config["chunk_overlap"], tokenizer=encode)
        pieces = _split_section(text, sentence, encode, available, by_sentence)
        for piece, table_ranges in pieces:
            if len(encode(piece)) > size:
                raise IngestionError("A chunk exceeds the index token limit.")
            ranges = [(start + left, start + right) for left, right in table_ranges] if start >= 0 else []
            if not ranges or "".join(index_text[a:b] for a, b in ranges) != piece:
                ranges = _unique_range(index_text, piece, max(start, 0), end)
            offset = ranges[0][0] if ranges else None
            page_start, page_end = _page_range(index_text, ranges)
            if by_sentence:
                line = index_text.count("\n", 0, offset) if offset is not None else -1
                path = next((section.heading_path for section in reversed(headings_by_line)
                             if section.start_line <= line < section.end_line), [])
            visible_body = CONTINUATION.sub("", PAGE.sub("", piece)).strip()
            if not visible_body:
                continue
            indexed = prefix(path) + visible_body
            if len(encode(indexed)) > size:
                raise IngestionError("The prefixed chunk exceeds the configured token limit.")
            index = len(nodes)
            identity = f'{config["index_config_id"]}/{metadata["version_id"]}/{index}'
            if projection.cuts:
                # Old citations must not resolve to a different passage at the same ordinal.
                identity += "/omit-image-data-v1"
            node_id = str(uuid5(NAMESPACE_URL, identity))
            spans = [span for left, right in ranges for span in projection.source_ranges(left, right)]
            offset, stop = (spans[0][0], spans[-1][1]) if spans else (None, None)
            nodes.append(TextNode(
                id_=node_id, text=indexed,
                metadata=metadata | {
                    **({"raw_body": piece} if offset is None else {}),
                    **({"source_spans": spans} if len(spans) > 1 else {}),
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
        header = IndexText.from_markdown(lines[start].strip()).text
        rows = [IndexText.from_markdown(line.strip()).text for line in lines[start + 2:end]]
        if not rows:
            continue
        for node in nodes:
            left, right = node.metadata["start_offset"], node.metadata["end_offset"]
            overlap = left is not None and right is not None and left < positions[end] and right > positions[start + 2]
            if header not in node.text and (overlap or any(row and row in node.text for row in rows)):
                warnings.append({"chunk_index": node.metadata["chunk_index"], "table_line": start,
                                 "message": "A table fragment is missing its header."})
    return warnings

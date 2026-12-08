import re
from functools import lru_cache, partial
from itertools import pairwise
from uuid import NAMESPACE_URL, uuid5

from llama_index.core import Document
from llama_index.core.node_parser import MarkdownNodeParser, SentenceSplitter
from llama_index.core.schema import NodeRelationship, TextNode

from backend.ingestion.jobs import IngestionError
from backend.ingestion.readers import headings
from backend.ingestion.reader_tables import table_spans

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


def build_chunks(canonical, metadata, config, encode):
    _, separator, body = canonical[4:].partition("\n---\n") if canonical.startswith("---\n") else ("", "", "")
    body = body if separator else canonical
    source = Document(id_=metadata["document_id"], text=body)
    parser = MarkdownNodeParser(header_path_separator=HEADING_SEPARATOR, include_prev_next_rel=False)
    size = config["chunk_size"]
    sentence = SentenceSplitter(chunk_size=size, chunk_overlap=config["chunk_overlap"], tokenizer=encode)
    nodes = []
    cursor = len(canonical) - len(body)
    for section in parser.get_nodes_from_documents([source]):
        text = section.text
        start = canonical.find(text, cursor)
        end = start + len(text) if start >= 0 else 0
        if end:
            cursor = end
        path = section.metadata["header_path"].strip(HEADING_SEPARATOR).split(HEADING_SEPARATOR)
        path = [part for part in path if part]
        title = headings(text.splitlines()[0])
        if title:
            path.append(title[0][1])
        for piece in _split_section(text, sentence, encode, size):
            if len(encode(piece)) > size:
                raise IngestionError("A chunk exceeds the index token limit.")
            offset, stop, page_start, page_end = _provenance(canonical, piece, max(start, 0), end)
            index = len(nodes)
            node_id = str(uuid5(NAMESPACE_URL, f'{config["index_config_id"]}/{metadata["version_id"]}/{index}'))
            nodes.append(TextNode(
                id_=node_id, text=piece,
                metadata=metadata | {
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

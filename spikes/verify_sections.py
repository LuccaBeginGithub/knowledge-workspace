from functools import partial
from itertools import count, pairwise
from statistics import median

from llama_index.core import Document
from llama_index.core.node_parser import MarkdownNodeParser, SentenceSplitter
from llama_index.core.schema import NodeRelationship
from markdown_it import MarkdownIt
from transformers import AutoTokenizer

from spikes.model_settings import MODEL, REVISION


LONG_LINE = "".join(
    f"第 {number:02d} 条记录描述充电和存储。 Entry {number:02d} describes charging and storage. "
    for number in range(1, 41)
).strip()
FIXTURE = "\n".join([
    "# 使用说明 / Guide", "", "本指南介绍设备。 This guide describes the device.", "",
    "## 规格 / Specs", "", "| 项目 | 值 |", "| --- | --- |", "| 电池 | 可拆卸 |", "",
    "### 详情 / Details", "", LONG_LINE, "",
    "## 规格 / Specs", "", "第二个规格章节。 A separate specification section.", "",
    "# 维护 / Maintenance", "", "请定期维护。 Perform maintenance regularly.",
])
EXPECTED_RANGES = [(0, 18), (4, 14), (10, 14), (14, 18), (18, 21)]


def section_ranges(markdown):
    tokens = MarkdownIt().enable("table").parse(markdown)
    headings = [
        (token.map, int(token.tag[1]), tokens[index + 1].content)
        for index, token in enumerate(tokens) if token.type == "heading_open"
    ]
    ranges = [
        (start, next((next_map[0] for next_map, next_level, _ in headings[index + 1:]
                      if next_level <= level), len(markdown.splitlines())))
        for index, ((start, _), level, _) in enumerate(headings)
    ]
    return headings, ranges


def node_links(node):
    return tuple(node.relationships[key].node_id if key in node.relationships else None
                 for key in (NodeRelationship.PREVIOUS, NodeRelationship.NEXT))


def expected_links(nodes):
    ids = [None, *(node.node_id for node in nodes), None]
    return list(zip(ids[:-2], ids[2:]))


def connect_in_reading_order(nodes):
    for node in nodes:
        node.relationships.pop(NodeRelationship.PREVIOUS, None)
        node.relationships.pop(NodeRelationship.NEXT, None)
    for left, right in pairwise(nodes):
        left.relationships[NodeRelationship.NEXT] = right.as_related_node_info()
        right.relationships[NodeRelationship.PREVIOUS] = left.as_related_node_info()


def verify():
    headings, ranges = section_ranges(FIXTURE)
    assert ranges == EXPECTED_RANGES
    for ((start, _), _, title), (begin, end) in zip(headings, ranges):
        assert title in FIXTURE.splitlines()[begin:end][0] and start == begin
    print("heading maps and section ranges (zero-based half-open):", headings, ranges)

    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION, local_files_only=True)
    encode = partial(tokenizer.encode, add_special_tokens=False)
    section_ids = count()
    parser = MarkdownNodeParser(id_func=lambda _, __: f"S{next(section_ids)}")
    sections = parser.get_nodes_from_documents([Document(text=FIXTURE, id_="fixture")])
    for index, section in enumerate(sections):
        section.metadata["section_index"] = index
    assert list(map(node_links, sections)) == expected_links(sections)
    print("Markdown parser:", [(section.node_id, section.metadata, node_links(section)) for section in sections])

    for size in (256, 512):
        splitter = SentenceSplitter(chunk_size=size, chunk_overlap=32, tokenizer=encode,
                                    id_func=lambda index, section: f"{section.node_id}.{index}")
        chunks = splitter.get_nodes_from_documents(sections)
        print("SentenceSplitter:", size, [
            (chunk.node_id, chunk.metadata["section_index"], node_links(chunk)) for chunk in chunks
        ])
        expected = expected_links(chunks)
        gaps = [(index, live, wanted) for index, (live, wanted) in enumerate(zip(map(node_links, chunks), expected))
                if live != wanted]
        print("raw relationship mismatches:", gaps)
        for same_section in (True, False):
            pairs = [(left, right) for left, right in pairwise(chunks)
                     if (left.metadata["section_index"] == right.metadata["section_index"]) == same_section]
            print("same section:", same_section, "edges:", len(pairs),
                  "previous correct:", sum(node_links(right)[0] == left.node_id for left, right in pairs),
                  "next correct:", sum(node_links(left)[1] == right.node_id for left, right in pairs))
        connect_in_reading_order(chunks)
        assert list(map(node_links, chunks)) == expected
        counts = [len(tokenizer(chunk.text, add_special_tokens=False).input_ids) for chunk in chunks]
        assert max(counts) <= size
        print("retokenized chunks:", counts, "min / median / max:", min(counts), median(counts), max(counts))
        print("recomputed links match:", True)


if __name__ == "__main__":
    verify()

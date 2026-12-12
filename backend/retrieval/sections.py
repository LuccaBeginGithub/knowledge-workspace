import re
from dataclasses import dataclass
from itertools import accumulate
from uuid import NAMESPACE_URL, uuid5

from markdown_it import MarkdownIt

from backend.retrieval.scope import RetrievalError

MARKDOWN = MarkdownIt().enable("table")
PAGE = re.compile(r"(?m)^<!-- page: (\d+) -->\s*$")
ROW_PAGE = re.compile(r"<!-- source-page: (\d+) -->")


@dataclass(frozen=True)
class Section:
    section_id: str
    title: str
    level: int
    heading_path: list[str]
    start_line: int
    end_line: int


def _body(lines):
    if lines and lines[0].strip() == "---":
        for index, line in enumerate(lines[1:], 1):
            if line.strip() == "---":
                return index + 1
    return 0


def markdown_tokens(markdown):
    lines = markdown.splitlines(keepends=True)
    start = _body(lines)
    return start, MARKDOWN.parse("".join(lines[start:]))


def parse_markdown_sections(markdown: str, version_id: str, *, source_lines=None) -> list[Section]:
    start, tokens = markdown_tokens(markdown)
    line_count = len(markdown.splitlines())
    headings = [(start + token.map[0], int(token.tag[1:]), tokens[index + 1].content)
                for index, token in enumerate(tokens) if token.type == "heading_open"]
    sections = []
    stack = []
    for index, (position, level, title) in enumerate(headings):
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
        end = next((text_line for text_line, next_level, _ in headings[index + 1:] if next_level <= level), line_count)
        anchor_line = source_lines[position] if source_lines else position
        sections.append(Section(uuid5(NAMESPACE_URL, f"{version_id}/{anchor_line}").hex,
                                title, level, [value for _, value in stack], position, end))
    return sections


def pdf_page_section(markdown, page):
    starts = [(index, int(marker[0])) for index, line in enumerate(markdown.splitlines())
              if (marker := PAGE.findall(line))]
    for position, (start, number) in enumerate(starts):
        if number == page:
            end = starts[position + 1][0] if position + 1 < len(starts) else len(markdown.splitlines())
            return Section("", "", 0, [], start, end)
    raise RetrievalError("No parsed text is available for that PDF page.")


def read_page(markdown, *, section=None, offset=0, limit=12000):
    lines = markdown.splitlines(keepends=True)
    absolute_start = section.start_line if section else 0
    selected = lines[absolute_start:section.end_line] if section else lines
    text = "".join(selected)
    if not 0 <= offset <= len(text):
        raise RetrievalError("Read offset is out of range.")
    positions = list(accumulate(map(len, selected), initial=0))
    start = _body(selected) if not section else 0
    ends = {len(text)}
    for token in MARKDOWN.parse("".join(selected[start:])):
        if token.map and token.type in {"paragraph_open", "tr_open", "heading_open", "fence",
                                       "code_block", "html_block", "list_item_open"}:
            ends.add(positions[start + token.map[1]])
    if start:
        ends.add(positions[start])
    # Include separator lines with the preceding block.
    ends = {positions[next((n for n in range(i, len(selected)) if selected[n].strip()), len(selected))]
            for i, position in enumerate(positions) if position in ends}
    if offset and offset not in ends:
        raise RetrievalError("Read offset must be a previous next_offset.")
    stop = max((end for end in ends if offset < end <= offset + limit), default=offset)
    if stop == offset and offset < len(text):
        raise RetrievalError("A paragraph or table row exceeds this read limit.")
    content = text[offset:stop]
    line_start = absolute_start + text[:offset].count("\n")
    line_end = line_start + len(content.splitlines())
    before = "".join(lines[:absolute_start]) + text[:offset]
    previous = PAGE.findall(before)
    pages = ([] if PAGE.match(content) else previous[-1:]) + PAGE.findall(content) + ROW_PAGE.findall(content)
    return {"content": content, "start_line": line_start, "end_line": line_end,
            "page_start": min(map(int, pages), default=None), "page_end": max(map(int, pages), default=None),
            "has_more": stop < len(text), "next_offset": stop if stop < len(text) else None}

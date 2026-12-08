import re
from html import escape

from markdown_it import MarkdownIt


GROUP = '[class*="specs-parameter-wrap"]'
ROW = 'ul[class*="detailed-parameter-list"]'
INLINE_ESCAPE = re.compile(r"([\\|`*_\[\]~])")


def spec_text(cell):
    for tag in cell.select("br"):
        tag.replace_with("\n")
    for tag in cell.select("div, p, li"):
        tag.append("\n")
    return cell.get_text().strip()


def markdown_cell(text):
    return INLINE_ESCAPE.sub(r"\\\1", escape(text, quote=False)).replace("\n", "<br>")


def dji_specs(soup, url, include_url_in_text):
    groups = soup.select(GROUP)
    if not groups or soup.html.get("lang") != "zh-CN":
        raise ValueError("expected a Chinese DJI spec page with parameter lists")
    blocks = []
    for group in groups:
        lines = [f"### {group.h3.get_text(strip=True)}", "", "| 项目 | 值 |", "| --- | --- |"]
        for row in group.select(ROW):
            label, value = row.find_all("li", recursive=False)
            lines.append(f"| {markdown_cell(spec_text(label))} | {markdown_cell(spec_text(value))} |")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks), {"URL": url}


def table_spans(markdown):
    return [token.map for token in MarkdownIt().enable("table").parse(markdown)
            if token.type == "table_open"]


def table_contents(markdown):
    tokens = MarkdownIt().enable("table").parse(markdown)
    tables = []
    for index, token in enumerate(tokens):
        if token.type == "table_open":
            tables.append([])
        elif token.type == "tr_open":
            tables[-1].append([])
        elif token.type in ("td_open", "th_open"):
            cells = tokens[index + 1].children
            tables[-1][-1].append("".join("\n" if cell.content == "<br>" else cell.content for cell in cells))
    return tables


def merge_issue_tables(pages, continuation_pairs):
    result = {number: markdown.splitlines() for number, markdown in pages.items()}
    for start, continuation in continuation_pairs:
        if continuation != start + 1:
            raise ValueError("expected consecutive pages")
        _, first_end = table_spans(pages[start])[-1]
        continuation_begin, continuation_end = table_spans(pages[continuation])[0]
        first_table = table_contents(pages[start])[-1]
        continuation_table = table_contents(pages[continuation])[0]
        if first_table[0][0] != "模块" or not all(len(row) == 3 for row in continuation_table):
            raise ValueError("unexpected issue table shape")
        fragment = result[continuation][continuation_begin:continuation_end]
        # GFM treats the first data row of this unheaded fragment as its header.
        body_rows = fragment[:1] + fragment[2:]
        marker = f"<!-- source-page: {continuation} -->"
        result[start][first_end:first_end] = [row.replace("|", f"| {marker}", 1) for row in body_rows]
        del result[continuation][continuation_begin:continuation_end]
    return "\n\n".join(
        f"<!-- page: {number} -->\n\n" + "\n".join(lines).strip()
        for number, lines in result.items()
    )

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from markdown_it import MarkdownIt

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.ingestion.reader_tables import dji_specs, merge_issue_tables, table_contents

SPEC_URLS = [
    "https://enterprise.dji.com/cn/matrice-4-series/specs",
    "https://enterprise.dji.com/cn/dock-2/specs",
]
PAGE_BREAK = "<!-- page break -->"


def markdown_summary(markdown):
    tokens = MarkdownIt().enable("table").parse(markdown)
    table_rows = []
    headings = Counter()
    for token in tokens:
        if token.type == "table_open":
            table_rows.append(0)
        elif token.type == "tr_open":
            table_rows[-1] += 1
        elif token.type == "heading_open":
            headings[token.tag] += 1
    return {"table_rows_including_header": table_rows, "heading_levels": dict(headings)}


def table_headers(markdown):
    tokens = MarkdownIt().enable("table").parse(markdown)
    return [tokens[index + 1].content[:30] for index, token in enumerate(tokens)
            if token.type == "th_open" and tokens[index - 1].type == "tr_open"]


def browser_specs(browser):
    baseline = {}
    for javascript in (False, True):
        with browser.new_context(locale="zh-CN", java_script_enabled=javascript) as context:
            for url in SPEC_URLS:
                page = context.new_page()
                response = page.goto(url, wait_until="domcontentloaded")
                page.locator('ul[class*="detailed-parameter-list"]').first.wait_for()
                groups = page.evaluate("""() => Object.fromEntries(
                    [...document.querySelectorAll('[class*="specs-parameter-wrap"]')]
                        .map(group => [group.querySelector('h3').innerText,
                            group.querySelectorAll('ul[class*="detailed-parameter-list"]').length])
                )""")
                rows = page.locator('ul[class*="detailed-parameter-list"]').evaluate_all(
                    "rows => rows.map(row => [...row.children].map(cell => cell.innerText.trim()))"
                )
                if not javascript:
                    baseline[url] = rows
                differences = [
                    {"static": static, "rendered": rendered}
                    for static, rendered in zip(baseline[url], rows)
                    if static != rendered
                ]
                print(json.dumps({
                    "browser": "Chromium",
                    "javascript": javascript,
                    "url": page.url,
                    "status": response.status,
                    "language": page.locator("html").get_attribute("lang"),
                    "html_tables": page.locator('table, [role="table"]').count(),
                    "rows": len(rows),
                    "groups": groups,
                    "first_label_and_value": rows[0],
                    "matches_static_baseline": rows == baseline[url],
                    "changed_rows": differences,
                }, ensure_ascii=False))
    return baseline


def reader_summary(markdown, expected_rows):
    tokens = MarkdownIt().parse(markdown)
    labels = [tokens[index + 1].content for index, token in enumerate(tokens)
              if token.type == "heading_open" and token.tag == "h4"]
    summary = markdown_summary(markdown)
    summary["ordered_h4_labels_match"] = labels == [row[0] for row in expected_rows]
    label, value = expected_rows[0]
    summary["first_label_and_value_present"] = label in markdown and value.splitlines()[0] in markdown
    return summary


def verify_web():
    from llama_index.readers.web import AsyncWebPageReader, BeautifulSoupWebReader, SimpleWebPageReader
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright, playwright.chromium.launch() as browser:
        baseline = browser_specs(browser)

    readers = [
        SimpleWebPageReader(html_to_text=True, timeout=30, fail_on_error=True),
        AsyncWebPageReader(html_to_text=True, timeout=30, fail_on_error=True),
        BeautifulSoupWebReader(),
    ]
    for reader in readers:
        for url in SPEC_URLS:
            try:
                documents = reader.load_data([url])
            except Exception as error:
                response = getattr(error, "response", None)
                print(type(reader).__name__, url, type(error).__name__, getattr(response, "status_code", None))
                continue
            print(type(reader).__name__, url, [reader_summary(doc.text, baseline[url]) for doc in documents])

    reader = BeautifulSoupWebReader(website_extractor={"enterprise.dji.com": dji_specs})
    for url, expected in baseline.items():
        (document,) = reader.load_data([url])
        tables = table_contents(document.text)
        rows = [row for table in tables for row in table[1:]]
        normalize = lambda cell: "".join(cell.split())
        differences = [(index, actual, wanted) for index, (actual, wanted) in enumerate(zip(rows, expected))
                       if list(map(normalize, actual)) != list(map(normalize, wanted))]
        print("DJI extractor:", url, len(tables), len(rows), "cell differences:", differences[:10])
        assert len(rows) == len(expected) and not differences


def verify_pdf(path):
    from llama_index.readers.docling import DoclingReader

    converted = []

    def capture_document(doc, file_path):
        converted.append(doc)
        return str(file_path)

    reader = DoclingReader(
        md_export_kwargs={"image_placeholder": "", "page_break_placeholder": PAGE_BREAK},
        id_func=capture_document,
    )
    (export,) = reader.load_data(path)
    (document,) = converted
    print("pages:", sorted(document.pages))
    print("Markdown:", markdown_summary(export.text))
    print("page separators:", export.text.count(PAGE_BREAK))
    print("tables:", [
        {"pages": [prov.page_no for prov in table.prov],
         "rows": table.data.num_rows, "cols": table.data.num_cols}
        for table in document.tables
    ])
    separated_pages = [part.strip() for part in export.text.split(PAGE_BREAK)]
    numbered_pages = []
    pages = {}
    for page in sorted(document.pages):
        page_content = document.export_to_markdown(page_no=page, image_placeholder="")
        pages[page] = page_content
        numbered_pages.append(f"<!-- page: {page} -->\n\n{page_content}")
        print("page:", page, markdown_summary(page_content), "first header cells:",
              table_headers(page_content))
        if page == 3:
            print("page 3 release metadata:", {
                "date_found": "2025.01.08" in page_content,
                "firmware_found": "V12.00.01.07" in page_content,
            })
    print("numbered page markers:", [page.splitlines()[0] for page in numbered_pages])
    print("page exports match full export segments:", separated_pages == [
        page.split("\n\n", 1)[1].strip() for page in numbered_pages
    ])
    pairs = [(1, 2), (3, 4)]
    for start, continuation in pairs:
        for page in (start, continuation):
            assert any(table.data.num_cols == 3 and [prov.page_no for prov in table.prov] == [page]
                       for table in document.tables)
    merged = merge_issue_tables(pages, pairs)
    tables = table_contents(merged)
    assert len(tables) == 3
    for output, (start, continuation) in zip(tables[1:], pairs):
        first_table = table_contents(pages[start])[-1]
        continued_rows = table_contents(pages[continuation])[0]
        assert output[:len(first_table)] == first_table
        marker = f"<!-- source-page: {continuation} -->"
        marked_rows = output[len(first_table):]
        assert len(marked_rows) == len(continued_rows)
        assert [[row[0].removeprefix(marker).strip(), *row[1:]] for row in marked_rows] == continued_rows
        assert all(row[0].startswith(marker) for row in marked_rows)
    assert all(merged.count(f"<!-- page: {page} -->") == 1 for page in pages)
    print("merged Markdown:", markdown_summary(merged), "page provenance verified for both continuations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--web", action="store_true")
    args = parser.parse_args()
    if args.web:
        verify_web()
    if args.pdf:
        verify_pdf(args.pdf)

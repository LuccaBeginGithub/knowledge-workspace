from dataclasses import asdict
from io import BytesIO
from threading import Lock

from bs4 import BeautifulSoup

from backend.ingestion.image_text import IndexText
from backend.retrieval.sections import MARKDOWN, markdown_tokens, parse_markdown_sections
from backend.storage.files import contained

PDF_LOCK = Lock()
SNAPSHOT_CSP = "sandbox; default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'unsafe-inline'"


def artifact(root, row, field):
    if not row[field]:
        raise ValueError("The stored document file is missing.")
    path = contained(root, row[field])
    if not path.is_file():
        raise ValueError("The stored document file is missing.")
    return path


def pdf_page_count(path):
    from pypdfium2 import PdfDocument

    with PDF_LOCK, PdfDocument(path) as pdf:
        return len(pdf)


def render_pdf_page(path, page):
    from pypdfium2 import PdfDocument

    with PDF_LOCK, PdfDocument(path) as pdf:
        if not 1 <= page <= len(pdf):
            raise IndexError("Page is outside this PDF.")
        physical = pdf[page - 1]
        try:
            bitmap = physical.render(scale=min(2, 1600 / max(physical.get_size())))
            try:
                output = BytesIO()
                bitmap.to_pil().save(output, format="PNG")
                return output.getvalue()
            finally:
                bitmap.close()
        finally:
            physical.close()


def snapshot_html(path):
    soup = BeautifulSoup(path.read_bytes(), "html.parser")
    for item in soup.find_all(["script", "style", "iframe", "object", "embed", "svg", "math", "template", "form"]):
        if item.parent is not None:
            item.decompose()
    body = soup.body or soup
    tags = {"a", "article", "aside", "blockquote", "br", "caption", "code", "dd", "div", "dl", "dt", "em",
            "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "ol", "p", "pre",
            "section", "small", "span", "strong", "table", "tbody", "td", "th", "thead", "tr", "ul"}
    for item in body.find_all():
        if item.name in tags:
            item.attrs = {}
        else:
            item.unwrap()
    style = "body{margin:1.2rem;font:16px/1.6 system-ui;color:#26332a}table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:.35rem}"
    return f'<!doctype html><html><meta charset="utf-8"><style>{style}</style><body>{body.decode_contents()}</body></html>'


def markdown_outline(markdown, version_id):
    view = IndexText.from_markdown(markdown)
    sections = parse_markdown_sections(view.text, version_id, source_lines=view.source_lines(markdown))
    starts = {section.start_line: section.section_id for section in sections}
    start, tokens = markdown_tokens(view.text)
    for token in tokens:
        if token.type == "heading_open":
            token.attrSet("id", starts[start + token.map[0]])
        children = token.children or []
        for part in [token, *children]:
            if part.type in {"html_block", "html_inline"}:
                part.content = ""
            elif part.type == "image":
                src = part.attrGet("src") or ""
                if not src.startswith(("data:image/png;base64,", "data:image/jpeg;base64,")):
                    part.type = "text"
    return {"version_id": version_id, "sections": [asdict(section) for section in sections],
            "html": MARKDOWN.renderer.render(tokens, MARKDOWN.options, {})}

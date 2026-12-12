import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from bs4 import BeautifulSoup
from llama_index.readers.web import BeautifulSoupWebReader
from markdown_it import MarkdownIt
from markdownify import markdownify

from backend.ingestion.image_text import FIGURE, storage_markdown
from backend.ingestion.jobs import IngestionError
from backend.ingestion.reader_tables import dji_specs, merge_issue_tables

MARKDOWN = MarkdownIt().enable("table")
KNOWN_ISSUES_HASH = "d7116074f1ec9373da7a27900ad91f39d04fc8d49e02685d3851bae4528d0a7d"
DJI_SPEC_PATHS = {"/cn/matrice-4-series/specs", "/cn/dock-2/specs"}
CHALLENGE = re.compile(r"just a moment|verify (?:that )?you are human|checking your browser|access denied", re.I)


class SnapshotWebReader(BeautifulSoupWebReader):
    def extract_snapshot(self, soup, url):
        parts = urlsplit(url)
        extractor = self._website_extractor.get(parts.hostname)
        if extractor and parts.path.rstrip("/") in DJI_SPEC_PATHS:
            try:
                return extractor(soup, url, False)[0]
            except (AttributeError, ValueError):
                raise IngestionError("The DJI specification page has no expected product rows.") from None
        for tag in soup.select("script, style, noscript, nav, footer, template"):
            tag.decompose()
        content = soup.find("main") or soup.find("article") or soup.body or soup
        if not content.get_text(" ", strip=True):
            raise IngestionError("The web page is an empty shell or has no extractable content.")
        return markdownify(str(content), heading_style="ATX")


WEB_READER = SnapshotWebReader(website_extractor={"enterprise.dji.com": dji_specs})


def headings(markdown):
    tokens = MARKDOWN.parse(markdown)
    return [(int(token.tag[1:]), tokens[index + 1].content)
            for index, token in enumerate(tokens) if token.type == "heading_open"]


def web_markdown(raw, url):
    soup = BeautifulSoup(raw, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    if CHALLENGE.search(title) or soup.select_one("#challenge-form, #challenge-running, #cf-challenge-running"):
        raise IngestionError("The site returned a challenge page.")
    lang = soup.html.get("lang") if soup.html else None
    return WEB_READER.extract_snapshot(soup, url).strip(), title, lang


def rapidocr_languages(languages):
    if len(languages) == 2 and set(languages) == {"zh", "en"}:
        # The verified Chinese route recognizes both scripts in one pass.
        return ["ch"]
    if len(languages) > 1:
        raise IngestionError("PDF OCR accepts one language or the verified Chinese and English pair.")
    codes = {"zh": "ch", "en": "iso:en"}
    return [codes.get(language, language) for language in languages]


@lru_cache(maxsize=2)
def converter(do_ocr, table_structure, table_mode, languages):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions, TableFormerMode
    from docling.document_converter import DocumentConverter, PdfFormatOption

    ocr_options = RapidOcrOptions(lang=rapidocr_languages(languages)) if do_ocr else RapidOcrOptions()
    options = PdfPipelineOptions(
        do_ocr=do_ocr, do_table_structure=table_structure, generate_picture_images=False,
        ocr_options=ocr_options,
    )
    options.table_structure_options.mode = TableFormerMode(table_mode)
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})


def docling_markdown(path: Path, options, raw_hash):
    from docling_core.types.doc import ImageRefMode
    from llama_index.readers.docling import DoclingReader

    captured = []

    def capture(doc, file_path):
        captured.append(doc)
        return str(file_path)

    export = {"image_mode": ImageRefMode.PLACEHOLDER, "image_placeholder": FIGURE}
    reader = DoclingReader(
        doc_converter=converter(options["do_ocr"], options["table_structure"], options["table_mode"],
                                tuple(options["ocr_languages"])),
        md_export_kwargs=export,
        id_func=capture,
    )
    (result,) = reader.load_data(path)
    (document,) = captured
    markdown = result.text
    if path.suffix == ".pdf" and options["preserve_page_numbers"] and document.pages:
        pages = {
            number: document.export_to_markdown(page_no=number, **export)
            for number in sorted(document.pages)
        }
        if raw_hash == KNOWN_ISSUES_HASH:
            markdown = merge_issue_tables(pages, [(1, 2), (3, 4)])
        else:
            markdown = "\n\n".join(f"<!-- page: {number} -->\n\n{text}" for number, text in pages.items())
    return markdown, "", None


def parse(path, options, *, source_url=None, raw_hash=None, fallback_title=None):
    if path.suffix == ".html":
        markdown, title, lang = web_markdown(path.read_bytes(), source_url)
    elif path.suffix in {".md", ".txt"}:
        from llama_index.core import SimpleDirectoryReader

        (item,) = SimpleDirectoryReader(input_files=[str(path)], filename_as_id=True).load_data()
        markdown, title, lang = item.text, "", None
        if path.suffix == ".md" and markdown.startswith("---\n"):
            _, separator, body = markdown[4:].partition("\n---\n")
            if separator:
                markdown = body
    else:
        markdown, title, lang = docling_markdown(path, options, raw_hash)
    markdown = storage_markdown(markdown)
    text = markdown.replace(FIGURE, "")
    if not text.strip():
        raise IngestionError("The reader extracted no content.")
    title = next((heading for level, heading in headings(text) if level == 1), title)
    return markdown, title or fallback_title or path.stem, lang


def canonical_markdown(markdown, *, document_id, version_id, version, title):
    front = yaml.safe_dump(
        dict(document_id=document_id, version_id=version_id, version=version, title=title),
        allow_unicode=True, sort_keys=False,
    )
    return "---\n" + front + "---\n\n" + markdown.strip() + "\n"

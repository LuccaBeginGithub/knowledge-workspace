import asyncio
import json
from dataclasses import asdict, dataclass, field
from time import perf_counter
from typing import Annotated, Literal

from llama_index.core.tools import FunctionTool, ToolOutput
from pydantic import Field, ValidationError

from backend.ingestion.chunks import tokenizer
from backend.ingestion.indexes import EMBEDDING_REVISION
from backend.retrieval.scope import RetrievalError
from backend.retrieval.search import expand, search
from backend.retrieval.sections import parse_markdown_sections, pdf_page_section, read_page
from backend.storage.files import contained

Positive = Annotated[int, Field(gt=0)]
Offset = Annotated[int, Field(ge=0)]
IDs = Annotated[list[str], Field(max_length=100)]


def _validated_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def summarize(payload):
    if "error" in payload:
        return str(payload["error"])[:240]
    if "navigation" in payload:
        target = payload["navigation"]
        return f"Opened {target['tab']}" + (f" at page {target['page']}" if target["page"] else "")
    for key in ("chunks", "products", "documents", "sections"):
        if key in payload:
            return f"{len(payload[key])} {key}"
    if "content" in payload:
        return f"{len(payload['content'])} characters of Markdown"
    return "Completed"


@dataclass
class RunTools:
    scope: object
    settings: object
    indexes: object
    score_threshold: float | None = None
    evidence: dict = field(default_factory=dict)
    calls: list = field(default_factory=list)
    tokens: int = 0
    limit_error: str | None = None

    def register(self, fn):
        metadata = FunctionTool.from_defaults(fn).metadata
        schema = metadata.fn_schema
        name = metadata.name

        async def execute(**arguments):
            if self.limit_error:
                return _validated_json({"error": self.limit_error})
            options = self.settings.parameters["agent"]
            if len(self.calls) >= options["max_tool_calls"]:
                self.limit_error = "The run reached its tool-call limit."
                return _validated_json({"error": self.limit_error})
            started = perf_counter()
            call = {"name": name, "arguments": arguments}
            self.calls.append(call)
            navigation = None
            try:
                if arguments.keys() - schema.model_fields.keys():
                    raise RetrievalError("Unknown tool argument.")
                args = schema.model_validate(arguments, strict=True).model_dump()
                retrieval_started = perf_counter()
                payload = await asyncio.to_thread(fn, **args)
                if self.scope.all_versions and name in {
                    "search_chunks", "expand_context", "get_document_outline", "read_section", "read_document",
                }:
                    call["retrieval_latency_ms"] = round((perf_counter() - retrieval_started) * 1000, 3)
                    if "effective_parameters" in payload:
                        call["effective_parameters"] = payload["effective_parameters"]
                index = self.scope.index or {}
                model = index.get("embedding_model", self.settings.parameters["embedding"]["model"])
                encode = await asyncio.to_thread(tokenizer, model, index.get("embedding_revision", EMBEDDING_REVISION))
                if self.limit_error:
                    raise RetrievalError(self.limit_error)
                sources = (payload.get("chunks", []) if name in {"search_chunks", "expand_context"} else
                           [payload] if name in {"read_section", "read_document"} and payload.get("content") else [])
                pending = {}
                for source in sources:
                    identifier = f"E{len(self.evidence) + len(pending) + 1}"
                    source["evidence_id"] = identifier
                    pending[identifier] = source.copy()
                encoded = _validated_json(payload)
                count = len(encode(encoded))
                if self.tokens + count > options["evidence_token_budget"]:
                    self.limit_error = "The run reached its evidence-token limit."
                    raise RetrievalError(self.limit_error)
                self.tokens += count
                self.evidence.update(pending)
                call["evidence_tokens"] = count
                call["summary"] = summarize(payload)
                navigation = payload.get("navigation")
            except ValidationError:
                call["summary"] = "Invalid arguments for this tool."
                encoded = _validated_json({"error": call["summary"]})
            except RetrievalError as error:
                call["summary"] = str(error)[:240]
                encoded = _validated_json({"error": str(error)})
            except Exception:
                call["summary"] = "The tool could not read the requested data."
                encoded = _validated_json({"error": call["summary"]})
            call["result_chars"] = len(encoded)
            call["latency_ms"] = round((perf_counter() - started) * 1000)
            return encoded, call, navigation

        async def result(value):
            if isinstance(value, str):
                return value
            content, activity, navigation = value
            return ToolOutput(tool_name=name, content=content, raw_input=activity["arguments"],
                              raw_output={"activity": activity, "navigation": navigation})

        return FunctionTool.from_defaults(async_fn=execute, async_callback=result, tool_metadata=metadata)

    def functions(self):
        scope = self.scope
        params = self.settings.parameters

        def list_products(keyword: str | None = None):
            """List product IDs, names, aliases, parents, and document counts in the current scope."""
            documents = scope.select()
            matching = [product for product in scope.products.values()
                        if not keyword or any(keyword.casefold() in value.casefold()
                                              for value in [product["product_id"], product["name"], *product["aliases"]])]
            return {"products": [
                {key: product[key] for key in ("product_id", "name", "aliases", "parent_product_id")} |
                {"document_count": len({row["document_id"] for row in documents
                                        if product["product_id"] in row["product_ids"]})}
                for product in matching
            ]}

        def list_documents(keyword: str | None = None, product_ids: IDs | None = None,
                           include_versions: bool = False, offset: Offset = 0, limit: Positive = 20):
            """List active documents, or all matching authorized file versions with include_versions=true."""
            rows = scope.select(product_ids=product_ids, history=include_versions)
            rows = [row for row in rows if not keyword or keyword.casefold() in
                    (row["title"] or row["name"]).casefold()]
            end = offset + min(limit, 100)
            if offset > len(rows):
                raise RetrievalError("Document list offset is out of range.")
            documents = [
                {key: row[key] for key in (
                    "document_id", "product_ids", "active_version_id", "version", "version_id", "source_type",
                    "status", "created_at",
                )} | {"title": row["title"] or row["name"]}
                for row in rows[offset:end]
            ]
            return {"documents": documents, "has_more": end < len(rows),
                    "next_offset": end if end < len(rows) else None}

        def search_chunks(query: Annotated[str, Field(max_length=4000)],
                          mode: Literal["hybrid", "keyword", "semantic"] = params["retrieval"]["default_mode"],
                          top_k: Positive = params["retrieval"]["default_top_k"], product_ids: IDs | None = None,
                          document_ids: IDs | None = None, version_ids: IDs | None = None):
            """Retrieve scoped chunks. Defaults to active files. Pass version IDs for archived files."""
            if not scope.all_versions:
                return {"chunks": search(self.indexes, scope, self.settings, query, mode, top_k,
                                         product_ids, document_ids, version_ids)}
            limit = min(top_k, params["retrieval"]["max_top_k"])
            chunks = search(self.indexes, scope, self.settings, query, mode, limit,
                            product_ids, document_ids, version_ids, score_threshold=self.score_threshold)
            rows = scope.select(product_ids=product_ids, document_ids=document_ids, version_ids=version_ids)
            return {"chunks": [dict(chunk, rank=rank) for rank, chunk in enumerate(chunks, 1)],
                    "effective_parameters": {"mode": mode, "top_k": limit, "score_threshold": self.score_threshold,
                                             "product_ids": product_ids, "document_ids": document_ids,
                                             "version_ids": [row["version_id"] for row in rows]}}

        def expand_context(node_id: str, direction: Literal["both", "previous", "next"] = "both",
                           num_nodes: Positive = params["context_expansion"]["default_num_nodes"]):
            """Read the hit and adjacent chunks without running another search."""
            return {"chunks": expand(self.indexes, scope, str(node_id), direction, num_nodes,
                                     params["context_expansion"]["max_num_nodes"])}

        def load_markdown(document_id, version_id):
            row = scope.document_version(document_id, version_id)
            if not row["markdown_path"]:
                raise RetrievalError("The parsed Markdown is unavailable.")
            try:
                markdown = contained(self.settings.data_dir, row["markdown_path"]).read_text(encoding="utf-8")
            except (OSError, ValueError):
                raise RetrievalError("The parsed Markdown is unavailable.") from None
            return row["version_id"], markdown

        def get_document_outline(document_id: str, version_id: str | None = None):
            """List headings and section IDs for a document version."""
            selected, markdown = load_markdown(document_id, version_id)
            return {"document_id": document_id, "version_id": selected,
                    "sections": [asdict(item) for item in parse_markdown_sections(markdown, selected)]}

        cap = params["document_read"]["max_chars_per_call"]

        def read_section(document_id: str, section_id: str, version_id: str | None = None, offset: Offset = 0,
                         limit: Positive = cap):
            """Read a section of the canonical Markdown, including subsections and tables."""
            selected, markdown = load_markdown(document_id, version_id)
            section = next((item for item in parse_markdown_sections(markdown, selected)
                            if item.section_id == section_id), None)
            if section is None:
                raise RetrievalError("Unknown section ID for this document version.")
            return read_page(markdown, section=section, offset=offset, limit=min(limit, cap)) | {
                "document_id": document_id, "version_id": selected, "node_id": None,
                "section_id": section_id, "heading_path": section.heading_path,
            }

        def read_document(document_id: str, version_id: str | None = None, offset: Offset = 0,
                          limit: Positive = cap, page: Positive | None = None):
            """Read canonical Markdown. Pass page to restrict the read to the specified PDF page."""
            selected, markdown = load_markdown(document_id, version_id)
            section = pdf_page_section(markdown, page) if page is not None else None
            return read_page(markdown, section=section, offset=offset, limit=min(limit, cap)) | {
                "document_id": document_id, "version_id": selected, "node_id": None,
                "section_id": None, "heading_path": [],
            }

        return [self.register(fn) for fn in (list_products, list_documents, search_chunks, expand_context,
                                             get_document_outline, read_section, read_document)]

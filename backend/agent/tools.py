import asyncio
from bisect import bisect_left
from dataclasses import dataclass, field
from difflib import get_close_matches
from functools import cached_property
from time import perf_counter
from typing import Annotated

from llama_index.core.llms import ChatMessage
from llama_index.core.tools import FunctionTool, ToolOutput
from pydantic import Field, ValidationError

from backend.ingestion.chunks import CONTINUATION, PAGE, chunk_prefix, tokenizer
from backend.ingestion.image_text import IndexText, canonical_passage, source_intervals
from backend.ingestion.indexes import EMBEDDING_REVISION
from backend.retrieval.scope import RetrievalError
from backend.retrieval.search import expand as neighbor_search, search as hybrid_search
from backend.retrieval.sections import Section, markdown_tokens, parse_markdown_sections, read_page
from backend.storage.files import contained


def suggest(kind, value, choices):
    near = get_close_matches(value, choices, n=5, cutoff=0)
    suffix = " Closest: " + ", ".join(near) + "." if near else ""
    raise RetrievalError(f'No {kind} "{value}".' + suffix)


@dataclass
class RunTools:
    scope: object
    settings: object
    indexes: object
    score_threshold: float | None = None
    evidence: dict = field(default_factory=dict)
    calls: list = field(default_factory=list)
    tokens: int = 0
    stop_reason: str | None = None
    evidence_texts: list[str] = field(default_factory=list)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)

    @cached_property
    def documents(self):
        return {row["name"]: row for key, row in self.scope.versions.items()
                if key == self.scope.active.get(row["document_id"])}

    def inventory_message(self):
        titles = sorted(self.documents)
        return ChatMessage(role="user", content="\n".join([f"Documents ({len(titles)}):", *["- " + t for t in titles]]))

    @cached_property
    def encode(self):
        index = self.scope.index or {}
        return tokenizer(index.get("embedding_model", self.settings.parameters["embedding"]["model"]),
                         index.get("embedding_revision", EMBEDDING_REVISION))

    def document(self, name):
        if name not in self.documents:
            suggest("document", name, self.documents)
        return self.documents[name]

    def markdown(self, row):
        try:
            return contained(self.settings.data_dir, row["markdown_path"]).read_text(encoding="utf-8")
        except (OSError, ValueError, TypeError):
            raise RetrievalError("The parsed Markdown is unavailable.") from None

    def readable_sections(self, row):
        original = self.markdown(row)
        view = IndexText.from_markdown(original)
        lines = view.source_lines(original)
        return view, parse_markdown_sections(view.text, row["version_id"], source_lines=lines), lines

    @staticmethod
    def section(sections, document, name):
        parts = name.removeprefix(document + " > ").split(" > ")
        exact = [s for s in sections if s.heading_path == parts]
        matches = exact or [s for s in sections if s.heading_path[-len(parts):] == parts]
        paths = [" > ".join(s.heading_path) for s in (matches or sections)]
        if not matches:
            suggest("section", name, paths)
        if len(matches) != 1:
            raise RetrievalError("Ambiguous section. Candidates: " + ", ".join(paths[:5]) + ".")
        return matches[0]

    def render(self, sources, *, cap=None):
        pending, parts = {}, []
        for text, evidence in sources:
            key = f"E{len(self.evidence) + len(pending) + 1}"
            piece = f"[{key}] {text}"
            if cap and len(self.encode("\n\n".join([*parts, piece, "(truncated)"]))) > cap:
                parts.append("(truncated)")
                break
            pending[key] = evidence
            parts.append(piece)
        return "\n\n".join(parts) or "No results.", pending

    def chunk_evidence(self, row, markdown):
        version = self.scope.versions[row["version_id"]]
        if row.get("start_offset") is not None and row["version_id"] not in markdown:
            markdown[row["version_id"]] = self.markdown(version)
        try:
            raw = canonical_passage(markdown.get(row["version_id"], ""), row)
        except ValueError as error:
            raise RetrievalError(str(error)) from error
        body = CONTINUATION.sub("", PAGE.sub("", raw)).strip()
        prefix = chunk_prefix(version.get("title") or version["name"], row["heading_path"])
        if not body or row["content"] != prefix + body:
            raise RetrievalError("The chunk does not match its source passage.")
        return {key: value for key, value in row.items() if key not in ("raw_body", "text")} | {
            "content": body, "chunk_text": row["content"], "document_title": version["name"],
            "version_label": version.get("version"),
        }

    def chunks(self, rows, cap=None):
        seen, sources, markdown = set(), [], {}
        for row in rows:
            text = row["content"]
            if text not in seen:
                seen.add(text)
                sources.append((text, self.chunk_evidence(row, markdown)))
        return self.render(sources, cap=cap)

    def search(self, query: str, documents: list[str] | None = None,
               top_k: Annotated[int, Field(ge=1, le=8)] = 5):
        """Hybrid search for a specific question. Optionally restrict by inventory titles."""
        rows = [self.document(t) for t in documents] if documents is not None else self.documents.values()
        versions = [r["version_id"] for r in rows]
        hits = hybrid_search(self.indexes, self.scope, self.settings, query, "hybrid", top_k,
                             version_ids=versions, score_threshold=self.score_threshold)
        return self.chunks(hits, self.limits["search_tokens"])

    @property
    def limits(self):
        return self.settings.parameters["document_tools"]

    def outline(self, document: str, section: str | None = None, offset: Annotated[int, Field(ge=0)] = 0):
        """List direct child paths, subsection counts and approximate sizes. Follow the printed offset."""
        row = self.document(document)
        view, sections, _ = self.readable_sections(row)
        parent = self.section(sections, document, section) if section is not None else None
        lines = view.text.splitlines(keepends=True)
        children = [s for s in sections if len(s.heading_path) == (len(parent.heading_path) + 1 if parent else 1)
                    and (parent is None or parent.start_line < s.start_line < parent.end_line)]
        start = max(0, offset-1)
        if start > len(children):
            raise RetrievalError("Outline offset out of range.")
        if parent and not children:
            size = sum(map(len, lines[parent.start_line:parent.end_line]))
            return f"~{size:,} characters", {}
        left = children[start:]
        limit = self.limits["outline_lines"]
        shown = left[:limit-1] if len(left) > limit else left
        result = []
        for child in shown:
            count = sum(child.start_line < s.start_line < child.end_line and
                        len(s.heading_path) == len(child.heading_path) + 1 for s in sections)
            size = sum(map(len, lines[child.start_line:child.end_line]))
            info = (f"{count} subsections, " if count else "") + f"~{size:,} characters"
            result.append(" > ".join(child.heading_path) + f" ({info})")
        if len(shown) < len(left):
            result.append(f"({len(left)-len(shown)} more, use offset={start+len(shown)+1})")
        return "\n".join(result) or "No subsections.", {}

    def read(self, document, section_name, offset):
        row = self.document(document)
        view, sections, source_lines = self.readable_sections(row)
        md = view.text
        lines = md.splitlines(keepends=True)
        if section_name is None:
            start, _ = markdown_tokens(md)
            section = Section("", "", 0, [], start, len(lines))
        else:
            section = self.section(sections, document, section_name)
        header = " > ".join([document, *section.heading_path])
        cap = self.limits["read_chars"]
        label_size = len(f"[E{len(self.evidence)+1}] ")
        available = cap - label_size - len(header) - 2
        def page(limit):
            return read_page(md, section=section, offset=offset, limit=limit)
        part = page(available)
        if part["has_more"]:
            part = page(available - len(f"\n(continues, offset={len(md)})"))
        raw = CONTINUATION.sub("", PAGE.sub("", part["content"]))
        if not raw.strip():
            return "No content.", {}
        start_pos = sum(map(len, lines[:section.start_line])) + offset
        spans = view.source_ranges(start_pos, start_pos + len(part["content"]))
        if source_lines:
            part.update(start_line=source_lines[part["start_line"]], end_line=source_lines[part["end_line"]])
        item = dict(part, content=raw, document_title=document, version_label=row.get("version"), document_id=row["document_id"], version_id=row["version_id"],
                    start_offset=spans[0][0], end_offset=spans[-1][1],
                    section_id=section.section_id or None, heading_path=section.heading_path)
        if len(spans) > 1:
            item["source_spans"] = spans
        continuation = f"\n(continues, offset={part['next_offset']})" if part["has_more"] else ""
        marker = "[Illustration in the original; its contents are unavailable to text retrieval.]"
        cut = bisect_left(view.cuts, start_pos)
        if (cut < len(view.cuts) and view.cuts[cut] < start_pos + len(part["content"])
                and len(raw) + len(continuation) + len(marker) <= available):
            pos = view.cuts[cut] - start_pos
            annotated = part["content"][:pos] + marker + part["content"][pos:]
            raw = CONTINUATION.sub("", PAGE.sub("", annotated))
        text = header + "\n\n" + raw + continuation
        return self.render([(text, item)])

    def read_section(self, document: str, section: str, offset: Annotated[int, Field(ge=0)] = 0):
        """Read a section by its path. Follow printed offsets. If an illustration replaces the requested details, cite this passage, explain the text limitation and finish."""
        return self.read(document, section, offset)

    def read_document(self, document: str, offset: Annotated[int, Field(ge=0)] = 0):
        """Only when the user explicitly asks to read or summarize the entire document. Large and expensive."""
        return self.read(document, None, offset)

    def expand(self, evidence: str, count: Annotated[int, Field(ge=1, le=2)] = 1):
        """Read adjacent text around a truncated result. Use its label (e.g. E1), not a heading. Illustrations are only available in the original."""
        item = self.evidence.get(evidence)
        if not item or self.scope.active.get(item["document_id"]) != item["version_id"]:
            raise RetrievalError("Unknown evidence label in this run.")
        if origin := item.get("node_id"):
            rows = neighbor_search(self.indexes, self.scope, origin, "both", count, 2*count+1)
            return self.chunks([r for r in rows if r["node_id"] != origin])
        nodes = self.indexes.chunks(self.scope.index, self.scope.kb_id, item["document_id"], item["version_id"])
        evidence_spans = source_intervals(item)
        overlap = [i for i, node in enumerate(nodes) if any(
            left < end and start < right for left, right in source_intervals(node) for start, end in evidence_spans
        )]
        if not overlap:
            return "No reliable neighboring chunks.", {}
        first, last = overlap[0], overlap[-1]
        adjacent = nodes[max(0,first-count):first] + nodes[last+1:last+count+1]
        return self.chunks([dict(n, node_id=n["id"], content=n["text"]) for n in adjacent])

    def register(self, fn):
        meta = FunctionTool.from_defaults(fn).metadata

        async def execute(**args):
            # The provider can still emit simultaneous calls when parallel tools are disabled.
            async with self.lock:
                return await invoke(args)

        async def invoke(args):
            limits = self.settings.parameters["agent"]
            if self.stop_reason or len(self.calls) >= limits["max_tool_calls"]:
                return "Retrieval is closed for this run."
            call = {"name": meta.name, "arguments": args}
            self.calls.append(call)
            start = perf_counter()
            try:
                if args.keys() - meta.fn_schema.model_fields.keys():
                    raise RetrievalError("Unknown tool argument.")
                params = meta.fn_schema.model_validate(args, strict=True).model_dump()
                if meta.name == "search":
                    call["effective_parameters"] = {"mode": "hybrid", "top_k": params["top_k"],
                                                    "score_threshold": self.score_threshold}
                text, pending = await asyncio.to_thread(fn, **params)
                if meta.name == "search":
                    call["retrieval_latency_ms"] = round((perf_counter() - start) * 1000, 3)
                tokens = len(self.encode(text))
                if self.tokens + tokens > limits["evidence_token_budget"]:
                    self.stop_reason = "evidence_tokens"
                    raise RetrievalError("This result exceeds the remaining evidence budget.")
                self.tokens += tokens
                self.evidence.update(pending)
                if pending:
                    self.evidence_texts.append(text)
                call["evidence_tokens"] = tokens
            except ValidationError:
                text = "Invalid tool arguments."
            except RetrievalError as error:
                text = str(error)
            except Exception:
                text = "The tool could not read the requested data."
            call.update(latency_ms=round((perf_counter()-start)*1000), result_chars=len(text))
            if self.tokens >= limits["evidence_token_budget"]:
                self.stop_reason = "evidence_tokens"
            elif not self.stop_reason and len(self.calls) >= limits["max_tool_calls"]:
                self.stop_reason = "tool_calls"
            return text, call

        async def result(value):
            if isinstance(value, str):
                return value
            text, call = value
            return ToolOutput(tool_name=meta.name, content=text, raw_input=call["arguments"], raw_output={"activity": call})

        return FunctionTool.from_defaults(async_fn=execute, async_callback=result, tool_metadata=meta)

    def functions(self):
        return [self.register(fn) for fn in (self.search, self.outline, self.read_section, self.read_document, self.expand)]

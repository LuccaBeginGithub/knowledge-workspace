import asyncio
import json
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from qdrant_client import QdrantClient

from backend.agent.citations import validated_answer
from backend.agent.tools import RunTools
from backend.config import load_settings
from backend.ingestion.chunks import build_chunks
from backend.ingestion.image_text import IndexText
from backend.ingestion.jobs import IngestionError
from backend.ingestion.indexes import Indexes, desired_index
from backend.ingestion.titles import allocate_title, source_title
from backend.retrieval.scope import RetrievalError


class DocumentToolsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.md = Path(tmp.name) / "text.md"
        self.md.write_text("# Parent\n\n## A\n\n### Leaf\n\nfirst\n\n## B\n\n### Leaf\n\nsecond\n")
        row = {"document_id": "private-doc", "version_id": "private-version", "name": "manual", "markdown_path": "text.md"}
        scope = SimpleNamespace(versions={"private-version": row}, active={"private-doc": "private-version"}, index={})
        settings = SimpleNamespace(data_dir=Path(tmp.name), parameters=load_settings().parameters)
        self.tools = RunTools(scope, settings, MagicMock())
        self.tools.encode = list

    def test_titles_and_collisions(self):
        for url, expected in [
            ("https://x.test/cn/matrice-5t", "matrice-5t"),
            ("https://x.test/en/matrice-5t/specs.HTM?q=3", "matrice-5t/specs"),
            ("https://x.test/zh-tw/matrice-400/specs.html#s", "matrice-400/specs"),
            ("https://x.test/de-de/übersicht", "übersicht"), ("https://x.test/cn/", "x.test"),
            ("https://x.test/help/en/page", "help/en/page"), (None, "使用 guide.pdf"),
        ]:
            self.assertEqual(source_title(url, "使用 guide.pdf"), expected)
        path = self.md.with_suffix(".sqlite")
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE documents(kb_id,name, UNIQUE(kb_id,name))")
            for url, fname, expected in [
                ("https://a.test/en/a", "", "a"), ("https://b.test/en/a", "", "b.test/a"),
                ("https://b.test/cn/a", "", "b.test/a (2)"), (None, "a", "a (2)"), (None, "a", "a (3)"),
            ]:
                self.assertEqual(allocate_title(db, "kb", url, fname), expected)
                db.execute("INSERT INTO documents VALUES ('kb',?)", (expected,))
        with sqlite3.connect(path) as db:
            self.assertEqual(allocate_title(db, "kb", None, "a"), "a (4)")
            self.assertEqual(allocate_title(db, "other", None, "a"), "a")

    def test_outline_and_unique_trailing_paths(self):
        outline = self.tools.outline
        self.assertTrue(outline("manual")[0].startswith("Parent (2 subsections"))
        self.assertEqual(len(outline("manual", "Parent")[0].splitlines()), 2)
        self.assertRegex(outline("manual", "A")[0], r"^Parent > A > Leaf \(~\d+ characters\)$")
        self.assertRegex(outline("manual", "A > Leaf")[0], r"^~\d+ characters$")
        self.assertIn("first", self.tools.read_section("manual", "manual > A > Leaf")[0])
        with self.assertRaisesRegex(RetrievalError, "Ambiguous.*Parent > A > Leaf.*Parent > B > Leaf"):
            self.tools.read_section("manual", "Leaf")
        with self.assertRaisesRegex(RetrievalError, "Closest:"):
            self.tools.read_section("manual", "unavailable")
        with self.assertRaisesRegex(RetrievalError, 'Closest: manual'):
            self.tools.outline("archive")
        self.md.write_text("".join(f"# Heading {i}\n\nbody\n\n" for i in range(84)))
        pages = [outline("manual", offset=n)[0].splitlines() for n in (0, 40, 79)]
        self.assertEqual([len(p) for p in pages], [40, 40, 6])
        self.assertEqual(pages[0][-1], "(45 more, use offset=40)")
        self.assertEqual([line.split(" (")[0] for p in pages for line in p if not line.startswith("(")],
                         [f"Heading {i}" for i in range(84)])

    def test_read_pages_cover_exact_source_and_hide_application_metadata(self):
        table = "| Name | Value |\n| --- | --- |\n" + "".join(f"| row {i} | " + "a"*80 + " |\n" for i in range(95))
        self.md.write_text("---\nversion_id: private-version\n---\n# Table\n\n" + table)
        offset, parts = 0, []
        while True:
            response, mapping = self.tools.read_section("manual", "Table", offset)
            self.assertLessEqual(len(response), 4000)
            item, = mapping.values()
            self.assertNotIn("private-version", response)
            parts.append(item["content"])
            if not item["has_more"]:
                break
            self.assertTrue(item["content"].endswith("|\n"))
            offset = int(re.search(r"offset=(\d+)\)$", response)[1])
        self.assertEqual("".join(parts), "# Table\n\n" + table)
        self.assertNotIn("version_id", self.tools.read_document("manual")[0])
        with self.assertRaisesRegex(RetrievalError, "offset"):
            self.tools.read_section("manual", "Table", 7)

    @staticmethod
    def hit(n):
        body = f"paragraph {n} " + "x"*275
        return {"node_id": str(n), "document_id": "private-doc", "version_id": "private-version",
                "heading_path": ["Part"], "content": "manual > Part\n\n" + body, "raw_body": body}

    def test_search_budget_dedupe_evidence_and_scoped_neighbors(self):
        hits = [self.hit(i) for i in range(8)]
        with patch("backend.agent.tools.hybrid_search", return_value=hits) as search:
            text, labels = self.tools.search("query", ["manual"], 8)
            self.assertLessEqual(len(self.tools.encode(text)), 2000)
            self.assertTrue(text.endswith("(truncated)"))
            self.assertEqual(list(labels), [f"E{i+1}" for i in range(len(labels))])
            self.assertEqual(search.call_args.kwargs["version_ids"], ["private-version"])
            self.tools.evidence.update(labels)
        self.assertEqual(self.tools.chunks([hits[0], hits[0]])[0].count("[E"), 1)
        self.assertEqual(self.tools.chunks([]), ("No results.", {}))
        with patch("backend.agent.tools.neighbor_search", return_value=hits[:3]) as neighbors:
            text, found = self.tools.expand("E2", 1)
            self.assertEqual([row["node_id"] for row in found.values()], ["0", "2"])
            self.assertNotIn("paragraph 1 ", text)
            self.assertEqual(neighbors.call_args.args[2:], ("1", "both", 1, 3))
        answer, cites = validated_answer("a [E1] b [E999]", labels, "kb")
        self.assertEqual(answer, "a [E1] b [E999]")
        self.assertTrue(cites[0]["link"].endswith("version_id=private-version"))
        self.assertNotIn("manual >", cites[0]["quoted_text"])
        self.assertEqual((cites[1]["status"], cites[1]["link"]), ("unsupported", None))
        self.tools.scope.active.clear()
        with self.assertRaisesRegex(RetrievalError, "Unknown evidence"):
            self.tools.expand("E2")

    def test_citation_uses_canonical_offsets_and_displays_the_stored_node(self):
        metadata = {"document_id": "private-doc", "version_id": "private-version", "title": "manual"}
        config = {"index_config_id": "test", "chunk_size": 256, "chunk_overlap": 0}
        self.tools.scope.versions["private-version"]["version"] = "v2"
        canonical = "# 图传\n\n<!-- page: 3 -->\n\n最大距离 40 公里。\n"
        self.md.write_text(canonical)
        node, = build_chunks(canonical, metadata, config, list)
        self.assertNotIn("raw_body", node.metadata)
        row = node.metadata | {"node_id": node.id_, "content": node.text}
        raw = canonical[row["start_offset"]:row["end_offset"]]
        # An older payload may still contain raw_body. The canonical span takes precedence.
        for hit in (row, row | {"raw_body": "stale text"}):
            display, evidence = self.tools.chunks([hit])
            self.assertEqual(display, "[E1] " + node.text)
            _, (citation,) = validated_answer("见 [E1]", evidence, "default")
            self.assertEqual((citation["document_title"], citation["version_label"]), ("manual", "v2"))
            self.assertNotIn("chunk_text", citation)
            self.assertEqual(evidence["E1"]["chunk_text"], node.text)
            self.assertEqual(citation["quoted_text"], raw.replace("<!-- page: 3 -->", "").strip())
            self.assertEqual((citation["page_start"], citation["node_id"]), (3, node.id_))
            for invalid in ({"quoted_text": "manual > 图传"}, {"quoted_text": "<!-- page: 3 -->"},
                            {"quoted_text": "40 公里", "start_offset": row["start_offset"] + 1},
                            {"quoted_text": "40 公里", "source_spans": [[1, 2]]}):
                output = {"answer": "[C1]", "citations": [{"evidence_id": "E1", **invalid}]}
                _, (rejected,) = validated_answer(json.dumps(output), evidence, "default")
                self.assertEqual((rejected["status"], rejected["link"]), ("unsupported", None))
        with self.assertRaises(RetrievalError):
            self.tools.chunks([row | {"end_offset": len(canonical) + 1}])
        self.md.write_text(canonical.replace("40", "20"))
        with self.assertRaises(RetrievalError):
            self.tools.chunks([row])

    def test_image_encodings_are_excluded_before_tokenizing_and_citations_restore_source_spans(self):
        metadata = {"document_id": "private-doc", "version_id": "private-version", "title": "manual"}
        payload = "QUJD" * 300
        canonical = (
            "# Parts\n\n<!-- page: 2 -->\n\n正文。\n\n"
            f"![Image](data:image/png;base64,{payload})\n\n"
            f'![遥控器](data:image/jpeg;base64,{payload} "图 1")\n\n'
            "图注：显示屏。\n\n![外部示意图](https://example.com/image.png)\n"
        )
        self.md.write_text(canonical)

        def encode(text):
            self.assertNotIn("base64", text)
            self.assertNotIn("QUJD", text)
            return list(text)

        for strategy in ("sentence", "markdown_then_sentence"):
            config = {"index_config_id": "test", "chunk_size": 256, "chunk_overlap": 0,
                      "chunking_strategy": strategy}
            node, = build_chunks(canonical, metadata, config, encode)
            plain_node, = build_chunks(IndexText.from_markdown(canonical).text, metadata, config, encode)
            self.assertNotEqual(node.id_, plain_node.id_)
            self.assertNotIn("![Image]", node.text)
            for literal in ("正文。", "遥控器", "图 1", "图注：显示屏。", "https://example.com/image.png"):
                self.assertIn(literal, node.text)
            self.assertNotIn("raw_body", node.metadata)
            source = "".join(canonical[a:b] for a, b in node.metadata["source_spans"])
            self.assertNotIn("base64", source)
            row = node.metadata | {"content": node.text, "node_id": node.id_}
            _, evidence = self.tools.chunks([row])
            for invalid in (None, [], [[0, 1]], [[row["start_offset"], 1.5]], [[0, 10], [9, 20]]):
                with self.assertRaises(RetrievalError):
                    self.tools.chunks([row | {"source_spans": invalid}])
            _, (citation,) = validated_answer("[E1]", evidence, "default")
            self.assertEqual(citation["source_spans"], node.metadata["source_spans"])
            self.assertEqual((citation["status"], citation["page_start"]), ("verified", 2))
            self.assertEqual(citation["quoted_text"], source.replace("<!-- page: 2 -->", "").strip())
            forgery = {"answer": "[C1]", "citations": [{"evidence_id": "E1", "quoted_text": payload}]}
            self.assertEqual(validated_answer(json.dumps(forgery), evidence, "default")[1][0]["status"], "unsupported")

    def test_image_projection_maps_adjacent_and_boundary_cuts(self):
        first = "![Image](data:image/png;base64,AAAA\nAAAA)"
        second = "![](data:image/svg+xml,%3Csvg%2F%3E)"
        canonical = first + "甲" + first + second + "乙" + second
        projection = IndexText.from_markdown(canonical)
        self.assertEqual(projection.text, "甲乙")
        for start, end in [(0, 1), (1, 2), (0, 2)]:
            ranges = projection.source_ranges(start, end)
            self.assertEqual("".join(canonical[a:b] for a, b in ranges), projection.text[start:end])
        with self.assertRaisesRegex(IngestionError, "no chunks"):
            build_chunks(first, {"title": "file", "document_id": "doc", "version_id": "v"},
                         {"index_config_id": "test", "chunk_size": 128, "chunk_overlap": 0}, list)

    def test_legacy_image_sections_preserve_source_anchors_offsets_and_read_continuations(self):
        from backend.ingestion.image_text import canonical_passage
        from backend.storage.views import markdown_outline
        from uuid import NAMESPACE_URL, uuid5

        image = "![Image](data:image/png;base64," + "QUJD" * 4000 + "\nAAAA)"
        first = ("## In the Box\n\n<!-- page: 2 -->\n\nCaption A.\n\n" + image
                 + "\n\nCaption B.\n\n" + "More readable text.\n\n" * 5)
        canonical = first + "## Next\n\nNext paragraph.\n"
        self.md.write_text(canonical)
        self.tools.settings.parameters = self.tools.settings.parameters | {"document_tools": {
            **self.tools.limits, "read_chars": 88}}
        outline, _ = self.tools.outline("manual")
        self.assertNotIn("16,", outline)
        parts = []
        offset = 0
        while True:
            text, evidence = self.tools.read_section("manual", "In the Box", offset)
            row, = evidence.values()
            self.assertNotIn("base64", text)
            self.assertEqual(canonical_passage(canonical, row).replace("<!-- page: 2 -->", ""), row["content"])
            parts.append(row["content"])
            if not row["has_more"]:
                break
            offset = row["next_offset"]
        self.assertIn("Caption A.", "".join(parts))
        self.assertIn("Caption B.", "".join(parts))
        self.assertGreater(len(parts), 1)
        self.assertEqual(self.md.read_text(), canonical)
        _, evidence = self.tools.read_section("manual", "Next", 0)
        expected = uuid5(NAMESPACE_URL, "private-version/" + str(first.count("\n"))).hex
        self.assertEqual(evidence["E1"]["section_id"], expected)
        self.assertIn(expected, markdown_outline(canonical, "private-version")["html"])
        self.assertNotIn("data:image", self.tools.read_document("manual", 0)[0])
        self.tools.settings.parameters["document_tools"]["read_chars"] = 4000
        rendered, evidence = self.tools.read_section("manual", "In the Box", 0)
        self.assertIn("Illustration in the original", rendered)
        self.assertNotIn("Illustration in the original", evidence["E1"]["content"])

    def test_chunked_table_rows_recover_the_header_and_exact_source_rows(self):
        header = "| Part | Description |\n| --- | --- |"
        rows = [f"| {n} | {'text ' * 9}|" for n in range(5)]
        canonical = "<!-- page: 5 -->\n\n" + header + "\n" + "\n".join(rows)
        self.md.write_text(canonical)
        config = {"index_config_id": "test", "chunk_size": 128, "chunk_overlap": 0}
        metadata = {"document_id": "private-doc", "version_id": "private-version", "title": "manual"}
        nodes = build_chunks(canonical, metadata, config, list)
        repeated = [n for n in nodes if n.metadata.get("source_spans")]
        self.assertTrue(repeated)
        for node in repeated:
            _, evidence = self.tools.chunks([node.metadata | {"content": node.text}])
            _, (citation,) = validated_answer("[E1]", evidence, "default")
            self.assertEqual(citation["page_start"], 5)
            self.assertEqual(citation["quoted_text"], "".join(canonical[a:b] for a, b in citation["source_spans"]))
            self.assertTrue(citation["quoted_text"].startswith(header))

    def test_unanchored_table_keeps_original_evidence(self):
        table = "| Item | Value |\n| --- | --- |\n| Row | " + "content " * 48 + "|"
        config = {"index_config_id": "test", "chunk_size": 128, "chunk_overlap": 0}
        metadata = {"document_id": "private-doc", "version_id": "private-version", "title": "manual"}
        nodes = build_chunks(table, metadata, config, list)
        self.assertGreater(len(nodes), 1)
        for node in nodes[1:]:
            self.assertIsNone(node.metadata["start_offset"])
            _, labels = self.tools.chunks([node.metadata | {"content": node.text}])
            _, (cite,) = validated_answer("[E1]", labels, "default")
            self.assertEqual(cite["quoted_text"], node.metadata["raw_body"])
            self.assertIsNone(cite["start_offset"])

    def test_direct_read_expands_only_outside_anchored_range(self):
        scope = self.tools.scope
        scope.kb_id = "default"
        self.tools.evidence["E1"] = {"document_id": "private-doc", "version_id": "private-version",
                                     "start_offset": 10, "end_offset": 30}
        nodes = [dict(self.hit(i), id=str(i), text=self.hit(i)["content"], start_offset=i*10,
                      end_offset=i*10+10) for i in range(5)]
        self.tools.indexes.chunks.return_value = nodes
        # Each neighbor has an exact ten-character source span.
        self.md.write_text("".join(str(i)*10 for i in range(5)))
        for i, node in enumerate(nodes):
            node.update(text="manual > Part\n\n" + str(i)*10)
            node.pop("raw_body")
        text, mapped = self.tools.expand("E1", 2)
        self.assertEqual([item["node_id"] for item in mapped.values()], ["0", "3", "4"])
        self.tools.indexes.chunks.assert_called_with(scope.index, "default", "private-doc", "private-version")
        self.assertNotIn("paragraph 1", text)
        self.tools.evidence["E1"].update(start_offset=0, end_offset=10)
        self.assertEqual([item["node_id"] for item in self.tools.expand("E1")[1].values()], ["1"])
        self.tools.evidence["E1"].update(start_offset=400, end_offset=410)
        self.assertIn("No reliable", self.tools.expand("E1")[0])
        with self.assertRaisesRegex(RetrievalError, "Unknown evidence"):
            self.tools.expand("E999")

    def test_parallel_calls_publish_disjoint_labels_and_validate_arguments(self):
        read = self.tools.register(self.tools.read_document)
        async def run():
            return await asyncio.gather(read.acall(document="manual"), read.acall(document="manual"),
                                        read.acall(document="manual", version_id="bad"))
        outputs = asyncio.run(run())
        self.assertEqual([out.content.split()[0] for out in outputs], ["[E1]", "[E2]", "Unknown"])
        self.assertEqual(len(self.tools.evidence), 2)

    def test_embed_and_qdrant_sparse_callbacks_receive_same_chunk(self):
        settings = load_settings()
        config = desired_index(settings) | {"index_config_id": "test", "collection_name": "test_prefix"}
        metadata = {"title": "manual", "document_id": "doc", "version_id": "version", "kb_id": "default"}
        canonical = "# One\n\n## Two\n\n### Three\n\n#### Four\n\n图传 固件 V1.2.3 中文。\n"
        nodes = build_chunks(canonical, metadata, config, list)
        self.assertEqual(nodes[-1].text.split("\n\n", 1)[0], "manual > Two > Three > Four")
        self.assertTrue(all(len(n.text) <= config["chunk_size"] for n in nodes))
        node = nodes[-1]
        self.assertNotIn("raw_body", node.metadata)
        self.assertTrue(node.text.endswith(canonical[node.metadata["start_offset"]:node.metadata["end_offset"]]))
        model, encode = MagicMock(), MagicMock()
        model.get_text_embedding_batch.return_value = [[1.0] + [0.0]*1023 for _ in nodes]
        encode.side_effect = lambda texts: ([[9] for _ in texts], [[1.0] for _ in texts])
        index = Indexes(settings, None)
        index.client = QdrantClient(":memory:")
        self.addCleanup(index.client.close)
        with patch("backend.ingestion.indexes.embedding_model", return_value=model), \
             patch("backend.ingestion.indexes.sparse_encoder", return_value=encode):
            index.embed(config, nodes)
            index.add(config, nodes)
            index.validate(config, nodes)
        self.assertEqual(model.get_text_embedding_batch.call_args.args[0], [n.text for n in nodes])
        self.assertEqual(encode.call_args.args[0], [n.text for n in nodes])

    def test_provider_contract_and_tool_error_traces(self):
        from fixtures.document_trace import scripted_trace
        from test_agent import AgentTests
        fixture = AgentTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        trace, requests = scripted_trace(fixture.settings)
        self.assertIsNone(trace["error"])
        self.assertEqual(len(requests), 7)
        self.assertEqual(requests[0]["messages"][1]["content"], "Documents (1):\n- Test")
        bodies = [m["content"] for m in requests[-1]["messages"] if m["role"] == "tool"]
        self.assertEqual(bodies, [t["content"] for t in trace["tool_results"]])
        self.assertTrue(bodies[1].startswith("[E2] Test > Test"))
        self.assertTrue(bodies[-1].startswith('No document "missing"'))
        for body in bodies:
            self.assertNotRegex(body, r"private-origin|private-neighbor|version_id|node_id|score|start_offset|^\{")
        for tool in requests[0]["tools"]:
            self.assertNotRegex(json.dumps(tool), r"document_id|node_id|version_id|section_id|product_id")

    def test_fixed_arm_uses_exact_context_and_one_tool_free_call_including_empty_search(self):
        import httpx
        from fastapi.testclient import TestClient
        from backend.main import create_app
        from eval.top5_rag import RULES, router
        from fixtures.openrouter import Frames
        from test_agent import AgentTests

        fixture = AgentTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        captured = []
        def provider(request):
            captured.append(json.loads(request.content))
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                                  stream=Frames([{"role": "assistant", "content": "Verbatim [E999]."}], "stop", 1, 0))

        app = create_app(fixture.settings, chat_transport=httpx.MockTransport(provider))
        app.include_router(router)
        with TestClient(app) as client:
            for context in ("[E1] Test > Test\n\nPassage.", "No results."):
                with patch("backend.agent.tools.RunTools.search", return_value=(context, {})) as search:
                    before = len(captured)
                    body = client.post("/eval/top5", json={"question": "Question?", "thread": "fixed"}).json()
                    search.assert_called_once_with("Question?", None, 5)
                    self.assertEqual(len(captured), before + 1)
                    self.assertEqual(captured[-1]["messages"], [{"role": "system", "content": RULES},
                                     {"role": "user", "content": context + "\n\nQuestion?"}])
                    self.assertNotIn("tools", captured[-1])
                    self.assertEqual(body["answer"], "Verbatim [E999].")
                    self.assertEqual(body["tool_calls"], [])
                    self.assertEqual((body["fixed_retrievals"], body["missing_citations"]), (1, 0))
                    self.assertEqual((body["citations"][0]["status"], body["citations"][0]["link"]), ("unsupported", None))

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID

from llama_index.core.schema import NodeRelationship, RelatedNodeInfo, TextNode
from llama_index.core.vector_stores.utils import node_to_metadata_dict
from qdrant_client import models

from backend.agent.citations import validated_answer
from backend.agent.prompts import chinese_question
from backend.config import load_settings
from backend.retrieval.scope import RetrievalError, snapshot
from backend.retrieval.search import expand, search
from backend.retrieval.sections import parse_markdown_sections, read_page
from backend.storage.database import connect, initialize


class ScopedRetrievalTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.database = initialize(Path(tmp))
        with connect(self.database) as db:
            db.execute("INSERT INTO knowledge_bases(kb_id,name) VALUES ('other','Other')")
            db.executemany("INSERT INTO products(product_id,kb_id,name,parent_product_id) VALUES (?,'default',?,?)", [
                ("series", "Matrice 4", None), ("model", "Matrice 4T", "series"),
                ("sibling", "Matrice 4E", "series"), ("dock", "Dock", None),
            ])
            db.execute("INSERT INTO index_configs(index_config_id,kb_id,collection_name,chunk_size,chunk_overlap,"
                       "chunking_strategy,embedding_model,embedding_revision,sparse_model,sparse_preprocessing,purpose,status) "
                       "VALUES ('index','default','test_fixed',256,0,'sentences','embedding','revision','BM25','{}',"
                       "'production','ready')")
            db.execute("UPDATE knowledge_bases SET active_index_config_id='index' WHERE kb_id='default'")
            for product in ("series", "model", "dock", "sibling"):
                db.execute("INSERT INTO documents(document_id,kb_id,name,source_type) VALUES (?,'default',?,'md')",
                           (product, product))
                db.execute("INSERT INTO document_versions(version_id,document_id,version,status) VALUES (?,?,'v1','ready')",
                           (product + "v1", product))
                db.execute("UPDATE documents SET active_version_id=? WHERE document_id=?", (product + "v1", product))
                db.execute("INSERT INTO document_products VALUES (?,?)", (product + "v1", product))
            db.execute("INSERT INTO documents(document_id,kb_id,name,source_type) VALUES ('other-doc','other','Other','md')")
            db.execute("INSERT INTO document_versions(version_id,document_id,version,status) "
                       "VALUES ('foreign','other-doc','v1','ready')")
            db.execute("INSERT INTO document_versions(version_id,document_id,version,status) "
                       "VALUES ('history','model','v2','archived')")
        self.scope = snapshot(self.database, "default")
        self.settings = load_settings()
        self.client = Mock()
        self.indexes = SimpleNamespace(client=self.client)

    def point(self, ordinal, *, document="model", version="modelv1", index="index"):
        node_id = str(UUID(int=ordinal + 1))
        node = TextNode(id_=node_id, text=f"Fact {ordinal}", metadata={
            "document_id": document, "version_id": version, "kb_id": "default",
            "index_config_id": index, "heading_path": ["Heading"],
            "page_start": None, "page_end": None, "product_ids": [document], "chunk_index": ordinal,
        }, relationships={NodeRelationship.SOURCE: RelatedNodeInfo(node_id=document)})
        return SimpleNamespace(id=node_id, payload=node_to_metadata_dict(node), score=.23)

    def test_family_and_snapshot_keep_original_active_ids(self):
        self.assertEqual(self.scope.family(["model"]), {"model", "series"})
        self.assertEqual(self.scope.family(["series"]), {"series", "model", "sibling"})
        self.assertEqual({row["document_id"] for row in self.scope.select(product_ids=["model"])}, {"model","series"})
        self.assertEqual(self.scope.select(product_ids=["model"], document_ids=["dock"]), [])
        for version in ("history", "foreign"):
            with self.assertRaises(RetrievalError):
                self.scope.select(version_ids=[version])
        authorized = snapshot(self.database, "default", ["history"])
        self.assertEqual(authorized.document_version("model", "history")["version_id"], "history")
        with self.assertRaises(RetrievalError):
            snapshot(self.database, "default", ["foreign"])
        with connect(self.database) as db:
            db.execute("UPDATE document_versions SET status='ready' WHERE version_id='history'")
            db.execute("UPDATE document_versions SET status='archived' WHERE version_id='modelv1'")
            db.execute("UPDATE documents SET active_version_id='history' WHERE document_id='model'")
            db.execute("UPDATE index_configs SET collection_name='test_other' WHERE index_config_id='index'")
        self.assertEqual(self.scope.document_version("model", None)["version_id"], "modelv1")
        self.assertEqual(self.scope.index["collection_name"], "test_fixed")
        self.assertEqual(snapshot(self.database, "default").active["model"], "history")

    def test_identical_scoped_filters_and_native_rrf_request(self):
        self.client.query_points.return_value.points = [self.point(0)]
        fake_model = Mock()
        fake_model.get_query_embedding.return_value = [.1, .2]
        sparse = Mock(return_value=([[1]], [[1.0]]))
        with patch("backend.retrieval.search.embedding_model", return_value=fake_model), patch(
            "backend.retrieval.search.sparse_encoder", return_value=sparse,
        ):
            requests = []
            for mode in ("semantic", "keyword", "hybrid"):
                found = search(self.indexes, self.scope, self.settings, "Identifier", mode, 50, ["model"], None, None)
                self.assertEqual(found[0]["content"], "Fact 0")
                requests.append(self.client.query_points.call_args.kwargs)
            self.assertEqual(search(self.indexes, self.scope, self.settings, "x", "hybrid", 5,
                                    ["model"], ["dock"], None), [])
            self.assertEqual(self.client.query_points.call_count, 3)
            self.assertEqual(fake_model.get_query_embedding.call_count, 2)
            sparse.assert_called_with(["Identifier"])
        scope = requests[0]["query_filter"]
        for request in requests:
            self.assertEqual(request["query_filter"], scope)
            self.assertEqual(request["limit"], 30)
        self.assertEqual(requests[2]["query"].fusion, models.Fusion.RRF)
        self.assertTrue(all(prefetch.filter == scope and prefetch.limit == 30 for prefetch in requests[2]["prefetch"]))
        self.assertEqual(set(scope.must[2].match.any), {"modelv1", "seriesv1"})

    def test_expansion_stays_scoped_and_uses_no_vector_search(self):
        origin = self.point(2)
        self.client.scroll.side_effect = [([origin], None), ([self.point(i) for i in (4, 0, 2, 1, 3)], None)]
        hits = expand(self.indexes, self.scope, origin.id, "both", 5, 5)
        self.assertEqual([hit["content"] for hit in hits], [f"Fact {i}" for i in range(5)])
        conditions = self.client.scroll.call_args.kwargs["scroll_filter"].must
        self.assertEqual(conditions[2].match.any, ["modelv1"])
        self.assertEqual(conditions[3].match.value, "model")
        self.client.query_points.assert_not_called()
        self.client.scroll.side_effect = [([origin], None), ([self.point(3, version="history")], None)]
        with self.assertRaises(RetrievalError):
            expand(self.indexes, self.scope, origin.id, "both", 1, 5)


class MarkdownCitationTests(unittest.TestCase):
    def test_sections_include_subsections_and_preserve_canonical_line_positions(self):
        source = "---\ntitle: Sample\n---\n\n# Top\n\n### Repeat\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n### Repeat\n\nSecond.\n\n# End"
        sections = parse_markdown_sections(source, "v1")
        self.assertEqual([(s.start_line, s.end_line) for s in sections], [(4, 16), (6, 12), (12, 16), (16, 17)])
        self.assertEqual(sections[1].heading_path, ["Top", "Repeat"])
        self.assertNotEqual(sections[1].section_id, sections[2].section_id)
        self.assertEqual(sections, parse_markdown_sections(source, "v1"))
        self.assertNotEqual(sections[0].section_id, parse_markdown_sections(source, "v2")[0].section_id)
        self.assertIn("| 1 | 2 |", read_page(source, section=sections[1])["content"])

    def test_pagination_round_trips_without_splitting_rows(self):
        text = "# Specs\n\nParagraph one.\n\n| A | B |\n|--|--|\n| 1 | one |\n| 2 | two |\n"
        recovered, offset = [], 0
        while offset is not None:
            part = read_page(text, offset=offset, limit=30)
            self.assertLessEqual(len(part["content"]), 30)
            recovered.append(part["content"])
            offset = part["next_offset"]
        self.assertEqual("".join(recovered), text)
        self.assertTrue(all("| 1 | one |" in page for page in recovered if "one |" in page))
        with self.assertRaises(RetrievalError):
            read_page(text, offset=len(text) + 1)
        with self.assertRaises(RetrievalError):
            read_page("One oversized paragraph.", limit=5)

    def test_evidence_contract_rejects_forged_quotes_and_provenance(self):
        evidence = {"E1": {
            "document_id": "doc", "version_id": "version", "content": "Quoted text.",
            "heading_path": ["Heading"], "section_id": "s", "start_line": 7, "end_line": 10,
        }}
        valid = '{"answer":"Claim [C1]","citations":[{"evidence_id":"E1","quoted_text":"Quoted text."}]}'
        answer, citations = validated_answer(valid, evidence, "default", "Gap")
        self.assertEqual(answer, "Claim [C1]")
        self.assertEqual(citations[0]["status"], "verified")
        self.assertEqual(citations[0]["start_line"], 7)
        self.assertIsNone(citations[0]["page_start"])
        for modified in (valid.replace("Quoted text.", "Forged"), valid.replace("E1", "E99"),
                         valid.replace('"E1",', '"E1","page_start":7,'),
                         valid.replace('"E1",', '"E1","version_id":"other",')):
            answer, citations = validated_answer(modified, evidence, "default", "Gap")
            self.assertEqual(answer, "Gap")
            self.assertEqual(citations[0]["status"], "unsupported")
            self.assertIsNone(citations[0]["link"])
        self.assertEqual(validated_answer(valid, {}, "default", "Gap")[0], "Gap")

    def test_question_language_is_selected_from_cjk(self):
        self.assertTrue(chinese_question("Firmware 固件?"))
        self.assertTrue(chinese_question("かな"))
        self.assertFalse(chinese_question("Firmware V13?"))

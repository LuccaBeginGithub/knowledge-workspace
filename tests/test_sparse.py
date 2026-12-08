import re
import unittest

from backend.ingestion.indexes import dense_input
from backend.retrieval.sparse import PHASE_ZERO_PREPROCESSING, sparse_encoder, sparse_text
from llama_index.core.schema import TextNode
from spikes.verify_retrieval import KEYWORDS, SAMPLES


class SparsePreprocessingTests(unittest.TestCase):
    def test_phase_zero_terms_match_only_the_expected_fixture(self):
        encode = sparse_encoder("Qdrant/bm25", PHASE_ZERO_PREPROCESSING,
                                encoder=lambda batch: [set(re.findall(r"\w+", text)) for text in batch])
        documents = encode(list(SAMPLES.values()))
        for term, expected in KEYWORDS.items():
            with self.subTest(term=term):
                (query,) = encode([term])
                hits = [label for label, tokens in zip(SAMPLES, documents, strict=True) if query <= tokens]
                self.assertEqual(hits, [expected])

    def test_preserves_other_paths_and_rejects_unknown_policy(self):
        node = TextNode(text=SAMPLES["firmware_zh"],
                        metadata={"title": "DJI", "heading_path": ["Firmware"], "version_id": "private-id"})
        before = node.model_dump()
        sparse = sparse_text(node.text)
        self.assertIn("V13_01_00_10", sparse)
        self.assertIn("V13.01.00.10", dense_input(node, ["M4T"]))
        self.assertNotIn("V13_01_00_10", dense_input(node, ["M4T"]))
        self.assertNotIn("private-id", dense_input(node, ["M4T"]))
        self.assertEqual(node.model_dump(), before)
        with self.assertRaises(ValueError):
            sparse_encoder("Qdrant/bm25", PHASE_ZERO_PREPROCESSING | {"version": 2})

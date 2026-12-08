import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from llama_index.core.schema import TextNode
from llama_index.readers.web import BeautifulSoupWebReader

from spikes.ag_ui_server import app
from spikes.reader_tables import dji_specs, merge_issue_tables, table_contents
from spikes.verify_ag_ui import RUN_INPUT, verify_wire
from backend.retrieval.sparse import sparse_text
from spikes.verify_sections import (
    EXPECTED_RANGES,
    FIXTURE,
    connect_in_reading_order,
    node_links,
    section_ranges,
)


class PhaseZeroTests(unittest.TestCase):
    def test_dji_reader_preserves_cell_boundaries(self):
        html = Path(__file__).with_name("fixtures").joinpath("dji_specs.html").read_bytes()
        reader = BeautifulSoupWebReader(website_extractor={"enterprise.dji.com": dji_specs})
        with patch("requests.get", return_value=Mock(content=html)):
            (document,) = reader.load_data(["https://enterprise.dji.com/cn/fixture/specs"])
        self.assertEqual(table_contents(document.text), [[["项目", "值"], ["项目 A", "A | B\n12 * 3 & [可选]"]]])

    def test_pdf_merge_keeps_first_continuation_row_and_its_page(self):
        pages = {
            1: "## Issues\n\n| 模块 | 问题 | 措施 |\n| --- | --- | --- |\n| A | a | b |",
            2: "## Issues\n\n| B | c | d |\n| --- | --- | --- |\n| C | e | f |",
        }
        result = merge_issue_tables(pages, [(1, 2)])
        self.assertEqual(table_contents(result), [[
            ["模块", "问题", "措施"], ["A", "a", "b"],
            ["<!-- source-page: 2 --> B", "c", "d"], ["<!-- source-page: 2 --> C", "e", "f"],
        ]])
        self.assertEqual(result.count("<!-- page: 2 -->"), 1)
        self.assertEqual(result.count("## Issues"), 2)

    def test_markdown_ranges_are_keyed_by_position(self):
        headings, ranges = section_ranges(FIXTURE)
        self.assertEqual(headings[1][2], headings[3][2])
        self.assertEqual(ranges, EXPECTED_RANGES)

    def test_split_links_are_rebuilt_in_reading_order(self):
        nodes = [TextNode(id_=identifier) for identifier in ("a", "b", "c")]
        connect_in_reading_order(nodes)
        connect_in_reading_order(nodes[::-1])
        self.assertEqual([node_links(node) for node in nodes], [("b", None), ("c", "a"), (None, "b")])

    def test_ag_ui_relays_tool_call_and_correlated_result(self):
        with TestClient(app) as client:
            response = client.post("/agent/run", json=RUN_INPUT)
            _, call_id = verify_wire(response)
        self.assertEqual(call_id, "call_phase0")

    def test_sparse_preprocessing_preserves_exact_firmware_and_indexes_chinese_bigrams(self):
        self.assertEqual(sparse_text("充电底座 M4T V13.01.00.10").split(),
                         ["充电", "电底", "底座", "M4T", "V13_01_00_10"])

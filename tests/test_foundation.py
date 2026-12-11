import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from sqlite3 import IntegrityError
from unittest.mock import AsyncMock

import httpx
from fastapi.testclient import TestClient

from backend.config import load_settings
from backend.main import create_app
from backend.storage.database import connect, initialize

TABLE_FIELDS = {
    "knowledge_bases": "kb_id name description active_index_config_id config created_at",
    "products": "product_id kb_id name aliases parent_product_id",
    "documents": "document_id kb_id name source_type canonical_url active_version_id created_at",
    "document_versions": "version_id document_id version filename raw_hash original_path markdown_path title product_metadata_source status created_at source_url lang",
    "document_products": "version_id product_id",
    "index_configs": "index_config_id kb_id collection_name chunk_size chunk_overlap chunking_strategy embedding_model embedding_revision sparse_model document_version_ids purpose status created_at sparse_preprocessing deleted_at status_reason",
    "index_versions": "index_config_id version_id status chunk_count",
    "ingestion_jobs": "job_id kb_id document_id version_id state progress error attempts created_at updated_at operation request_json result_json",
    "conversations": "conversation_id kb_id thread_id title created_at",
    "messages": "message_id conversation_id role content tool_calls citations model_requested model_returned latency_ms token_usage error created_at agent_trace missing_citations",
    "experiment_runs": "run_id kb_id query index_config_id mode parameters results answer tool_calls citations latency token_usage notes created_at comparison_id document_version_ids retrieval_latency_ms context_tokens error missing_citations",
}


class FoundationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.settings = replace(load_settings(), data_dir=self.root / "data", chat_key="",
                                model_name="", langfuse_secret_key="", langfuse_public_key="",
                                langfuse_host="", qdrant_url="http://127.0.0.1:6333")

    def test_startup_with_either_chat_setting_blank_and_no_tracing(self):
        for setting in ({"chat_key": "test-key"}, {"model_name": "test-model"}):
            with self.subTest(setting=setting):
                def ready(request):
                    self.assertEqual(str(request.url), "http://127.0.0.1:6333/readyz")
                    return httpx.Response(200)

                provider = AsyncMock(side_effect=AssertionError("unexpected chat request"))
                app = create_app(replace(self.settings, **setting),
                                 health_transport=httpx.MockTransport(ready),
                                 chat_transport=httpx.MockTransport(provider))
                with self.assertLogs("backend.main", level="INFO") as logs, TestClient(app) as client:
                    response = client.get("/health")
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json(), {"sqlite": "ok", "qdrant": "ok", "chat_configured": False})
                    self.assertIsNone(app.state.tracing)
                self.assertIn("Langfuse tracing disabled because keys are blank", "\n".join(logs.output))
                provider.assert_not_called()

    def test_unreachable_qdrant_is_reported_safely(self):
        def unreachable(request):
            raise httpx.ConnectError("private network detail")

        app = create_app(replace(self.settings, chat_key="test-key", model_name="test-model"),
                         health_transport=httpx.MockTransport(unreachable))
        with TestClient(app) as client:
            response = client.get("/health")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"sqlite": "ok", "qdrant": "unavailable", "chat_configured": True})

    def test_schema(self):
        path = initialize(self.settings.data_dir)
        self.assertTrue((path.parent / "original").is_dir())
        self.assertTrue((path.parent / "parsed").is_dir())
        with connect(path) as database:
            self.assertEqual(database.execute("PRAGMA foreign_keys").fetchone(), (1,))
            tables = database.execute("SELECT name FROM sqlite_schema WHERE type = 'table'").fetchall()
            self.assertEqual({name for name, in tables}, TABLE_FIELDS.keys())
            for table, fields in TABLE_FIELDS.items():
                columns = database.execute(f"PRAGMA table_info({table})").fetchall()
                self.assertEqual([column[1] for column in columns], fields.split())
                self.assertTrue(any(column[5] for column in columns))
            indexes = database.execute("PRAGMA index_list(document_versions)").fetchall()
            self.assertIn("document_versions_raw_hash", [row[1] for row in indexes])
            index = database.execute("PRAGMA index_info(document_versions_raw_hash)").fetchall()
            self.assertEqual([row[2] for row in index], ["raw_hash"])

    def test_schema_rejects_invalid_references_and_enum_values(self):
        path = initialize(self.settings.data_dir)
        with connect(path) as database:
            database.execute("INSERT INTO documents(document_id,kb_id,name,source_type) VALUES ('doc','default','Doc','pdf')")
            invalid_queries = [
                "INSERT INTO products(product_id,kb_id,name) VALUES ('p','missing','Product')",
                "UPDATE documents SET source_type='html'",
                "INSERT INTO document_versions(version_id,document_id,version,status) VALUES ('x','doc','v1','unknown')",
            ]
            for purpose, status in (("unknown", "ready"), ("production", "unknown")):
                invalid_queries.append(
                    "INSERT INTO index_configs(index_config_id,kb_id,collection_name,chunk_size,"
                    "chunk_overlap,chunking_strategy,embedding_model,purpose,status) "
                    f"VALUES ('i','default','example',256,0,'sentence','fixture','{purpose}','{status}')"
                )
            for query in invalid_queries:
                with self.subTest(query=query), self.assertRaises(IntegrityError):
                    database.execute(query)

    def test_reopen_preserves_default_and_written_rows(self):
        path = initialize(self.settings.data_dir)
        with connect(path) as database:
            original = database.execute("SELECT * FROM knowledge_bases WHERE kb_id='default'").fetchone()
            database.execute("INSERT INTO knowledge_bases(kb_id,name) VALUES ('other','Other')")
            database.execute("INSERT INTO products(product_id,kb_id,name) VALUES ('prod','other','Product')")
            database.execute("INSERT INTO documents(document_id,kb_id,name,source_type) VALUES ('doc','other','Doc','pdf')")
            database.execute("INSERT INTO document_versions(version_id,document_id,version,title,status) "
                             "VALUES ('version','doc','v1','Firmware V13.01.00.10','processing')")
            database.execute("INSERT INTO document_products(version_id,product_id) VALUES ('version','prod')")
        initialize(self.settings.data_dir)
        with connect(path, read_only=True) as database:
            self.assertEqual(database.execute("SELECT * FROM knowledge_bases WHERE kb_id='default'").fetchall(),
                             [original])
            self.assertEqual(database.execute("SELECT kb_id,name,active_index_config_id FROM knowledge_bases "
                                              "WHERE kb_id='other'").fetchone(), ("other", "Other", None))
            self.assertEqual(database.execute("SELECT product_id,kb_id,name FROM products").fetchone(),
                             ("prod", "other", "Product"))
            self.assertEqual(database.execute("SELECT document_id,kb_id,name,active_version_id FROM documents").fetchone(),
                             ("doc", "other", "Doc", None))
            self.assertEqual(database.execute("SELECT document_id,version,title FROM document_versions").fetchone(),
                             ("doc", "v1", "Firmware V13.01.00.10"))
            self.assertEqual(database.execute("SELECT version_id,product_id FROM document_products").fetchone(),
                             ("version", "prod"))

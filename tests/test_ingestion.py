import json
import socket
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from llama_index.core.node_parser import SentenceSplitter
from qdrant_client import QdrantClient

from backend.config import load_settings
from backend.ingestion import jobs
from backend.ingestion.chunks import build_chunks
from backend.ingestion.fetch import fetch_url, resolve_public
from backend.ingestion.indexes import Indexes, point_filter
from backend.ingestion.jobs import IngestionError
from backend.ingestion.readers import rapidocr_languages
from backend.main import create_app
from backend.retrieval.scope import snapshot
from backend.storage.database import connect, initialize
from backend.storage.files import atomic_write, contained, original_path


class IngestionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.settings = replace(load_settings(), data_dir=Path(folder.name), chat_key="", model_name="",
                                langfuse_public_key="", langfuse_secret_key="")
        self.qdrant = QdrantClient(":memory:", force_disable_check_same_thread=True)
        self.addCleanup(self.qdrant.close)
        stubs = (
            patch.object(Indexes, "client", self.qdrant),
            patch("backend.ingestion.pipeline.tokenizer", return_value=list),
            patch.object(Indexes, "embed", side_effect=self.embed),
            patch("backend.ingestion.indexes.sparse_encoder", return_value=self.fake_sparse),
        )
        for stub in stubs:
            stub.start()
            self.addCleanup(stub.stop)
        self.app = create_app(self.settings, ingestion_namespace="test_ingestion")
        self.client = self.enterContext(TestClient(self.app))

    @staticmethod
    def embed(config, nodes):
        for node in nodes:
            node.embedding = [1.0] + [0.0] * 1023

    @staticmethod
    def fake_sparse(texts):
        return [[1] for _ in texts], [[1.] for _ in texts]

    def wait(self, accepted, kb="default"):
        self.assertEqual(accepted.status_code, 202, accepted.text)
        job_id = accepted.json()["job_id"]
        for _ in range(300):
            job = self.client.get(f"/jobs/{job_id}", params={"kb_id": kb}).json()
            if job["state"] in jobs.TERMINAL:
                return job
            time.sleep(.01)
        self.fail(f"Job {job_id} did not finish")

    def upload(self, filename, content, *, kb="default", doc_id=None, version="v1"):
        endpoint = f"/documents/{doc_id}/versions" if doc_id else "/documents/upload"
        data = {"version": version, "confirmed": "true"} if doc_id else {"version": version}
        return self.wait(self.client.post(endpoint, params={"kb_id": kb}, data=data,
                                          files={"file": (filename, content)}), kb)

    def test_new_ingestion_persists_clean_markdown_and_original_bytes(self):
        content = ('# Kit\n\n<!-- page: 2 -->\n\n![Image](data:image/png;base64,AAAA)\n\n'
                   '![Battery](data:image/png;base64,AAAA "Figure 1")\n\n'
                   '<img src="data:image/jpeg;base64,AAAA" alt="Diagram">\n\n'
                   '| Part | Count |\n|---|---|\n| Cable | 2 |\n\nOCR text.').encode()
        job = self.upload("kit.md", content)
        self.assertEqual(job["state"], "Ready", job)
        doc = job["document_id"]
        with connect(self.app.state.database) as db:
            path, = db.execute("SELECT markdown_path FROM document_versions WHERE document_id=?", (doc,)).fetchone()
        stored = (self.settings.data_dir / path).read_text()
        self.assertEqual(stored.count("<!-- image -->"), 3)
        self.assertEqual(self.client.get(f"/documents/{doc}/original").content, content)
        self.assertEqual(self.client.get(f"/documents/{doc}/parsed").text, stored)
        for removed in ("base64", "![", "<img"):
            self.assertNotIn(removed, stored)
        for kept in ("Battery", "Figure 1", "Diagram", "OCR text.", "| Cable | 2 |", "<!-- page: 2 -->"):
            self.assertIn(kept, stored)

    def test_dedup_versions_failure_and_history(self):
        v1 = self.upload("guide_v1.md", b"# Guide\n\nFirst fact.")
        self.assertEqual(v1["state"], "Ready", v1)
        doc = v1["document_id"]
        same = self.upload("guide_v1.md", b"# Guide\n\nFirst fact.")
        self.assertEqual((same["state"], same["result"]["reason"]), ("Skipped", "same_name_and_hash"))
        for filename, content, reason in (
            ("copy.md", b"# Guide\n\nFirst fact.", "duplicate_hash"),
            ("guide_v1.md", b"# Guide\n\nSecond fact.", "possible_new_version"),
            ("guide_v2.md", b"# Guide\n\nSecond fact.", "possible_version_name"),
        ):
            with self.subTest(reason=reason):
                result = self.upload(filename, content)
                self.assertEqual((result["state"], result["result"]["reason"]), ("Skipped", reason))
        self.assertEqual(sum(self.qdrant.count(c.name).count for c in self.qdrant.get_collections().collections),
                         v1["result"]["chunk_count"])
        v2 = self.upload("guide_v1.md", b"# Guide\n\nSecond fact.", doc_id=doc, version="v2")
        self.assertEqual(v2["state"], "Ready", v2)
        with patch.object(Indexes, "add", side_effect=RuntimeError("upstream body marker")):
            v3 = self.upload("guide_v1.md", b"# Guide\n\nTentative fact.", doc_id=doc, version="v3")
        self.assertEqual(v3["state"], "Failed")
        self.assertEqual(v3["error"], "Qdrant indexing failed.")
        versions = self.client.get(f"/documents/{doc}/versions").json()
        self.assertEqual([(row["version"], row["status"]) for row in versions],
                         [("v1", "archived"), ("v2", "ready"), ("v3", "failed")])
        self.assertIn("Second fact.", self.client.get(f"/documents/{doc}/parsed").text)
        listed, = self.client.get("/documents").json()
        self.assertEqual((listed["original_filename"], listed["active_version"]), ("guide_v1.md", "v2"))
        self.assertRegex(listed["created_at"], r"^\d{4}-\d{2}-\d{2}")
        historical = self.client.get(f"/documents/{doc}/chunks", params={"version_id": v1["version_id"]}).json()
        active = self.client.get(f"/documents/{doc}/chunks").json()
        self.assertIn("First fact.", historical[0]["text"])
        self.assertIn("Second fact.", active[0]["text"])
        self.assertNotEqual(historical[0]["id"], active[0]["id"])
        selection = {"node_id": historical[0]["id"], "version_id": v1["version_id"]}
        self.assertEqual(self.client.get(f"/documents/{doc}/chunks", params=selection).json(), [historical[0]])
        selection["version_id"] = v2["version_id"]
        self.assertEqual(self.client.get(f"/documents/{doc}/chunks", params=selection).json(), [])
        self.assertEqual(self.client.get(f"/documents/{doc}/parsed", params={"kb_id": "other"}).status_code, 404)

    def test_url_and_kb_scope(self):
        html = b'<html lang="zh-CN"><main><h1>Fixture</h1><p>Known fact.</p></main></html>'
        with patch("backend.ingestion.pipeline.fetch_url",
                   return_value=(html, "https://example.com/final", "text/html")) as fetch:
            first = self.wait(self.client.post("/documents/url", json={"url": "HTTPS://EXAMPLE.com:443/#fragment"}))
            self.assertEqual(first["state"], "Ready", first)
            repeat = self.wait(self.client.post("/documents/url", json={"url": "https://example.com/"}))
            self.assertEqual((repeat["state"], repeat["result"]["reason"]), ("Skipped", "source_exists"))
            self.assertEqual(fetch.call_count, 1)
        doc = first["document_id"]
        self.assertEqual(self.client.get(f"/documents/{doc}/original").content, html)
        result = self.client.get(f"/documents/{doc}/versions").json()[0]
        self.assertEqual((result["source_url"], result["lang"]), ("https://example.com/final", "zh-CN"))
        with connect(self.app.state.database) as connection:
            connection.execute("INSERT INTO knowledge_bases(kb_id,name) VALUES ('other','Other')")
        for kb in ("default", "other"):
            job = self.upload("same.md", b"# Shared\n\nA shared fact.", kb=kb)
            self.assertEqual(job["state"], "Ready", job)

    def test_reindex_uses_existing_files_and_delete_retries(self):
        v1 = self.upload("guide.md", b"# Guide\n\nOlder fact.")
        doc = v1["document_id"]
        v2 = self.upload("guide.md", b"# Guide\n\nKnown fact.", doc_id=doc, version="v2")
        version_ids = [v1["version_id"], v2["version_id"]]
        database = self.app.state.database
        previous = snapshot(database, "default")

        def chunks():
            return {version: self.client.get(f"/documents/{doc}/chunks", params={"version_id": version}).json()
                    for version in version_ids}

        before = chunks()
        files_before = {path: path.read_bytes() for path in self.settings.data_dir.rglob("*.md")}
        with patch("backend.ingestion.pipeline.indexed_version", side_effect=RuntimeError("fixture publication failure")):
            failed = self.wait(self.client.post("/indexes/reindex", json={"chunk_size": 512}))
        self.assertEqual(failed["state"], "Failed")
        self.assertEqual(snapshot(database, "default").index, previous.index)
        self.assertEqual(self.qdrant.get_aliases().aliases[0].collection_name, previous.index["collection_name"])
        self.assertEqual(chunks(), before)

        rebuilt = self.wait(self.client.post(f"/jobs/{failed['job_id']}/retry"))
        self.assertEqual(rebuilt["state"], "Ready", rebuilt)
        current = snapshot(database, "default")
        collection = current.index["collection_name"]
        self.assertNotEqual(collection, previous.index["collection_name"])
        self.assertEqual(self.qdrant.get_aliases().aliases[0].collection_name, collection)
        self.assertEqual(current.active, previous.active)
        self.assertEqual({key: row["status"] for key, row in current.versions.items()},
                         dict(zip(version_ids, ("archived", "ready"), strict=True)))
        after = chunks()
        with connect(database) as db:
            counts = dict(db.execute("SELECT version_id,chunk_count FROM index_versions "
                                     "WHERE index_config_id=? AND status='ready'", (current.index["index_config_id"],)))
        self.assertEqual(set(counts), set(version_ids))
        for version in version_ids:
            self.assertNotEqual(after[version][0]["id"], before[version][0]["id"])
            self.assertEqual(after[version][0]["text"], before[version][0]["text"])
            self.assertEqual(counts[version], self.qdrant.count(
                collection, count_filter=point_filter("default", doc, version), exact=True).count)
        self.assertEqual(files_before, {path: path.read_bytes() for path in self.settings.data_dir.rglob("*.md")})
        with patch.object(self.qdrant, "delete", side_effect=RuntimeError("private details")):
            failed = self.wait(self.client.delete(f"/documents/{doc}"))
        self.assertEqual(failed["state"], "Failed")
        self.assertNotIn("private details", failed["error"])
        done = self.wait(self.client.post(f"/jobs/{failed['job_id']}/retry"))
        self.assertEqual(done["state"], "Ready", done)
        self.assertEqual(self.client.get("/documents").json(), [])
        self.assertEqual(sum(self.qdrant.count(c.name).count for c in self.qdrant.get_collections().collections), 0)
        self.assertTrue(all(not path.exists() for path in files_before))

    def test_preprocessing_rebuild_trigger(self):
        version = self.upload("M4T.md", b"# M4T\n\nKnown fact.")
        with connect(self.app.state.database) as connection:
            active = version["result"]["index_config_id"]
            connection.execute("UPDATE index_configs SET sparse_preprocessing=NULL WHERE index_config_id=?", (active,))
        self.app.state.ingestion.queue_preprocessing_rebuilds()
        self.app.state.ingestion.queue_preprocessing_rebuilds()
        with connect(self.app.state.database, rows=True) as connection:
            waiting = connection.execute("SELECT * FROM ingestion_jobs WHERE operation='reindex'").fetchall()
            self.assertEqual(len(waiting), 1)
            policy = json.loads(waiting[0]["request_json"])["config"]["sparse_preprocessing"]
            self.assertEqual(json.loads(policy)["version"], 1)
        self.assertTrue(jobs.run_one(self.app.state.ingestion))
        result = self.client.get(f"/jobs/{waiting[0]['job_id']}").json()
        self.assertEqual(result["state"], "Ready", result)
        self.assertNotEqual(result["result"]["index_config_id"], active)
        chunks = self.client.get(f"/documents/{version['document_id']}/chunks").json()
        self.assertNotIn("raw_body", chunks[0])
        self.assertTrue(chunks[0]["text"].endswith("# M4T\n\nKnown fact."))

    def test_challenge_failure_and_retry_limit(self):
        challenge = b"<html><head><title>Just a moment</title></head><body></body></html>"
        with patch("backend.ingestion.pipeline.fetch_url",
                   return_value=(challenge, "https://example.com/challenge", "text/html")):
            failed = self.wait(self.client.post("/documents/url", json={"url": "https://example.com/challenge"}))
            self.assertEqual(failed["state"], "Failed")
            self.assertIn("challenge", failed["error"])
            for attempt in (2, 3):
                failed = self.wait(self.client.post(f"/jobs/{failed['job_id']}/retry"))
                self.assertEqual((failed["state"], failed["attempts"]), ("Failed", attempt))
        self.assertEqual(self.client.post(f"/jobs/{failed['job_id']}/retry").status_code, 409)

    def test_pdf_url_dispatch_and_javascript_only_page(self):
        pdf_bytes = b"%PDF-1.7\nfixture"
        with patch("backend.ingestion.pipeline.fetch_url", return_value=(
            pdf_bytes, "https://example.com/download", "application/pdf",
        )), patch("backend.ingestion.readers.docling_markdown", return_value=(
            "# PDF fixture\n\nKnown content.", "", None,
        )) as convert:
            added = self.wait(self.client.post("/documents/url", json={"url": "https://example.com/download"}))
        self.assertEqual(added["state"], "Ready", added)
        self.assertEqual(convert.call_args.args[0].suffix, ".pdf")
        self.assertEqual(self.client.get(f"/documents/{added['document_id']}/original").content, pdf_bytes)

        html = b'<main id="app"></main><script>document.querySelector("main").textContent = "Only rendered";</script>'
        with patch("backend.ingestion.pipeline.fetch_url",
                   return_value=(html, "https://example.com/dynamic", "text/html")):
            failed = self.wait(self.client.post("/documents/url", json={"url": "https://example.com/dynamic"}))
        self.assertEqual(failed["state"], "Failed")
        self.assertIn("empty shell", failed["error"])


class IngestionHelperTests(unittest.TestCase):
    def test_ocr_language_selection_is_explicit(self):
        self.assertEqual(rapidocr_languages(("zh", "en")), ["ch"])
        self.assertEqual(rapidocr_languages(("en", "zh")), ["ch"])
        self.assertEqual(rapidocr_languages(("en",)), ["iso:en"])
        with self.assertRaisesRegex(IngestionError, "one language"):
            rapidocr_languages(("zh", "fr"))

    def test_schema_migration_and_contained_atomic_writes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            db = root / "app.db"
            schema = Path(__file__).resolve().parents[1] / "backend" / "storage" / "schema.sql"
            with connect(db) as connection:
                connection.executescript(schema.read_text())
                connection.execute("INSERT INTO documents(document_id,kb_id,name,source_type) VALUES ('d','default','Doc','pdf')")
                connection.execute("INSERT INTO document_versions(version_id,document_id,version,status) VALUES ('v','d','v1','ready')")
                connection.execute("UPDATE documents SET active_version_id='v'")
            initialize(root)
            initialize(root)
            with connect(db) as connection:
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(connection.execute("SELECT active_version_id FROM documents").fetchone(), ("v",))
            with self.assertRaises(ValueError):
                original_path("../escape", "v1", "md")
            with self.assertRaises(ValueError):
                contained(root, "../escape")
            artifact = root / "original" / "test"
            expected = atomic_write(artifact, (b"abc",), 3, hash_bytes=True)
            self.assertEqual(expected, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
            with self.assertRaises(ValueError):
                atomic_write(artifact, (b"large",), 3)
            self.assertEqual(artifact.read_bytes(), b"abc")

    def test_private_targets_and_redirect_are_rejected_before_connecting(self):
        for ip in ("127.0.0.1", "192.168.1.1", "169.254.169.254", "168.63.129.16", "::1", "fe80::1"):
            with self.subTest(ip=ip), patch("socket.getaddrinfo", return_value=[
                (socket.AF_INET, socket.SOCK_STREAM, 0, "", (ip, 443)),
            ]):
                with self.assertRaisesRegex(IngestionError, "non-public"):
                    resolve_public("example.com", 443, 1)
        headers = Mock(status=302)
        headers.getheader.return_value = "http://127.0.0.1/private"
        connection = Mock()
        connection.getresponse.return_value.__enter__ = Mock(return_value=headers)
        connection.getresponse.return_value.__exit__ = Mock(return_value=False)
        opened = Mock(return_value=connection)
        resolve = Mock(side_effect=["93.184.216.34", IngestionError("Blocked private destination")])
        with self.assertRaisesRegex(IngestionError, "private"):
            fetch_url("https://example.com", load_settings().parameters["parsing"], resolve=resolve, connect=opened)
        self.assertEqual(opened.call_count, 1)
        self.assertEqual(resolve.call_args.args[0], "127.0.0.1")

    def test_fetch_limits_and_connection_headers(self):
        config = load_settings().parameters["parsing"] | {"max_file_size_mb": 0, "max_redirects": 0}
        response = Mock(status=200)
        response.getheader.side_effect = lambda key, default=None: default
        response.read1.return_value = b"oversized block"
        connection = Mock()
        connection.getresponse.return_value.__enter__ = Mock(return_value=response)
        connection.getresponse.return_value.__exit__ = Mock(return_value=False)
        opened = Mock(return_value=connection)
        resolver = Mock(return_value="93.184.216.34")
        with self.assertRaisesRegex(IngestionError, "size limit"):
            fetch_url("https://example.com", config, resolve=resolver, connect=opened)
        self.assertIn("User-Agent", connection.request.call_args.kwargs["headers"])
        self.assertEqual(opened.call_args.args[1], "93.184.216.34")
        response.status = 302
        response.getheader.side_effect = None
        response.getheader.return_value = "https://example.com/next"
        with self.assertRaisesRegex(IngestionError, "redirect limit"):
            fetch_url("https://example.com", config, resolve=resolver, connect=opened)
        with self.assertRaisesRegex(IngestionError, "timed out"):
            fetch_url("https://example.com", config, resolve=Mock(side_effect=TimeoutError), connect=opened)

    def test_restart_requeues_interrupted_job_with_same_identifier(self):
        with tempfile.TemporaryDirectory() as root:
            database = initialize(Path(root))
            job_id = jobs.enqueue(database, "default", "ingest", {"version": "v1"})
            self.assertEqual(jobs.claim(database)["job_id"], job_id)
            self.assertIsNone(jobs.claim(database))
            jobs.update(database, job_id, "Indexing")
            jobs.recover(database)
            self.assertEqual(jobs.get_job(database, "default", job_id)["state"], "Pending")
            self.assertEqual(jobs.claim(database)["job_id"], job_id)
            self.assertEqual(jobs.get_job(database, "default", job_id)["attempts"], 1)

    def test_table_chunks_and_final_relationships(self):
        header = "| Item | Value |\n| --- | --- |"
        table = header + "\n" + "\n".join(f"| Row {number} | {'entry ' * 10} |" for number in range(6))
        metadata = {"document_id": "doc", "version_id": "version", "title": "Title"}
        config = {"index_config_id": "fixture", "chunk_size": 128, "chunk_overlap": 0}
        native = SentenceSplitter(chunk_size=128, chunk_overlap=0, tokenizer=list).split_text(table)
        self.assertTrue(any("entry" in chunk and header not in chunk for chunk in native))
        nodes = build_chunks("# Title\n\n" + table, metadata, config, list)
        tables = [node for node in nodes if node.text.split("\n\n", 1)[1].startswith("|")]
        self.assertGreater(len(tables), 1)
        self.assertTrue(all(node.text.split("\n\n", 1)[1].startswith(header) and len(node.text) <= 128 for node in tables))
        self.assertTrue(all(node.metadata["heading_path"] == ["Title"] for node in tables))
        for index, node in enumerate(nodes):
            expected = nodes[index + 1].id_ if index < len(nodes) - 1 else None
            self.assertEqual(node.metadata["next_node_id"], expected)
        different = build_chunks("# Title\n\n" + table, metadata, config | {"index_config_id": "next"}, list)
        self.assertTrue({node.id_ for node in nodes}.isdisjoint(node.id_ for node in different))
        oversize = header + "\n| Root cause | " + "very long workaround " * 20 + "|"
        fragments = build_chunks(oversize, metadata, config, list)
        self.assertGreater(len(fragments), 1)
        self.assertTrue(all(node.text.split("\n\n", 1)[1].startswith(header) and "Root cause" in node.text for node in fragments))

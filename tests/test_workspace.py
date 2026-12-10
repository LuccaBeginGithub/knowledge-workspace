import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from pypdfium2 import PdfDocument

from backend.config import load_settings
from backend.ingestion.indexes import Indexes
from backend.main import create_app
from backend.storage.database import connect, initialize
from fixtures.openrouter import Frames, TEST_KEY, TOOLS

BROWSER_TOOLS = {
    "open_document", "navigate_to_page", "show_parsed_document",
    "navigate_to_section", "show_chunks", "show_document_version",
}


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(folder)
        self.settings = replace(load_settings(), data_dir=self.root, chat_key=TEST_KEY, model_name="fixture-model",
                                langfuse_public_key="", langfuse_secret_key="")
        self.db = initialize(self.root)
        self.markdown = ("<!-- page: 1 -->\n\n# 重复标题\n\n| A | B |\n|---|---|\n| 1 | 2 |\n"
                         "\n<!-- page: 3 -->\n\n# 重复标题\n\nPage three fact.\n")
        (self.root / "parsed/demo.md").write_text(self.markdown)
        (self.root / "parsed/old.md").write_text("# Archived\n\nOld fact.\n")
        with PdfDocument.new() as pdf:
            for _ in range(3):
                pdf.new_page(50, 50).close()
            pdf.save(self.root / "original/demo.pdf")
        (self.root / "original/static.html").write_text(
            '<body><p>Snapshot text</p><a href="https://example.com">Saved link</a>'
            '<script>document.body.append("script marker")</script><img src="https://example.com/image"></body>'
        )
        index = Indexes(self.settings, self.db, "test_workspace").candidate("default", "fixture")["index_config_id"]
        with connect(self.db) as db:
            db.execute("INSERT INTO knowledge_bases(kb_id,name) VALUES ('other','Other')")
            db.execute("INSERT INTO documents(document_id,kb_id,name,source_type) VALUES "
                       "('doc','default','PDF via URL','url'),('site','default','HTML','url')")
            db.executemany("INSERT INTO document_versions(version_id,document_id,version,filename,original_path,"
                           "markdown_path,status) VALUES (?,?,?,?,?,?,?)", [
                               ("current", "doc", "v2", "demo.pdf", "original/demo.pdf", "parsed/demo.md", "ready"),
                               ("old", "doc", "v1", "demo.pdf", "original/demo.pdf", "parsed/old.md", "archived"),
                               ("html", "site", "v1", "static.html", "original/static.html", "parsed/demo.md", "ready"),
                           ])
            db.execute("UPDATE documents SET active_version_id='current' WHERE document_id='doc'")
            db.execute("UPDATE documents SET active_version_id='html' WHERE document_id='site'")
            db.execute("UPDATE index_configs SET status='ready' WHERE index_config_id=?", (index,))
            db.execute("UPDATE knowledge_bases SET active_index_config_id=? WHERE kb_id='default'", (index,))
            db.execute("INSERT INTO index_versions(index_config_id,version_id,status) "
                       "SELECT ?,version_id,'ready' FROM document_versions", (index,))

    def test_document_views_anchor_pages_and_isolate_kb(self):
        with TestClient(create_app(self.settings)) as client:
            self.assertEqual(client.get("/documents/doc/view").json()["page_count"], 3)
            self.assertEqual(client.get("/documents/doc/view").json()["kind"], "pdf")
            self.assertEqual(client.get("/documents/doc/original?inline=true").headers["content-type"], "application/pdf")
            self.assertTrue(client.get("/documents/doc/original").headers["content-disposition"].startswith("attachment"))
            self.assertTrue(client.get("/documents/doc/pages/3").content.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual(client.get("/documents/doc/pages/4").status_code, 404)
            outline = client.get("/documents/doc/outline").json()
            self.assertEqual(outline, client.get("/documents/doc/outline").json())
            self.assertEqual([section["title"] for section in outline["sections"]], ["重复标题", "重复标题"])
            anchors = {section["section_id"] for section in outline["sections"]}
            self.assertEqual(len(anchors), 2)
            self.assertTrue(all(f'id="{anchor}"' in outline["html"] for anchor in anchors))
            self.assertIn("<table>", outline["html"])
            archived = client.get("/documents/doc/outline?version_id=old").json()
            self.assertEqual(archived["sections"][0]["title"], "Archived")
            self.assertTrue(anchors.isdisjoint(section["section_id"] for section in archived["sections"]))
            self.assertEqual(client.get("/documents/doc/outline?version_id=html").status_code, 404)
            self.assertEqual(client.get("/documents/doc/outline?kb_id=other").status_code, 404)
            snapshot = client.get("/documents/site/snapshot")
            self.assertIn("Snapshot text", snapshot.text)
            self.assertIn("default-src 'none'", snapshot.headers["content-security-policy"])
            self.assertNotIn("https://example.com", snapshot.text)
            self.assertNotIn("script marker", snapshot.text)

    def test_jobs_index_and_conversations_are_scoped(self):
        with TestClient(create_app(self.settings)) as client:
            self.assertEqual(client.get("/jobs").json(), [])
            self.assertEqual(client.get("/conversations").json(), [])
            self.assertIsNone(client.get("/indexes/production?kb_id=other").json()["index_config_id"])
            self.assertEqual(client.get("/indexes/production").json()["chunk_sizes"], [128, 256, 512, 1024])
            with connect(self.db) as db:
                db.executemany("INSERT INTO ingestion_jobs(job_id,kb_id,state,operation,request_json) VALUES (?,?,?,'ingest','{}')",
                               [("recent", "default", "Ready"), ("running", "default", "Parsing"), ("foreign", "other", "Failed")])
                db.execute("INSERT INTO conversations(conversation_id,kb_id,thread_id) VALUES ('chat','default','thread')")
                db.execute("INSERT INTO messages(message_id,conversation_id,role,content) VALUES ('m','chat','user','Question')")
            self.assertEqual([job["job_id"] for job in client.get("/jobs?limit=1").json()], ["running"])
            self.assertEqual([job["job_id"] for job in client.get("/jobs?kb_id=other").json()], ["foreign"])
            self.assertEqual(client.get("/conversations").json(), [{"thread_id": "thread", "title": "Question"}])
            self.assertEqual(client.get("/conversations/thread").json()[0]["content"], "Question")
            self.assertEqual(client.get("/conversations/thread?kb_id=other").status_code, 404)

    def test_workspace_page_read_and_navigation_events(self):
        def chat(request):
            body = json.loads(request.content)
            self.assertEqual({tool["function"]["name"] for tool in body["tools"]}, TOOLS | BROWSER_TOOLS)
            results = [message for message in body["messages"] if message["role"] == "tool"]
            if not results:
                self.assertIn('"active_page":3', body["messages"][-1]["content"])
                name, args = "read_document", {"document_id": "doc", "version_id": "current", "page": 3}
            elif len(results) == 1:
                read = json.loads(results[0]["content"])
                self.assertEqual((read["page_start"], read["page_end"]), (3, 3))
                self.assertIn("Page three fact", read["content"])
                self.assertNotIn("| A | B |", read["content"])
                name, args = "show_document_version", {"document_id": "doc", "version_id": "old"}
            else:
                self.assertEqual(json.loads(results[1]["content"])["navigation"]["version_id"], "old")
                text = "The displayed page contains the documented example. " * 3 + "Page three fact. [E1]"
                return httpx.Response(200, stream=Frames([{"role": "assistant", "content": text}], "stop", 2, 0))
            return httpx.Response(200, stream=Frames([{"role": "assistant", "tool_calls": [{
                "id": f"tool-{len(results)}", "index": 0, "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)},
            }]}], "tool_calls", len(results), 0))

        state = {"thread_id": "thread", "knowledge_base_id": "default", "active_document_id": "doc",
                 "active_version_id": "current", "active_page": 3, "selected_sources": ["doc"], "selected_text": ""}
        payload = {"threadId": "thread", "runId": "workspace", "messages": [
            {"id": "msg", "role": "user", "content": "What is on this page? Then show the old version."}
        ], "forwardedProps": {"workspaceState": state}}
        with patch("backend.agent.tools.tokenizer", return_value=list), TestClient(
            create_app(self.settings, chat_transport=httpx.MockTransport(chat))
        ) as client:
            response = client.post("/agent/run", json=payload)
            events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
            self.assertEqual(events[-1]["type"], "RUN_FINISHED")
            activities = [event["value"] for event in events if event.get("name") == "workspace.activity"]
            self.assertEqual(activities[0]["arguments"]["page"], 3)
            self.assertIsInstance(activities[0]["latency_ms"], int)
            nav = next(event["value"] for event in events if event.get("name") == "workspace.navigation")
            self.assertEqual((nav["document_id"], nav["version_id"], nav["tab"]), ("doc", "old", "Original"))
            citations = next(event["snapshot"]["citations"] for event in events if event["type"] == "STATE_SNAPSHOT")
            self.assertEqual((citations[0]["version_id"], citations[0]["page_start"]), ("current", 3))
            self.assertGreater(sum(event["type"] == "TEXT_MESSAGE_CONTENT" for event in events), 1)
            self.assertEqual(client.get("/documents/doc/view").json()["version_id"], "current")
            state["active_page"] = 4
            self.assertIn("outside the selected PDF", client.post("/agent/run", json=payload).text)
            state["active_page"] = 3
            state["thread_id"] = "different-thread"
            self.assertIn("different conversation", client.post("/agent/run", json=payload).text)
            state["thread_id"] = "thread"
            state["active_version_id"] = "html"
            self.assertIn("Document version is unavailable", client.post("/agent/run", json=payload).text)

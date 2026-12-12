import json
import sqlite3
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient

from backend.config import load_settings
from backend.ingestion.indexes import Indexes
from backend.main import create_app
from backend.storage.database import connect, initialize, migrate_ingestion
from fixtures.openrouter import Frames, RUN_INPUT

QUERY = "Which archive light appears here?"
BODY = b"# Example\n\nThe archive light is blue. Blue light marks the archive."
LATER = b"# New source\n\nPurple light is a later source."


class LabTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.settings = replace(load_settings(), data_dir=Path(folder), chat_key="test-lab-key",
                                model_name="fixture-model", langfuse_public_key="", langfuse_secret_key="")
        self.qdrant = QdrantClient(":memory:", force_disable_check_same_thread=True)
        self.addCleanup(self.qdrant.close)
        self.provider_calls = []
        model = Mock()
        model.get_query_embedding.return_value = [1.] + [0.] * 1023
        for target, attributes in (
            (Indexes, {"client": self.qdrant, "embed": Mock(side_effect=self.embed)}),
            ("backend.ingestion.pipeline", {"tokenizer": Mock(return_value=list)}),
            ("backend.ingestion.indexes", {"sparse_encoder": Mock(return_value=self.sparse)}),
            ("backend.experiments.indexes", {"tokenizer": Mock(return_value=list)}),
            ("backend.experiments.retrieval", {"tokenizer": Mock(return_value=list)}),
            ("backend.experiments.runs", {"tokenizer": Mock(return_value=list)}),
            ("backend.agent.tools", {"tokenizer": Mock(return_value=list)}),
            ("backend.retrieval.search", {"sparse_encoder": Mock(return_value=self.sparse),
                                          "embedding_model": Mock(return_value=model)}),
        ):
            self.enterContext(patch.multiple(target, **attributes))
        self.app = create_app(self.settings, ingestion_namespace="test_lab",
                              chat_transport=httpx.MockTransport(self.provider))
        self.client = self.enterContext(TestClient(self.app))

    def provider(self, request):
        body = json.loads(request.content)
        self.provider_calls.append(body)
        if body["stream"]:
            if not body.get("tools"):
                self.assertIn("[E1]", body["messages"][-1]["content"])
                return httpx.Response(200, stream=Frames([{"role": "assistant", "content": "Blue. [E1]"}], "stop", "final", 0))
            evidence = [message for message in body["messages"] if message["role"] == "tool"]
            if evidence:
                self.assertTrue(evidence[-1]["content"].startswith("[E1] "))
                delta = {"role": "assistant", "content": "The archive light is blue. [E1]"}
                return httpx.Response(200, stream=Frames([delta], "stop", 1, 0))
            delta = {"role": "assistant", "tool_calls": [{
                "id": "search-1", "index": 0, "type": "function", "function": {
                    "name": "search", "arguments": json.dumps({"query": QUERY, "top_k": 5}),
                },
            }]}
            return httpx.Response(200, stream=Frames([delta], "tool_calls", 0, 0))
        content = body["messages"][-1]["content"]
        answer = "The archive light is blue. [E1]" if "Retrieved passages" in content else "A direct answer."
        return httpx.Response(200, json={
            "id": "fixture", "object": "chat.completion", "created": 1, "model": "fixture-returned-model",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": answer}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 6, "total_tokens": 18},
        })

    @staticmethod
    def embed(config, nodes):
        for node in nodes:
            node.embedding = [1.] + [0.] * 1023

    @staticmethod
    def sparse(texts):
        return [[1] for _ in texts], [[1.] for _ in texts]

    def wait(self, response):
        self.assertEqual(response.status_code, 202, response.text)
        job_id = response.json()["job_id"]
        for _ in range(200):
            job = self.client.get(f"/jobs/{job_id}").json()
            if job["state"] in {"Failed", "Ready", "Skipped"}:
                return job
            time.sleep(.01)
        self.fail(f"Job {job_id} did not complete.")

    def upload(self, name="example.md", content=BODY):
        job = self.wait(self.client.post("/documents/upload", files={"file": (name, content)}))
        self.assertEqual(job["state"], "Ready", job)
        return job

    def build(self, version, **options):
        job = self.wait(self.client.post("/indexes/build", json={"version_ids": [version], **options}))
        self.assertEqual(job["state"], "Ready", job)
        return job["result"]

    def search(self, index, **filters):
        response = self.client.post("/retrieval/test", json={"index_config_id": index, "query": QUERY, **filters})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_preview_scope_and_strategies(self):
        text = "# Table\n\n" + "| Key | Description |\n|---|---|\n" + "".join(
            f"| Name {i} | {'table words ' * 3} |\n" for i in range(10)
        )
        version = self.upload(content=text.encode())["version_id"]
        with patch.object(Indexes, "embed", side_effect=AssertionError("Preview used embeddings")), patch(
            "backend.ingestion.pipeline.parse", side_effect=AssertionError("Preview parsed source"),
        ):
            base = {"version_ids": [version], "chunk_size": 128}
            structural = self.client.post("/chunking/preview", json=base).json()
            sentence = self.client.post("/chunking/preview", json=base | {"strategy": "sentence"}).json()
        self.assertEqual(structural["table_warnings"], [])
        self.assertTrue(sentence["table_warnings"])
        self.assertEqual(sum(bin["count"] for bin in sentence["token_distribution"]), sentence["chunk_count"])
        self.assertNotEqual([x["content"] for x in structural["chunks"]], [x["content"] for x in sentence["chunks"]])
        rejected = self.client.post("/chunking/preview", json=base | {"sparse_model": "unconfigured"})
        self.assertEqual(rejected.status_code, 422)

    def test_frozen_indexes_isolated_and_safely_deleted(self):
        item = self.upload()
        version, production = item["version_id"], item["result"]["index_config_id"]
        preview = self.client.post("/chunking/preview", json={"version_ids": [version]}).json()
        built = self.build(version)
        experiment = built["index_config_id"]
        self.assertEqual(built["chunk_count"], preview["chunk_count"])
        experiment_hits = self.search(experiment)["chunks"]
        new = self.upload("later.md", LATER)["version_id"]
        self.assertEqual(self.search(experiment)["chunks"], experiment_hits)
        production_hits = self.search(production)["chunks"]
        self.assertIn(new, {chunk["version_id"] for chunk in production_hits})
        self.assertTrue({chunk["node_id"] for chunk in production_hits}.isdisjoint(
            chunk["node_id"] for chunk in experiment_hits))
        self.assertEqual(self.client.delete(f"/indexes/{production}").status_code, 409)
        for filters in ({"version_ids": [new]}, {"index_config_id": "foreign", "version_ids": [version]}):
            response = self.client.post("/retrieval/test", json={"query": QUERY, "index_config_id": experiment} | filters)
            self.assertEqual(response.status_code, 422)
        for operation in ("semantic", "keyword", "hybrid"):
            self.assertEqual(self.search(experiment, mode=operation, score_threshold=999)["chunks"], [])
            self.assertEqual(self.search(experiment, mode=operation)["chunks"][0]["rank"], 1)
        self.assertEqual(self.client.delete(f"/documents/{item['document_id']}").status_code, 409)
        with patch.object(self.qdrant, "delete_collection", side_effect=RuntimeError("temporary cleanup failure")):
            failed = self.wait(self.client.delete(f"/indexes/{experiment}"))
        self.assertEqual(failed["state"], "Failed")
        self.assertEqual(self.search(production)["chunks"], production_hits)
        self.assertEqual(self.wait(self.client.post(f"/jobs/{failed['job_id']}/retry"))["state"], "Ready")
        for _ in range(2):
            self.assertEqual(self.wait(self.client.delete(f"/indexes/{experiment}"))["state"], "Ready")
        self.assertEqual(self.search(production)["chunks"], production_hits)
        info = self.client.get("/indexes").json()
        row = next(row for row in info["indexes"] if row["index_config_id"] == experiment)
        self.assertEqual((row["status"], row["document_version_ids"]), ("deleted", [version]))
        self.assertFalse(self.qdrant.collection_exists(row["collection_name"]))
        self.assertEqual(self.client.get(f"/documents/{item['document_id']}/original").content, BODY)

    def test_failed_build_retry_and_promotion(self):
        seeded = self.upload()
        document = seeded["document_id"]
        original = seeded["result"]["index_config_id"]
        with patch.object(Indexes, "validate", side_effect=RuntimeError("private fixture error")):
            failed = self.wait(self.client.post("/indexes/build", json={"version_ids": [document], "chunk_size": 512}))
        self.assertEqual((failed["state"], failed["error"]), ("Failed", "The experiment index could not be built."))
        retried = self.wait(self.client.post(f"/jobs/{failed['job_id']}/retry"))
        experiment = retried["result"]["index_config_id"]
        self.assertEqual(retried["state"], "Ready")
        later = self.upload("later.md", LATER)["version_id"]
        self.assertEqual(self.client.post(f"/indexes/{experiment}/activate", json={"confirmed": False}).status_code, 409)
        with patch("backend.ingestion.pipeline.indexed_version", side_effect=RuntimeError("publish failed")):
            rejected = self.wait(self.client.post(f"/indexes/{experiment}/activate", json={"confirmed": True}))
        self.assertEqual(rejected["state"], "Failed")
        failed_catalog = self.client.get("/indexes").json()
        self.assertEqual(failed_catalog["active_index_config_id"], original)
        self.assertTrue(any(row["purpose"] == "production" and row["status"] == "failed"
                            for row in failed_catalog["indexes"]))
        result = self.wait(self.client.post(f"/jobs/{rejected['job_id']}/retry"))
        self.assertEqual(result["state"], "Ready")
        promoted = result["result"]["index_config_id"]
        catalog = self.client.get("/indexes").json()
        self.assertNotIn(promoted, {original, experiment})
        self.assertEqual(catalog["active_index_config_id"], promoted)
        self.assertEqual(catalog["indexes"][0]["chunk_size"], 512)
        self.assertEqual(set(catalog["indexes"][0]["document_version_ids"]), {document, later})
        self.assertEqual(self.upload("after-promotion.md", b"# New\n\nAn additional fixture.")["result"]["index_config_id"],
                         promoted)
        self.assertEqual(self.wait(self.client.delete(f"/documents/{document}?confirmed=true"))["state"], "Ready")
        catalog = self.client.get("/indexes").json()
        frozen = next(row for row in catalog["indexes"] if row["index_config_id"] == experiment)
        self.assertEqual((frozen["status"], frozen["document_version_ids"]), ("failed", [document]))

    def test_agentic_trial_finishes_with_admitted_evidence_at_budget(self):
        index = self.build(self.upload()["version_id"])["index_config_id"]
        with patch.dict(self.settings.parameters["agent"], max_tool_calls=1):
            response = self.client.post("/experiments/run", json={"query": QUERY, "trials": [
                {"run_mode": mode, "index_config_id": index} for mode in ("agentic_rag", "retrieval_only")]})
        trial = response.json()["trials"][0]
        self.assertIsNone(trial["error"])
        self.assertEqual(trial["parameters"]["retrieval_stop_reason"], "tool_calls")
        self.assertEqual(trial["citations"][0]["status"], "verified")
        self.assertEqual(len(trial["tool_calls"]), 1)

    def test_four_trial_modes_citations_history_and_traces(self):
        tracer = Mock()
        self.app.state.tracing = tracer
        response = self.client.post("/experiments/run", json={"query": QUERY, "trials": [
            {"run_mode": "direct_llm"}, {"run_mode": "direct_llm"},
        ]})
        self.assertEqual(response.status_code, 200, response.text)
        direct = response.json()["trials"][0]
        self.assertEqual((direct["index_config_id"], direct["context_tokens"], direct["results"]), (None, 0, []))
        self.assertEqual(self.provider_calls[0]["messages"][-1]["content"], QUERY)
        index = self.build(self.upload()["version_id"])["index_config_id"]
        response = self.client.post("/experiments/run", json={"query": QUERY, "trials": [
            {"run_mode": mode, "index_config_id": index}
            for mode in ("retrieval_only", "fixed_rag", "agentic_rag")
        ]})
        self.assertEqual(response.status_code, 200, response.text)
        group = response.json()
        raw, fixed, agent = group["trials"]
        self.assertEqual(raw["token_usage"]["completion_tokens"], 0)
        self.assertEqual(len(self.provider_calls), 5)
        for row in (fixed, agent):
            self.assertIn("blue", row["answer"])
            self.assertEqual(row["citations"][0]["status"], "verified")
            self.assertGreater(row["token_usage"]["completion_tokens"], 0)
        self.assertEqual(fixed["tool_calls"], [])
        self.assertEqual(agent["tool_calls"][0]["arguments"]["top_k"], 5)
        self.assertEqual(agent["tool_calls"][0]["name"], "search")
        self.assertEqual(tracer.start_observation.call_count, 5)
        self.assertEqual(tracer.start_observation.return_value.end.call_count, 5)
        self.assertEqual(self.client.get("/conversations").json(), [])
        run_id = fixed["run_id"]
        self.assertEqual(self.client.patch(f"/experiments/{run_id}", json={"notes": "Manual assessment."}).status_code, 200)
        self.assertEqual(self.wait(self.client.delete(f"/indexes/{index}"))["state"], "Ready")
        reopened = self.client.get(f"/experiments/{group['comparison_id']}").json()["trials"]
        self.assertEqual([row["run_id"] for row in reopened], [row["run_id"] for row in group["trials"]])
        detail = reopened[1]
        self.assertEqual(detail["notes"], "Manual assessment.")
        self.assertEqual(detail["index_config_id"], index)
        self.assertEqual(self.client.get(f"/experiments/{run_id}?kb_id=other").status_code, 404)
        self.assertEqual(self.client.get("/experiments").json()[0]["trial_count"], 3)
        rejected = self.client.post("/experiments/run", json={"query": QUERY, "trials": [
            {"run_mode": "retrieval_only", "index_config_id": index}, {"run_mode": "direct_llm"},
        ]}).json()["trials"]
        self.assertIn("unavailable", rejected[0]["error"])
        self.assertEqual(rejected[1]["answer"], "A direct answer.")

    def test_retrieval_measurements_and_scope_boundaries(self):
        version = self.upload()["version_id"]
        index = self.build(version)["index_config_id"]
        with patch("backend.experiments.retrieval.perf_counter", side_effect=[10, 10.125]):
            measured = self.search(index, top_k=100)
        top = measured["chunks"][0]
        self.assertEqual(measured["retrieval_latency_ms"], 125)
        self.assertEqual(measured["context_tokens"], len("[E1] " + top["content"]))
        self.assertEqual(measured["effective_parameters"]["top_k"], 30)
        inclusive = self.search(index, score_threshold=top["score"])
        self.assertEqual(inclusive["chunks"], measured["chunks"])
        with connect(self.app.state.database) as db:
            db.execute("INSERT INTO knowledge_bases(kb_id,name) VALUES ('foreign','Foreign')")
        for mode in ("semantic", "keyword", "hybrid"):
            response = self.client.post("/retrieval/test?kb_id=foreign", json={
                "index_config_id": index, "query": QUERY, "mode": mode,
            })
            self.assertEqual(response.status_code, 422)
        raw_collection = self.client.post("/retrieval/test", json={
            "index_config_id": index, "query": QUERY, "collection_name": "test_lab_exp_t256_o32",
        })
        self.assertEqual(raw_collection.status_code, 422)
        response = self.client.post("/agent/run", json=RUN_INPUT | {
            "forwardedProps": {"retrievalScope": {"indexConfigId": index}},
        })
        self.assertIn('"code":"invalid_run"', response.text)
        self.assertEqual(self.provider_calls, [])


class MigrationTests(unittest.TestCase):
    def test_prior_run_survives_upgrade(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(directory)
        path = root / "app.db"
        schema = Path("backend/storage/schema.sql").read_text()
        with sqlite3.connect(path) as db:
            db.executescript(schema)
        migrate_ingestion(path)
        with connect(path) as db:
            db.execute("INSERT INTO index_configs(index_config_id,kb_id,collection_name,chunk_size,chunk_overlap,"
                       "chunking_strategy,embedding_model,purpose,status) VALUES ('idx','default','test_old',"
                       "128,0,'sentence','fixture','experiment','ready')")
            db.execute("INSERT INTO experiment_runs(run_id,kb_id,query,index_config_id,mode,notes) "
                       "VALUES ('old','default','question','idx','fixed_rag','earlier note')")
        initialize(root)
        initialize(root)
        with connect(path) as db:
            self.assertEqual(db.execute("SELECT run_id,comparison_id,notes FROM experiment_runs").fetchone(),
                             ("old", "old", "earlier note"))
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

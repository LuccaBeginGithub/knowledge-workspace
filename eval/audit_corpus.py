"""Match the three fresh sources and their indexed versions across both isolated worktrees."""
import hashlib
import json
import sqlite3
from pathlib import Path

from qdrant_client import QdrantClient, models

from backend.config import load_settings


def main():
    checkout = Path(__file__).resolve().parents[1]
    roots = {"original": checkout.with_name(checkout.name + "-original"), "document": checkout}
    client = QdrantClient(url=load_settings(checkout).qdrant_url)
    expected_titles = ["matrice-5t", "matrice-5t/specs", "matrice-400/specs"]
    report = {}
    for arm, root in roots.items():
        data = root / "data-4d"
        with sqlite3.connect((data / "app.db").as_uri() + "?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            assert not list(db.execute("PRAGMA foreign_key_check"))
            tables = [r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")]
            if arm == "document":
                assert not any("product" in t for t in tables)
                assert not any("product" in col[1] for t in tables for col in db.execute(f'PRAGMA table_info("{t}")'))
            records = list(db.execute("SELECT d.name,d.active_version_id,v.*,iv.chunk_count,i.collection_name "
                "FROM documents d JOIN document_versions v USING(document_id) JOIN index_versions iv USING(version_id) "
                "JOIN index_configs i USING(index_config_id) WHERE iv.status='ready' ORDER BY d.rowid"))
            assert len(records) == 3
            if arm == "document":
                assert [r["name"] for r in records] == expected_titles
            report[arm] = []
            for r in records:
                original = (data / r["original_path"]).read_bytes()
                assert hashlib.sha256(original).hexdigest() == r["raw_hash"]
                markdown = (data / r["markdown_path"]).read_text().partition("\n---\n")[2]
                assert markdown.strip() and "#" in markdown and r["active_version_id"] == r["version_id"]
                filters = models.Filter(must=[models.FieldCondition(key="version_id",
                                              match=models.MatchValue(value=r["version_id"]))])
                assert client.count(r["collection_name"], count_filter=filters, exact=True).count == r["chunk_count"]
                products = []
                if arm == "original":
                    products = [dict(p) for p in db.execute("SELECT p.name,p.product_id FROM products p "
                             "JOIN document_products d USING(product_id) WHERE d.version_id=?", (r["version_id"],))]
                    assert len(products) == 1 and products[0]["name"] == r["source_url"].split("/")[4].replace("-", "_")
                report[arm].append({k:r[k] for k in ("name","title","source_url","version_id","document_id","raw_hash",
                                      "chunk_count","collection_name","markdown_path")} | {"products": products,
                                      "body_sha256": hashlib.sha256(markdown.encode()).hexdigest(), "body_chars":len(markdown)})
    assert {r["version_id"] for r in report["document"]}.isdisjoint(r["version_id"] for r in report["original"])
    for a,b in zip(*report.values(), strict=True):
        assert (a["source_url"], a["body_sha256"]) == (b["source_url"], b["body_sha256"])
    (checkout / "results/corpus-audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print("Verified 6 original hashes, source files, active versions and Qdrant memberships. Three matching Markdown bodies.")


if __name__ == "__main__":
    main()

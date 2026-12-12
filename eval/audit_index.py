"""Read-only comparison of the stored experiment vectors, source spans, and measured wire text."""
import json
import math
from collections import defaultdict
from pathlib import Path

from llama_index.core.schema import MetadataMode
from llama_index.core.vector_stores.utils import metadata_dict_to_node
from qdrant_client import QdrantClient

from backend.config import load_settings
from backend.storage.database import connect
from backend.storage.files import contained
from backend.ingestion.chunks import tokenizer
from backend.ingestion.image_text import canonical_passage
from backend.ingestion.indexes import DENSE, SPARSE, EMBEDDING_REVISION, embedding_model
from backend.retrieval.sparse import PHASE_ZERO_PREPROCESSING, sparse_encoder, sparse_text


def main():
    root = Path(__file__).resolve().parents[1]
    settings = load_settings(root)
    client = QdrantClient(url=settings.qdrant_url)
    name = "test_4d_document"
    nodes, cursor = [], None
    while True:
        points, cursor = client.scroll(name, offset=cursor, limit=128, with_payload=True)
        nodes.extend(metadata_dict_to_node(p.payload) for p in points)
        if cursor is None:
            break
    assert len(nodes) == client.count(name, exact=True).count
    options = settings.parameters["embedding"]
    encode = tokenizer(options["model"], EMBEDDING_REVISION)
    lengths = [len(encode(n.text)) for n in nodes]
    assert max(lengths) <= settings.parameters["chunking"]["chunk_size"]
    versions = defaultdict(list)
    for n in nodes:
        versions[n.metadata["version_id"]].append(n)
        assert n.text == n.get_content(metadata_mode=MetadataMode.EMBED)
    for group in versions.values():
        group.sort(key=lambda n: n.metadata["chunk_index"])
        ids = [None, *[n.id_ for n in group], None]
        for i, n in enumerate(group):
            assert (n.metadata["previous_node_id"], n.metadata["next_node_id"]) == (ids[i], ids[i+2])
    trial = json.loads((root / "results/document-centric.json").read_text())[0]
    cite = next(c for c in trial["citations"] if c["citation_id"] == "E1")
    point, = client.retrieve(name, [cite["node_id"]], with_payload=True, with_vectors=True)
    node = metadata_dict_to_node(point.payload)
    wire = next(r["content"] for r in trial["trace"]["tool_results"] if r["name"] == "search")
    assert wire.startswith("[E1] " + node.text + "\n\n[E2]")
    model = embedding_model(options["model"], EMBEDDING_REVISION, options["dimensions"], options["batch_size"])
    dense = model.get_text_embedding_batch([node.text])[0]
    error = max(abs(a-b) for a,b in zip(dense, point.vector[DENSE], strict=True))
    assert error < 1e-5
    sparse = sparse_encoder("Qdrant/bm25", PHASE_ZERO_PREPROCESSING)
    indices, values = sparse([node.get_content(metadata_mode=MetadataMode.EMBED)])
    actual = dict(zip(point.vector[SPARSE].indices, point.vector[SPARSE].values, strict=True))
    expected = dict(zip(indices[0], values[0], strict=True))
    assert expected.keys() == actual.keys() and all(math.isclose(v, actual[i], rel_tol=1e-5) for i,v in expected.items())
    with connect(root / "data-4d/app.db", read_only=True) as db:
        path, = db.execute("SELECT markdown_path FROM document_versions WHERE version_id=?", (cite["version_id"],)).fetchone()
    canonical = contained(root / "data-4d", path).read_text(encoding="utf-8")
    original = canonical_passage(canonical, node.metadata)
    report = {"points_checked": len(nodes), "max_chunk_tokens": max(lengths), "neighbor_chains": len(versions),
              "node": node.id_, "version": cite["version_id"], "stored_text": node.text,
              "dense_input": node.text, "sparse_callback_input": node.get_content(metadata_mode=MetadataMode.EMBED),
              "normalized_bm25_input": sparse_text(node.text), "sparse_weights_matched": len(actual),
              "dense_max_abs_difference": error, "original_body": original, "live_tool_label": "E1"}
    (root / "results/index-audit.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print({k: report[k] for k in ("points_checked", "max_chunk_tokens", "neighbor_chains", "dense_max_abs_difference")})


if __name__ == "__main__":
    main()

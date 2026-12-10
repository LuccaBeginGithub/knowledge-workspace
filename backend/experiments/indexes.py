import json
from collections import Counter

from backend.ingestion.chunks import table_header_warnings, tokenizer
from backend.ingestion.indexes import desired_index
from backend.ingestion.jobs import IngestionError
from backend.ingestion.pipeline import version_row


def lab_recipe(settings, requested):
    config = desired_index(settings, {"chunk_size": requested.chunk_size, "chunk_overlap": requested.chunk_overlap,
                                      "strategy": requested.strategy})
    for key in ("embedding_model", "sparse_model"):
        selected = getattr(requested, key)
        if selected is not None and selected != config[key]:
            raise IngestionError("Choose a configured embedding and sparse model.")
    return config


def selected_versions(connection, kb_id, versions):
    rows = [version_row(connection, version) for version in sorted(set(versions))]
    if any(row is None or row["kb_id"] != kb_id or row["status"] not in ("ready", "archived") for row in rows):
        raise IngestionError("One or more document versions are unavailable.")
    return rows


def public_index(row):
    summary = dict(row)
    summary["document_version_ids"] = json.loads(summary["document_version_ids"])
    if summary["deleted_at"] is not None:
        summary["status"] = "deleted"
    return summary


def preview(pipeline, kb_id, rows, recipe):
    encode = tokenizer(recipe["embedding_model"], recipe["embedding_revision"])
    chunks, warnings = [], []
    for row in rows:
        canonical, nodes, _ = pipeline.chunk_version(row, recipe | {"index_config_id": f"preview-{kb_id}"})
        chunks.extend(
            {"node_id": node.id_, "content": node.text, "token_count": len(encode(node.text)), **node.metadata}
            for node in nodes
        )
        warnings.extend({"version_id": row["version_id"], **warning} for warning in table_header_warnings(canonical, nodes))
    distribution = Counter(chunk["token_count"] for chunk in chunks)
    return {
        "chunk_count": len(chunks), "chunks": chunks, "table_warnings": warnings,
        "token_distribution": [{"tokens": size, "count": count} for size, count in sorted(distribution.items())],
    }

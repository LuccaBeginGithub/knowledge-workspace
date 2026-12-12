import json
from uuid import UUID

from llama_index.core.vector_stores.utils import metadata_dict_to_node
from qdrant_client import models

from backend.ingestion.indexes import DENSE, SPARSE, embedding_model
from backend.retrieval.scope import RetrievalError
from backend.retrieval.sparse import sparse_encoder


def scope_filter(scope, rows, extra=()):
    return models.Filter(must=[
        models.FieldCondition(key="kb_id", match=models.MatchValue(value=scope.kb_id)),
        models.FieldCondition(key="index_config_id", match=models.MatchValue(value=scope.index["index_config_id"])),
        models.FieldCondition(key="version_id", match=models.MatchAny(any=[row["version_id"] for row in rows])),
        *extra,
    ])


def result(point, scope, eligible):
    node = metadata_dict_to_node(point.payload)
    meta = node.metadata
    version = eligible.get(meta.get("version_id"))
    if (version is None or meta.get("document_id") != version["document_id"]
            or meta.get("kb_id") != scope.kb_id or meta.get("index_config_id") != scope.index["index_config_id"]):
        raise RetrievalError("The index returned a point outside this run's scope.")
    return {key: meta.get(key) for key in ("document_id", "version_id", "heading_path", "start_offset", "end_offset",
                                           "page_start", "page_end")} | {
        **({"source_spans": meta["source_spans"]} if "source_spans" in meta else {}),
        **({"raw_body": meta["raw_body"]} if meta.get("start_offset") is None and "raw_body" in meta else {}),
        "node_id": node.id_, "content": node.text, "score": getattr(point, "score", None),
    }


def search(indexes, scope, settings, query, mode, top_k, document_ids=None, version_ids=None, *,
           score_threshold=None):
    if not query.strip():
        raise RetrievalError("Search needs a nonempty query.")
    rows = scope.select(document_ids=document_ids, version_ids=version_ids)
    if not rows or scope.index is None:
        return []
    options = settings.parameters["retrieval"]
    limit = min(top_k, options["max_top_k"])
    index = scope.index
    filters = scope_filter(scope, rows)
    branches = []
    if mode != "keyword":
        params = settings.parameters["embedding"]
        model = embedding_model(index["embedding_model"], index["embedding_revision"],
                                params["dimensions"], params["batch_size"])
        branches.append((DENSE, model.get_query_embedding(query), options["dense_candidate_k"]))
    if mode != "semantic":
        encode = sparse_encoder(index["sparse_model"], json.loads(index["sparse_preprocessing"]))
        indices, values = encode([query])
        if indices[0]:
            vector = models.SparseVector(indices=indices[0], values=values[0])
            branches.append((SPARSE, vector, options["sparse_candidate_k"]))
    if not branches:
        return []
    if mode == "hybrid" and len(branches) == 2:
        query_options = {
            "prefetch": [models.Prefetch(query=vector, using=field, filter=filters, limit=max(limit, k))
                         for field, vector, k in branches],
            "query": models.FusionQuery(fusion=models.Fusion.RRF),
        }
    else:
        query_options = {"using": branches[0][0], "query": branches[0][1]}
    response = indexes.client.query_points(index["collection_name"], query_filter=filters, limit=limit,
                                            with_payload=True, **query_options)
    eligible = {row["version_id"]: row for row in rows}
    return [result(point, scope, eligible) for point in response.points
            if score_threshold is None or point.score >= score_threshold]


def expand(indexes, scope, node_id, direction, num_nodes, cap):
    try:
        node_id = str(UUID(node_id))
    except ValueError:
        raise RetrievalError("Invalid node ID.") from None
    if not scope.versions or scope.index is None:
        raise RetrievalError("Node is unavailable in this run.")
    collection = scope.index["collection_name"]
    client = indexes.client
    origin_filter = scope_filter(scope, scope.versions.values(), [models.HasIdCondition(has_id=[node_id])])
    points, _ = client.scroll(collection, scroll_filter=origin_filter, limit=1, with_payload=True)
    if not points:
        raise RetrievalError("Node is unavailable in this run.")
    origin = points[0]
    visible = result(origin, scope, scope.versions)
    version = scope.versions[visible["version_id"]]
    ordinal = origin.payload["chunk_index"]
    slots = cap - 1
    before = min(num_nodes, slots if direction == "previous" else slots // 2) if direction != "next" else 0
    after = min(num_nodes, slots - before) if direction != "previous" else 0
    filters = scope_filter(scope, [version], [
        models.FieldCondition(key="document_id", match=models.MatchValue(value=version["document_id"])),
        models.FieldCondition(key="chunk_index", range=models.Range(gte=ordinal - before, lte=ordinal + after)),
    ])
    neighbors, _ = client.scroll(collection, scroll_filter=filters, limit=cap, with_payload=True)
    unique = {str(point.id): point for point in [*neighbors, origin]}
    return [result(point, scope, {version["version_id"]: version})
            for point in sorted(unique.values(), key=lambda point: point.payload["chunk_index"])][:cap]

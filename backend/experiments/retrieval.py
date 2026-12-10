from time import perf_counter

from backend.ingestion.chunks import tokenizer
from backend.retrieval.search import search
from backend.retrieval.scope import lab_snapshot


def resolve_scope(database, kb_id, settings):
    return lab_snapshot(database, kb_id, settings.index_config_id, document_ids=settings.document_ids,
                        product_ids=settings.product_ids, version_ids=settings.version_ids)


def evidence_context(passages):
    return "\n\n".join(
        f"[E{number}] {passage['content']}" for number, passage in enumerate(passages, 1)
    )


def search_test(indexes, scope, settings, query, request):
    defaults = settings.parameters["retrieval"]
    mode = request.mode or defaults["default_mode"]
    top_k = min(request.top_k or defaults["default_top_k"], defaults["max_top_k"])
    started = perf_counter()
    matches = search(indexes, scope, settings, query, mode, top_k, None, None, None,
                     score_threshold=request.score_threshold)
    latency = round((perf_counter() - started) * 1000, 3)
    matches = [dict(chunk, rank=rank) for rank, chunk in enumerate(matches, 1)]
    encode = tokenizer(scope.index["embedding_model"], scope.index["embedding_revision"])
    return {"chunks": matches, "retrieval_latency_ms": latency,
            "context_tokens": len(encode(evidence_context(matches))) if matches else 0,
            "effective_parameters": {"mode": mode, "top_k": top_k, "score_threshold": request.score_threshold,
                                     "version_ids": list(scope.versions), "product_ids": request.product_ids,
                                     "document_ids": request.document_ids}}

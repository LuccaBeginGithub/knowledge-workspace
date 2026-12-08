import argparse
import json
import math
import re
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

from huggingface_hub import hf_hub_download
from llama_index.core.schema import TextNode
from llama_index.core.vector_stores.types import VectorStoreQuery, VectorStoreQueryMode
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from llama_index.vector_stores.qdrant import QdrantVectorStore
from llama_index.vector_stores.qdrant.utils import fastembed_sparse_encoder
from qdrant_client import QdrantClient

from spikes.model_settings import MODEL, QUERY_PROMPT, REVISION


SAMPLES = {
    "charge_zh": "充电底座可在飞行器停靠后自动为电池充电。",
    "storage_zh": "存储卡用于保存拍摄的照片和视频。",
    "battery_en": "A spare battery should be stored in a cool and dry place.",
    "model_zh": "M4T 是此示例中的机型标识。",
    "firmware_zh": "此记录对应固件 V13.01.00.10。",
    "firmware_other": "Previous release V13.01.00.11 was used in the test.",
}
QUESTION = "What charges the aircraft after it lands at the station?"
FIRMWARE = re.compile(r"\bV\d+(?:\.\d+){3}\b", re.IGNORECASE)
HAN_RUN = re.compile(r"[\u3400-\u9fff]+")
KEYWORDS = {"充电": "charge_zh", "M4T": "model_zh", "V13.01.00.10": "firmware_zh"}


def sparse_text(text):
    def han_bigrams(match):
        word = match[0]
        return " " + (" ".join(word[i:i + 2] for i in range(len(word) - 1)) or word) + " "

    text = FIRMWARE.sub(lambda match: match[0].replace(".", "_"), text)
    return HAN_RUN.sub(han_bigrams, text)


def check_embedding(embedding):
    norm = math.sqrt(sum(value * value for value in embedding))
    assert len(embedding) == 1024 and math.isclose(norm, 1, abs_tol=1e-5), (len(embedding), norm)
    return round(norm, 9)


def load_embeddings(device):
    weights = Path(hf_hub_download(MODEL, "model.safetensors", revision=REVISION, local_files_only=True))
    snapshot = weights.parent
    assert snapshot.name == REVISION
    model = HuggingFaceEmbedding(
        model_name=MODEL, revision=REVISION, local_files_only=True, truncate_dim=1024,
        normalize=True, query_instruction=QUERY_PROMPT, cache_folder=str(snapshot.parents[2]),
        device=device, model_kwargs={"dtype": "float32"},
    )
    passages = model.get_text_embedding_batch(list(SAMPLES.values()))
    query = model.get_query_embedding(QUESTION)
    print(json.dumps({
        "revision": snapshot.name, "weights_bytes": (snapshot / "model.safetensors").stat().st_size,
        "device": str(model._model.device), "dimensions": len(query),
        "query_norm": check_embedding(query), "passage_norms": [check_embedding(p) for p in passages],
        "query_prompt": model._model.prompts["query"], "text_prompt": model._model.prompts["text"],
    }))
    nodes = [
        TextNode(id_=str(uuid5(NAMESPACE_URL, name)), text=body, metadata={"sample": name}, embedding=vector)
        for (name, body), vector in zip(SAMPLES.items(), passages)
    ]
    return model, nodes, query


def collection_schema(client, store, nodes):
    ids = store.add(nodes)
    config = client.get_collection(store.collection_name).config.params
    dense = config.vectors[store.dense_vector_name]
    sparse = config.sparse_vectors[store.sparse_vector_name]
    points = client.retrieve(store.collection_name, ids=ids, with_vectors=True)
    assert len(points) == len(nodes)
    assert all(set(point.vector) == {store.dense_vector_name, store.sparse_vector_name} for point in points)
    assert dense.size == 1024 and sparse.modifier.value == "idf"
    schema = {"dense": dense.model_dump(mode="json"), "sparse": sparse.model_dump(mode="json")}
    print(store.collection_name, len(points), store.dense_vector_name, store.sparse_vector_name, schema)
    return schema


def search(store, mode, *, text=None, vector=None):
    count = len(SAMPLES)
    result = store.query(VectorStoreQuery(
        mode=mode, query_str=text, query_embedding=vector, similarity_top_k=count,
        sparse_top_k=count, hybrid_top_k=count, alpha=0.5,
    ))
    ranked = [(node.metadata["sample"], round(score, 6))
              for node, score in zip(result.nodes or [], result.similarities or [])]
    print(mode.value, text or QUESTION, ranked)
    return [name for name, _ in ranked]


def verify(url, device):
    model, nodes, dense_query = load_embeddings(device)
    client = QdrantClient(url=url)
    names = [f"test_phase0_{uuid4().hex[:12]}" for _ in range(3)]
    try:
        stores = [QdrantVectorStore(
            collection_name=name, client=client, enable_hybrid=True, fastembed_sparse_model="Qdrant/bm25",
        ) for name in names[:2]]
        first, second = [collection_schema(client, store, nodes) for store in stores]
        assert first == second
        store = stores[0]
        print("fusion:", store._hybrid_fusion_fn.__module__, store._hybrid_fusion_fn.__name__)
        dense = search(store, VectorStoreQueryMode.DEFAULT, vector=dense_query)
        assert len(dense) == len(SAMPLES)
        print("expected charge_zh rank:", dense.index("charge_zh") + 1)
        print("keyword expected hits:", {
            term: expected in search(store, VectorStoreQueryMode.SPARSE, text=term)
            for term, expected in KEYWORDS.items()
        })
        version = "V13.01.00.10"
        assert search(store, VectorStoreQueryMode.HYBRID, text=version, vector=model.get_query_embedding(version))

        encoder = fastembed_sparse_encoder(model_name="Qdrant/bm25")

        def encode(texts):
            return encoder([sparse_text(text) for text in texts])

        tuned = QdrantVectorStore(
            collection_name=names[2], client=client, enable_hybrid=True, fastembed_sparse_model="Qdrant/bm25",
            sparse_doc_fn=encode, sparse_query_fn=encode,
        )
        assert collection_schema(client, tuned, nodes) == first
        print("same BM25 with Chinese bigrams and intact firmware tokens:")
        for term, expected in KEYWORDS.items():
            assert search(tuned, VectorStoreQueryMode.SPARSE, text=term) == [expected]
        assert search(tuned, VectorStoreQueryMode.HYBRID, text=version,
                      vector=model.get_query_embedding(version))[0] == KEYWORDS[version]
    finally:
        for name in names:
            if client.collection_exists(name):
                client.delete_collection(name)
        assert not any(client.collection_exists(name) for name in names)
        print("test collections removed:", names)
        client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--device")
    args = parser.parse_args()
    verify(args.url, args.device)

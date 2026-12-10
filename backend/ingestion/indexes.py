import json
import math
import re
from contextlib import nullcontext
from dataclasses import dataclass
from functools import cached_property, lru_cache
from uuid import NAMESPACE_URL, uuid5

from llama_index.core.vector_stores.utils import metadata_dict_to_node
from llama_index.vector_stores.qdrant import QdrantVectorStore
from qdrant_client import QdrantClient, models

from backend.ingestion.jobs import IngestionError
from backend.retrieval.sparse import sparse_encoder
from backend.storage.database import connect

EMBEDDING_REVISION = "f57bff507cba2367b3afbfbc9847736d3f2479cb"
QUERY_INSTRUCTION = "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery: "
TECHNICAL_VERSION = re.compile(r"(?<![A-Za-z0-9])V?\d+(?:\.\d+){2,}(?![A-Za-z0-9])", re.I)
DENSE = "text-dense"
SPARSE = "text-sparse-new"
CONFIG_KEYS = ("chunk_size", "chunk_overlap", "chunking_strategy", "embedding_model", "embedding_revision",
               "sparse_model", "sparse_preprocessing")
CHUNK_SIZES = (128, 256, 512, 1024)
CHUNK_OVERLAPS = (0, 32, 64)
CHUNK_STRATEGIES = ("sentence", "markdown_then_sentence")


def desired_index(settings, overrides=None):
    parameters = settings.parameters
    chunking = parameters["chunking"] | (overrides or {})
    if chunking["chunk_size"] not in CHUNK_SIZES or chunking["chunk_overlap"] not in CHUNK_OVERLAPS:
        raise IngestionError("Unsupported chunk size or overlap.")
    if chunking["strategy"] not in CHUNK_STRATEGIES:
        raise IngestionError("Unsupported chunking strategy.")
    qdrant = parameters["qdrant"]
    return {
        "chunk_size": chunking["chunk_size"], "chunk_overlap": chunking["chunk_overlap"],
        "chunking_strategy": chunking["strategy"], "embedding_model": parameters["embedding"]["model"],
        "embedding_revision": EMBEDDING_REVISION, "sparse_model": qdrant["sparse_model"],
        "sparse_preprocessing": json.dumps(qdrant["sparse_preprocessing"], sort_keys=True),
    }


def dense_input(node, product_names):
    metadata = node.metadata
    context = [metadata["title"], " / ".join(metadata["heading_path"]), ", ".join(product_names)]
    versions = list(dict.fromkeys(TECHNICAL_VERSION.findall(node.text)))
    if versions:
        context.append(", ".join(versions))
    return "\n".join([*(part for part in context if part), node.text])


@lru_cache(maxsize=2)
def embedding_model(name, revision, dimensions, batch_size):
    from huggingface_hub.constants import HF_HUB_CACHE
    from llama_index.embeddings.huggingface import HuggingFaceEmbedding
    return HuggingFaceEmbedding(
        model_name=name, revision=revision, embed_batch_size=batch_size, truncate_dim=dimensions,
        normalize=True, query_instruction=QUERY_INSTRUCTION, device="cpu", cache_folder=HF_HUB_CACHE,
        model_kwargs={"dtype": "float32"},
    )


def point_filter(kb_id, document_id=None, version_id=None):
    fields = {"kb_id": kb_id, "document_id": document_id, "version_id": version_id}
    return models.Filter(must=[
        models.FieldCondition(key=key, match=models.MatchValue(value=value))
        for key, value in fields.items() if value is not None
    ])


def active_index(connection, kb_id):
    return connection.execute(
        "SELECT i.* FROM index_configs i JOIN knowledge_bases k ON k.active_index_config_id=i.index_config_id "
        "WHERE k.kb_id=?", (kb_id,),
    ).fetchone()


def experiment_dependencies(connection, kb_id, document_id):
    return [row[0] for row in connection.execute(
        "SELECT DISTINCT i.index_config_id FROM index_configs i, json_each(i.document_version_ids) version "
        "JOIN document_versions v ON v.version_id=version.value "
        "WHERE i.kb_id=? AND i.purpose='experiment' AND i.deleted_at IS NULL AND v.document_id=?",
        (kb_id, document_id),
    )]


def experiment_config(connection, kb_id, index_id):
    return connection.execute(
        "SELECT * FROM index_configs WHERE kb_id=? AND index_config_id=? AND purpose='experiment'",
        (kb_id, index_id),
    ).fetchone()


@dataclass
class Indexes:
    settings: object
    database: object
    namespace: str = "dji_production"

    @cached_property
    def client(self):
        return QdrantClient(url=self.settings.qdrant_url)

    def alias(self, kb_id):
        return self.namespace if kb_id == "default" else f"{self.namespace}_{kb_id}"

    def candidate(self, kb_id, key, target=None, *, manifest=None, connection=None):
        index_id = uuid5(NAMESPACE_URL, f"knowledge-workspace/{self.alias(kb_id)}/{key}").hex
        values = target or desired_index(self.settings)
        experiment = manifest is not None
        context = nullcontext(connection) if connection is not None else connect(self.database, rows=True)
        with context as db:
            name = f"{self.alias(kb_id)}_{index_id}"
            if experiment:
                prefix = f"{self.namespace}_exp" if self.namespace != "dji_production" else "dji_exp"
                kb_suffix = "" if kb_id == "default" else f"_{kb_id}"
                name = f"{prefix}{kb_suffix}_t{values['chunk_size']}_o{values['chunk_overlap']}"
                if db.execute("SELECT 1 FROM index_configs WHERE collection_name=?", (name,)).fetchone():
                    name += f"_{index_id[:12]}"
            db.execute(
                "INSERT INTO index_configs(index_config_id,kb_id,collection_name,chunk_size,chunk_overlap,"
                "chunking_strategy,embedding_model,embedding_revision,sparse_model,sparse_preprocessing,purpose,status,"
                "document_version_ids) VALUES (?,?,?,?,?,?,?,?,?,?,?,'building',?) "
                "ON CONFLICT(index_config_id) DO NOTHING",
                (index_id, kb_id, name, *(values[key] for key in CONFIG_KEYS),
                 "experiment" if experiment else "production", json.dumps(manifest or [])),
            )
            return dict(db.execute("SELECT * FROM index_configs WHERE index_config_id=?", (index_id,)).fetchone())

    def for_ingestion(self, kb_id):
        with connect(self.database, rows=True) as connection:
            current = active_index(connection, kb_id)
        if current is None:
            return self.candidate(kb_id, "initial")
        desired = desired_index(self.settings)
        if any(current[key] != desired[key] for key in ("sparse_model", "sparse_preprocessing")):
            raise IngestionError("Rebuild the production index for the configured sparse preprocessing before importing.")
        return dict(current)

    def embed(self, config, nodes, product_names):
        options = self.settings.parameters["embedding"]
        model = embedding_model(config["embedding_model"], config["embedding_revision"],
                                options["dimensions"], options["batch_size"])
        texts = [dense_input(node, product_names) for node in nodes]
        vectors = model.get_text_embedding_batch(texts)
        for node, vector in zip(nodes, vectors, strict=True):
            if len(vector) != options["dimensions"] or not math.isclose(math.hypot(*vector), 1, abs_tol=1e-5):
                raise IngestionError("The embedding did not meet the configured size and normalization.")
            node.embedding = vector

    def ensure_collection(self, config):
        name = config["collection_name"]
        if not self.client.collection_exists(name):
            self.client.create_collection(
                name, vectors_config={DENSE: models.VectorParams(
                    size=self.settings.parameters["embedding"]["dimensions"], distance=models.Distance.COSINE,
                )},
                sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)},
            )
        for field in ("document_id", "version_id", "product_ids", "chunk_index"):
            schema = models.PayloadSchemaType.INTEGER if field == "chunk_index" else models.PayloadSchemaType.KEYWORD
            self.client.create_payload_index(name, field, schema, wait=True)

    def add(self, config, nodes):
        self.ensure_collection(config)
        preprocess = json.loads(config["sparse_preprocessing"])
        encode = sparse_encoder(config["sparse_model"], preprocess)
        store = QdrantVectorStore(
            collection_name=config["collection_name"], client=self.client, enable_hybrid=True,
            sparse_doc_fn=encode, sparse_query_fn=encode,
        )
        metadata = nodes[0].metadata
        self.client.delete(
            config["collection_name"],
            models.FilterSelector(filter=point_filter(metadata["kb_id"], metadata["document_id"],
                                                      metadata["version_id"])),
            wait=True,
        )
        store.add(nodes)

    def validate(self, config, nodes):
        name = config["collection_name"]
        chunk = nodes[0].metadata
        scope = point_filter(chunk["kb_id"], chunk["document_id"], chunk["version_id"])
        if self.client.count(name, count_filter=scope, exact=True).count != len(nodes):
            raise IngestionError("The indexed version has an unexpected point count.")
        for start in range(0, len(nodes), 128):
            group = nodes[start:start + 128]
            stored = self.client.retrieve(name, [node.id_ for node in group], with_payload=True, with_vectors=True)
            by_id = {str(point.id): point for point in stored}
            for node in group:
                point = by_id.get(node.id_)
                if (point is None or not {DENSE, SPARSE} <= point.vector.keys()
                        or any(point.payload.get(key) != value for key, value in node.metadata.items())
                        or metadata_dict_to_node(point.payload).text != node.text):
                    raise IngestionError("The indexed chunk or its relationships do not match the candidate.")

    def publish_alias(self, kb_id, collection):
        alias = self.alias(kb_id)
        current = next((entry.collection_name for entry in self.client.get_aliases().aliases
                        if entry.alias_name == alias), None)
        if current == collection:
            return
        actions = [models.DeleteAliasOperation(delete_alias=models.DeleteAlias(alias_name=alias))] if current else []
        actions.append(models.CreateAliasOperation(create_alias=models.CreateAlias(
            alias_name=alias, collection_name=collection,
        )))
        self.client.update_collection_aliases(actions)

    def remove_alias(self, kb_id, collection):
        alias = self.alias(kb_id)
        if any(entry.alias_name == alias and entry.collection_name == collection
               for entry in self.client.get_aliases().aliases):
            self.client.update_collection_aliases([
                models.DeleteAliasOperation(delete_alias=models.DeleteAlias(alias_name=alias)),
            ])

    def chunks(self, config, kb_id, document_id, version_id):
        points = []
        cursor = None
        while True:
            group, cursor = self.client.scroll(
                config["collection_name"], scroll_filter=point_filter(kb_id, document_id, version_id),
                offset=cursor, limit=128, with_payload=True,
            )
            points.extend(group)
            if cursor is None:
                break
        nodes = [metadata_dict_to_node(point.payload) for point in points]
        return [{"id": node.id_, "text": node.text, **node.metadata}
                for node in sorted(nodes, key=lambda node: node.metadata["chunk_index"])]

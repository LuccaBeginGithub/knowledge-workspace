import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit
from uuid import NAMESPACE_URL, uuid5

from backend.ingestion import jobs
from backend.ingestion.chunks import build_chunks, tokenizer
from backend.ingestion.fetch import fetch_url
from backend.ingestion.identity import duplicate, normalize_url
from backend.ingestion.indexes import (
    CONFIG_KEYS, Indexes, active_index, desired_index, experiment_config, experiment_dependencies, point_filter,
)
from backend.ingestion.jobs import IngestionError
from backend.ingestion.products import extract_product_metadata
from backend.ingestion.readers import canonical_markdown, parse
from backend.storage.database import connect
from backend.storage.files import BLOCK_SIZE, atomic_write, contained, original_path, parsed_path, stage_path


def version_row(connection, version_id):
    return connection.execute(
        "SELECT v.*, d.kb_id, d.canonical_url FROM document_versions v "
        "JOIN documents d ON d.document_id=v.document_id WHERE v.version_id=?", (version_id,),
    ).fetchone()


def version_products(connection, version_id):
    rows = connection.execute(
        "SELECT p.product_id,p.name FROM products p JOIN document_products dp ON dp.product_id=p.product_id "
        "WHERE dp.version_id=? ORDER BY p.product_id", (version_id,),
    ).fetchall()
    return [row[0] for row in rows], [row[1] for row in rows]


def indexed_version(connection, config, version_id, count):
    index_id = config["index_config_id"]
    connection.execute(
        "INSERT INTO index_versions(index_config_id,version_id,status,chunk_count) VALUES (?,?,'ready',?) "
        "ON CONFLICT(index_config_id,version_id) DO UPDATE SET status='ready',chunk_count=excluded.chunk_count",
        (index_id, version_id, count),
    )
    if config["purpose"] == "experiment":
        return
    versions = connection.execute(
        "SELECT version_id FROM index_versions WHERE index_config_id=? ORDER BY version_id", (index_id,),
    ).fetchall()
    connection.execute("UPDATE index_configs SET document_version_ids=? WHERE index_config_id=?",
                       (json.dumps([row[0] for row in versions]), index_id))


@dataclass
class Pipeline:
    settings: object
    database: Path
    indexes: Indexes

    @property
    def root(self):
        return self.settings.data_dir

    @property
    def parsing(self):
        return self.settings.parameters["parsing"]

    def update(self, job, state, **kwargs):
        jobs.update(self.database, job["job_id"], state, **kwargs)

    def run(self, job):
        request = json.loads(job["request_json"])
        if job["operation"] == "reindex":
            self.reindex(job, request)
        elif job["operation"] == "experiment_build":
            self.build_experiment(job, request["index_config_id"])
        elif job["operation"] == "experiment_activate":
            self.activate_experiment(job, request["index_config_id"])
        elif job["operation"] == "experiment_delete":
            self.delete_experiment(job, request["index_config_id"])
        elif job["operation"] == "delete":
            self.delete(job, request)
        else:
            self.ingest(job, request)

    def ingest(self, job, request):
        version_id = job["job_id"]
        kb_id = job["kb_id"]
        document_id = request.get("document_id") or version_id
        version = request["version"]
        stage = stage_path(self.root, version_id)
        with connect(self.database, rows=True) as connection:
            existing = version_row(connection, version_id)

        if existing is None or not existing["original_path"]:
            self.prepare_source(job, request, document_id, version_id, version, stage, existing)
        with connect(self.database, rows=True) as connection:
            row = version_row(connection, version_id)
        if row is None:
            stage.unlink(missing_ok=True)
            return
        row = dict(row)
        stage.unlink(missing_ok=True)
        with connect(self.database) as connection:
            connection.execute("UPDATE document_versions SET status='processing' WHERE version_id=?",
                               (version_id,))

        self.update(job, "Parsing")
        markdown, title, lang = parse(
            contained(self.root, row["original_path"]), self.parsing, source_url=row["source_url"],
            raw_hash=row["raw_hash"], fallback_title=Path(row["filename"]).stem,
        )
        canonical = canonical_markdown(markdown, document_id=document_id, version_id=version_id,
                                       version=version, title=title)
        relative = parsed_path(document_id, version)
        encoded = canonical.encode()
        atomic_write(contained(self.root, relative), (encoded,), len(encoded))
        self.update(job, "Extracting Metadata")
        with connect(self.database, rows=True) as connection:
            metadata = extract_product_metadata(kb_id, row["filename"], row["source_url"], markdown,
                                                request.get("product_ids"), connection=connection)
            connection.execute(
                "UPDATE document_versions SET markdown_path=?,title=?,product_metadata_source=?,lang=? WHERE version_id=?",
                (relative, title, metadata["source"], lang, version_id),
            )
            if metadata["requires_confirmation"]:
                connection.execute("UPDATE document_versions SET status='failed' WHERE version_id=?", (version_id,))
                self.update(job, "Failed", error="Confirm the product selection and retry this job.",
                            result=metadata, connection=connection)
                return
            connection.execute("DELETE FROM document_products WHERE version_id=?", (version_id,))
            connection.executemany("INSERT INTO document_products(version_id,product_id) VALUES (?,?)",
                                   [(version_id, product_id) for product_id in metadata["product_ids"]])
            row = dict(version_row(connection, version_id))

        config = self.indexes.for_ingestion(kb_id)
        count = self.index_version(job, row, config)
        self.indexes.publish_alias(kb_id, config["collection_name"])
        with connect(self.database) as connection:
            connection.execute("BEGIN IMMEDIATE")
            indexed_version(connection, config, version_id, count)
            connection.execute("UPDATE index_configs SET status='ready' WHERE index_config_id=?",
                               (config["index_config_id"],))
            connection.execute("UPDATE knowledge_bases SET active_index_config_id=? WHERE kb_id=?",
                               (config["index_config_id"], kb_id))
            connection.execute(
                "UPDATE document_versions SET status='archived' WHERE document_id=? AND version_id="
                "(SELECT active_version_id FROM documents WHERE document_id=?) AND version_id!=?",
                (document_id, document_id, version_id),
            )
            connection.execute("UPDATE document_versions SET status='ready' WHERE version_id=?", (version_id,))
            connection.execute("UPDATE documents SET active_version_id=? WHERE document_id=?",
                               (version_id, document_id))
            self.update(job, "Ready", result={"index_config_id": config["index_config_id"], "chunk_count": count},
                        connection=connection)

    def prepare_source(self, job, request, doc_id, version_id, version, stage, existing):
        url = request.get("url")
        if url:
            try:
                url = normalize_url(url)
            except ValueError:
                raise IngestionError("The URL is invalid or uses an unsupported scheme.") from None
        name = request.get("filename")
        raw_hash = request.get("raw_hash")
        final = None
        if url:
            with connect(self.database) as connection:
                match = duplicate(connection, job["kb_id"], url=url) if existing is None else None
            if match:
                self.update(job, "Deduplicating")
                self.update(job, "Skipped", result=match)
                return
            content, final, mime = fetch_url(url, self.parsing)
            if content.startswith(b"%PDF-"):
                extension = "pdf"
            elif mime and not any(value in mime.lower() for value in ("text/html", "application/xhtml+xml")):
                raise IngestionError("The URL did not return an HTML page or a PDF.")
            else:
                extension = "html"
            stem = Path(unquote(urlsplit(final).path)).stem or urlsplit(final).hostname
            name = f"{stem}.{extension}"
        if existing is None:
            self.update(job, "Deduplicating")
            with connect(self.database, rows=True) as connection:
                match = duplicate(connection, job["kb_id"], name=name, raw_hash=raw_hash, url=url,
                                  document_id=request.get("document_id"))
                if match:
                    self.update(job, "Skipped", result=match, connection=connection)
                    return
                if request.get("document_id"):
                    doc = connection.execute("SELECT * FROM documents WHERE document_id=? AND kb_id=?",
                                             (doc_id, job["kb_id"])).fetchone()
                    if doc is None:
                        raise IngestionError("The target document does not exist in this knowledge base.")
                    occupied = connection.execute(
                        "SELECT 1 FROM document_versions WHERE document_id=? AND version=?", (doc_id, version),
                    ).fetchone()
                    if occupied:
                        raise IngestionError("This file version already exists.")
                else:
                    connection.execute(
                        "INSERT INTO documents(document_id,kb_id,name,source_type,canonical_url) VALUES (?,?,?,?,?)",
                        (doc_id, job["kb_id"], name or url, "url" if url else request["extension"], url),
                    )
                connection.execute(
                    "INSERT INTO document_versions(version_id,document_id,version,filename,raw_hash,status) "
                    "VALUES (?,?,?,?,?,'processing')", (version_id, doc_id, version, name, raw_hash),
                )
                connection.execute("UPDATE ingestion_jobs SET document_id=?,version_id=? WHERE job_id=?",
                                   (doc_id, version_id, job["job_id"]))

        limit = self.parsing["max_file_size_mb"] * 1024 * 1024
        if url:
            relative = original_path(doc_id, version, extension)
            destination = contained(self.root, relative)
            raw_hash = atomic_write(destination, (content,), limit, hash_bytes=True)
        else:
            relative = original_path(doc_id, version, request["extension"])
            destination = contained(self.root, relative)
            with stage.open("rb") as file:
                atomic_write(destination, iter(lambda: file.read(BLOCK_SIZE), b""), limit)

        with connect(self.database) as connection:
            connection.execute(
                "UPDATE document_versions SET original_path=?,filename=?,raw_hash=?,source_url=? WHERE version_id=?",
                (relative, name, raw_hash, final, version_id),
            )

    def chunk_version(self, row, config):
        version_id = row["version_id"]
        with connect(self.database) as connection:
            product_ids, names = version_products(connection, version_id)
        canonical = contained(self.root, row["markdown_path"]).read_text(encoding="utf-8")
        metadata = {key: row[key] for key in ("kb_id", "document_id", "version_id", "version",
                                              "filename", "source_url", "title", "lang")}
        nodes = build_chunks(canonical, metadata | {"product_ids": product_ids}, config,
                             tokenizer(config["embedding_model"], config["embedding_revision"]))
        return canonical, nodes, names

    def index_version(self, job, row, config):
        self.update(job, "Chunking")
        _, nodes, names = self.chunk_version(row, config)
        self.update(job, "Embedding")
        self.indexes.embed(config, nodes, names)
        self.update(job, "Indexing")
        self.indexes.add(config, nodes)
        self.update(job, "Validating")
        self.indexes.validate(config, nodes)
        return len(nodes)

    def build_experiment(self, job, index_id):
        kb_id = job["kb_id"]
        with connect(self.database, rows=True) as connection:
            config = experiment_config(connection, kb_id, index_id)
            if config is None or config["deleted_at"] is not None:
                raise IngestionError("The experiment index is unavailable.")
            config = dict(config)
            versions = json.loads(config["document_version_ids"])
            rows = [version_row(connection, version) for version in versions]
        try:
            if not rows or any(row is None or row["kb_id"] != kb_id or row["status"] not in ("ready", "archived")
                               for row in rows):
                raise IngestionError("A frozen experiment version is unavailable.")
            with connect(self.database) as connection:
                connection.execute("UPDATE index_configs SET status='building',status_reason=NULL WHERE index_config_id=?",
                                   (index_id,))
            counts = [(row["version_id"], self.index_version(job, row, config)) for row in rows]
            count = sum(num for _, num in counts)
            if self.indexes.client.count(config["collection_name"], exact=True).count != count:
                raise IngestionError("The experiment index has an unexpected point count.")
            with connect(self.database) as connection:
                for version, num in counts:
                    indexed_version(connection, config, version, num)
                connection.execute("UPDATE index_configs SET status='ready' WHERE index_config_id=?", (index_id,))
                self.update(job, "Ready", result={"index_config_id": index_id, "chunk_count": count}, connection=connection)
        except Exception as error:
            reason = str(error) if isinstance(error, IngestionError) else "The experiment index could not be built."
            with connect(self.database) as connection:
                connection.execute("UPDATE index_configs SET status='failed',status_reason=? WHERE index_config_id=?",
                                   (reason, index_id))
            raise IngestionError(reason) from None

    def activate_experiment(self, job, index_id):
        kb_id = job["kb_id"]
        with connect(self.database, rows=True) as connection:
            config = experiment_config(connection, kb_id, index_id)
            if config is None or config["deleted_at"] or config["status"] != "ready":
                raise IngestionError("The experiment index is unavailable.")
            memberships = dict(connection.execute(
                "SELECT version_id,chunk_count FROM index_versions WHERE index_config_id=? AND status='ready'", (index_id,),
            ))
        if set(memberships) != set(json.loads(config["document_version_ids"])):
            raise IngestionError("The experiment index is incomplete.")
        if self.indexes.client.count(config["collection_name"], exact=True).count != sum(memberships.values()):
            raise IngestionError("The experiment index has an unexpected point count.")
        self.reindex(job, {"config": {key: config[key] for key in CONFIG_KEYS}})

    def delete_experiment(self, job, index_id):
        with connect(self.database, rows=True) as connection:
            config = experiment_config(connection, job["kb_id"], index_id)
            if config is None or connection.execute(
                "SELECT 1 FROM knowledge_bases WHERE active_index_config_id=?", (index_id,),
            ).fetchone():
                raise IngestionError("Only experiment indexes can be deleted.")
            collection = config["collection_name"]
            if any(alias.collection_name == collection for alias in self.indexes.client.get_aliases().aliases):
                raise IngestionError("An aliased collection cannot be deleted.")
            connection.execute("UPDATE index_configs SET status='failed',status_reason='Deletion pending' "
                               "WHERE index_config_id=? AND deleted_at IS NULL", (index_id,))
        if config["deleted_at"] is None and self.indexes.client.collection_exists(collection):
            self.indexes.client.delete_collection(collection)
        with connect(self.database) as connection:
            connection.execute("UPDATE index_configs SET deleted_at=COALESCE(deleted_at,CURRENT_TIMESTAMP),"
                               "status_reason=NULL WHERE index_config_id=?", (index_id,))
            self.update(job, "Ready", result={"deleted_index_id": index_id}, connection=connection)

    def reindex(self, job, request):
        kb_id = job["kb_id"]
        target = request.get("config") or desired_index(self.settings)
        config = self.indexes.candidate(kb_id, job["job_id"], target)
        with connect(self.database, rows=True) as connection:
            current = active_index(connection, kb_id)
            rows = connection.execute(
                "SELECT v.*,d.kb_id FROM document_versions v JOIN documents d ON d.document_id=v.document_id "
                "WHERE d.kb_id=? AND v.status IN ('ready','archived') ORDER BY v.created_at,v.version_id",
                (kb_id,),
            ).fetchall()
        if current is not None and current["index_config_id"] == config["index_config_id"]:
            self.indexes.publish_alias(kb_id, config["collection_name"])
            self.update(job, "Ready", result={"index_config_id": config["index_config_id"]})
            return
        if current is not None:
            self.indexes.publish_alias(kb_id, current["collection_name"])
        with connect(self.database) as connection:
            connection.execute("UPDATE index_configs SET status='building',status_reason=NULL WHERE index_config_id=?",
                               (config["index_config_id"],))
        try:
            counts = [(row["version_id"], self.index_version(job, row, config)) for row in rows]
            self.indexes.ensure_collection(config)
            self.indexes.publish_alias(kb_id, config["collection_name"])
            with connect(self.database) as connection:
                for version_id, count in counts:
                    indexed_version(connection, config, version_id, count)
                connection.execute("UPDATE index_configs SET status='ready' WHERE index_config_id=?",
                                   (config["index_config_id"],))
                connection.execute("UPDATE knowledge_bases SET active_index_config_id=? WHERE kb_id=?",
                                   (config["index_config_id"], kb_id))
                self.update(job, "Ready", result={"index_config_id": config["index_config_id"],
                                                  "chunk_count": sum(count for _, count in counts)},
                            connection=connection)
        except Exception:
            if current is not None:
                self.indexes.publish_alias(kb_id, current["collection_name"])
            else:
                self.indexes.remove_alias(kb_id, config["collection_name"])
            with connect(self.database) as connection:
                connection.execute(
                    "UPDATE index_configs SET status='failed',status_reason='The production rebuild failed.' "
                    "WHERE index_config_id=?", (config["index_config_id"],),
                )
            raise

    def queue_preprocessing_rebuilds(self):
        desired = desired_index(self.settings)
        sparse = {key: desired[key] for key in ("sparse_model", "sparse_preprocessing")}
        with connect(self.database, rows=True) as connection:
            indexes = connection.execute(
                "SELECT i.* FROM index_configs i JOIN knowledge_bases k ON i.index_config_id=k.active_index_config_id "
                "WHERE i.sparse_model IS NOT ? OR i.sparse_preprocessing IS NOT ?", tuple(sparse.values()),
            ).fetchall()
            for config in indexes:
                target = {key: config[key] for key in CONFIG_KEYS} | sparse
                request = {"config": target, "sparse_rebuild": True}
                previous = connection.execute(
                    "SELECT 1 FROM ingestion_jobs WHERE kb_id=? AND operation='reindex' AND request_json=? "
                    "AND state NOT IN ('Ready','Skipped')", (config["kb_id"], json.dumps(request)),
                ).fetchone()
                if previous is None:
                    jobs.enqueue(self.database, config["kb_id"], "reindex", request, connection=connection)

    def delete(self, job, request):
        document_id = request["document_id"]
        kb_id = job["kb_id"]
        with connect(self.database, rows=True) as connection:
            connection.execute("BEGIN IMMEDIATE")
            dependent = experiment_dependencies(connection, kb_id, document_id)
            if dependent and not request.get("confirmed"):
                raise IngestionError("A version belongs to an experiment index. Confirm deletion to continue.")
            connection.executemany(
                "UPDATE index_configs SET status='failed',status_reason='A frozen document version was deleted.' "
                "WHERE index_config_id=?", [(index_id,) for index_id in dependent],
            )
            indexes = connection.execute("SELECT * FROM index_configs WHERE kb_id=?", (kb_id,)).fetchall()
            versions = connection.execute(
                "SELECT version_id FROM document_versions WHERE document_id=?", (document_id,),
            ).fetchall()
        for index in indexes:
            if self.indexes.client.collection_exists(index["collection_name"]):
                self.indexes.client.delete(index["collection_name"], point_filter(kb_id, document_id), wait=True)
        for kind in ("original", "parsed"):
            path = contained(self.root, f"{kind}/{document_id}")
            if path.exists():
                shutil.rmtree(path)
        for row in versions:
            stage_path(self.root, row["version_id"]).unlink(missing_ok=True)
        with connect(self.database) as connection:
            connection.execute("BEGIN IMMEDIATE")
            for row in versions:
                version_id = row["version_id"]
                for table in ("document_products", "index_versions"):
                    connection.execute(f"DELETE FROM {table} WHERE version_id=?", (version_id,))
            connection.execute("UPDATE documents SET active_version_id=NULL WHERE document_id=? AND kb_id=?",
                               (document_id, kb_id))
            connection.execute("UPDATE ingestion_jobs SET document_id=NULL,version_id=NULL WHERE document_id=?",
                               (document_id,))
            connection.execute("DELETE FROM document_versions WHERE document_id=?", (document_id,))
            connection.execute("DELETE FROM documents WHERE document_id=? AND kb_id=?", (document_id, kb_id))
            for index in indexes:
                if index["purpose"] == "experiment":
                    continue
                remaining = connection.execute("SELECT version_id FROM index_versions WHERE index_config_id=? ORDER BY version_id",
                                               (index["index_config_id"],)).fetchall()
                connection.execute("UPDATE index_configs SET document_version_ids=? WHERE index_config_id=?",
                                   (json.dumps([row[0] for row in remaining]), index["index_config_id"]))
            self.update(job, "Ready", result={"deleted_document_id": document_id}, connection=connection)

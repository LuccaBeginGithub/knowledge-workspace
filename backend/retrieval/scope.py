import json
from dataclasses import dataclass

from backend.ingestion.indexes import active_index
from backend.storage.database import connect


class RetrievalError(ValueError):
    """A short diagnostic safe to return to the model."""


def product_family(products, product_ids):
    direct = set(product_ids)
    if direct - products.keys():
        raise RetrievalError("Unknown product ID in this scope.")
    parents = {key: product["parent_product_id"] for key, product in products.items()}
    ancestors = set()
    for key in direct:
        parent = parents[key]
        while parent in parents and parent not in ancestors:
            ancestors.add(parent)
            parent = parents[parent]
    descendants = direct.copy()
    while True:
        children = {key for key, parent in parents.items() if parent in descendants}
        if children <= descendants:
            return ancestors | descendants
        descendants.update(children)


@dataclass(frozen=True)
class RunScope:
    kb_id: str
    index: dict | None
    versions: dict
    active: dict
    products: dict
    all_versions: bool = False

    def select(self, *, product_ids=None, document_ids=None, version_ids=None, history=False):
        products = product_family(self.products, product_ids) if product_ids is not None else None
        if document_ids is not None and set(document_ids) - {row["document_id"] for row in self.versions.values()}:
            raise RetrievalError("Unknown or unavailable document ID.")
        if version_ids is not None and set(version_ids) - self.versions.keys():
            raise RetrievalError("Unknown or unauthorized version ID.")
        defaults = self.versions if history or self.all_versions else self.active.values()
        selected = set(version_ids if version_ids is not None else defaults)
        return [row for key, row in self.versions.items() if key in selected
                and (document_ids is None or row["document_id"] in document_ids)
                and (products is None or products.intersection(row["product_ids"]))]

    def document_version(self, document_id, version_id):
        if version_id is None and self.all_versions and document_id not in self.active:
            if any(row["document_id"] == document_id for row in self.versions.values()):
                raise RetrievalError("Select a version ID from the versions in this index.")
        selected = version_id if version_id is not None else self.active.get(document_id)
        version = self.versions.get(selected)
        if version is None or version["document_id"] != document_id:
            raise RetrievalError("Document version is unavailable in this run.")
        return version


def snapshot(database, kb_id, *, document_ids=None, product_ids=None):
    return _snapshot(database, kb_id, document_ids, product_ids)


def lab_snapshot(database, kb_id, index_config_id, *, document_ids=None, product_ids=None, version_ids=None):
    return _snapshot(database, kb_id, document_ids, product_ids, index_config_id, version_ids)


def _snapshot(database, kb_id, document_ids, product_ids, index_config_id=None, version_ids=None):
    with connect(database, rows=True, read_only=True) as db:
        db.execute("BEGIN")
        if db.execute("SELECT 1 FROM knowledge_bases WHERE kb_id=?", (kb_id,)).fetchone() is None:
            raise RetrievalError("Unknown knowledge base.")
        lab = index_config_id is not None
        index = (db.execute("SELECT * FROM index_configs WHERE kb_id=? AND index_config_id=?",
                            (kb_id, index_config_id)).fetchone() if lab else active_index(db, kb_id))
        if lab and (index is None or index["status"] != "ready" or index["deleted_at"] is not None):
            raise RetrievalError("The selected index is unavailable.")
        if not lab and index is not None and (index["kb_id"], index["purpose"], index["status"]) != (kb_id, "production", "ready"):
            raise RetrievalError("The active production index is unavailable.")
        products = {
            row["product_id"]: dict(row) | {"aliases": json.loads(row["aliases"])}
            for row in db.execute("SELECT * FROM products WHERE kb_id=? ORDER BY name,product_id", (kb_id,))
        }
        if product_ids is not None:
            family = product_family(products, product_ids)
            products = {key: value for key, value in products.items() if key in family}
        if document_ids is not None:
            document_ids = set(document_ids)
            known = {row[0] for row in db.execute("SELECT document_id FROM documents WHERE kb_id=?", (kb_id,))}
            if document_ids - known:
                raise RetrievalError("Unknown or unavailable document ID.")
        versions = {}
        active = {}
        if index is None:
            return RunScope(kb_id, None, versions, active, products)

        records = db.execute(
            "SELECT v.*, d.source_type, d.active_version_id, d.name FROM documents d "
            "JOIN document_versions v USING(document_id) JOIN index_versions iv USING(version_id) "
            "WHERE d.kb_id=? AND iv.index_config_id=? AND iv.status='ready' AND v.status IN ('ready','archived') "
            "ORDER BY d.document_id, v.created_at, v.version_id", (kb_id, index["index_config_id"]),
        ).fetchall()
        if lab and index["purpose"] == "experiment":
            manifest = set(json.loads(index["document_version_ids"]))
            records = [row for row in records if row["version_id"] in manifest]
            if {row["version_id"] for row in records} != manifest:
                raise RetrievalError("A frozen experiment version is unavailable.")
        for row in records:
            key, document_id = row["version_id"], row["document_id"]
            if document_ids is not None and document_id not in document_ids:
                continue
            ids = [item[0] for item in db.execute(
                "SELECT dp.product_id FROM document_products dp JOIN products p USING(product_id) "
                "WHERE dp.version_id=? AND p.kb_id=? ORDER BY dp.product_id", (key, kb_id),
            )]
            if product_ids is not None and not products.keys() & ids:
                continue
            versions[key] = dict(row) | {"product_ids": ids}
            if key == row["active_version_id"]:
                active[document_id] = key
    if lab:
        if version_ids is not None:
            requested = set(version_ids)
            if requested - versions.keys():
                raise RetrievalError("Unknown or unauthorized version ID.")
            versions = {key: row for key, row in versions.items() if key in requested}
        grouped = {}
        for key, row in versions.items():
            grouped.setdefault(row["document_id"], []).append(key)
        active = {document: keys[0] for document, keys in grouped.items() if len(keys) == 1}
    return RunScope(kb_id, dict(index), versions, active, products, all_versions=lab)

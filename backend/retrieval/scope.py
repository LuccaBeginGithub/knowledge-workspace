import json
from dataclasses import dataclass

from backend.ingestion.indexes import active_index
from backend.storage.database import connect


class RetrievalError(ValueError):
    """A short diagnostic safe to return to the model."""


@dataclass(frozen=True)
class RunScope:
    kb_id: str
    index: dict | None
    versions: dict
    active: dict
    products: dict

    def family(self, product_ids):
        direct = set(product_ids or ())
        if direct - self.products.keys():
            raise RetrievalError("Unknown product ID in this knowledge base.")
        parents = {key: product["parent_product_id"] for key, product in self.products.items()}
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
                break
            descendants.update(children)
        return ancestors | descendants

    def select(self, *, product_ids=None, document_ids=None, version_ids=None, history=False):
        products = self.family(product_ids)
        if document_ids and set(document_ids) - {row["document_id"] for row in self.versions.values()}:
            raise RetrievalError("Unknown or unavailable document ID.")
        if version_ids and set(version_ids) - self.versions.keys():
            raise RetrievalError("Unknown or unauthorized version ID.")
        selected = set(version_ids or (self.versions if history else self.active.values()))
        return [row for key, row in self.versions.items() if key in selected
                and (not document_ids or row["document_id"] in document_ids)
                and (not products or products.intersection(row["product_ids"]))]

    def document_version(self, document_id, version_id):
        version = self.versions.get(version_id or self.active.get(document_id))
        if version is None or version["document_id"] != document_id:
            raise RetrievalError("Document version is unavailable in this run.")
        return version


def snapshot(database, kb_id, historical_version_ids=()):
    history = set(historical_version_ids)
    with connect(database, rows=True, read_only=True) as db:
        db.execute("BEGIN")
        if db.execute("SELECT 1 FROM knowledge_bases WHERE kb_id=?", (kb_id,)).fetchone() is None:
            raise RetrievalError("Unknown knowledge base.")
        index = active_index(db, kb_id)
        records = db.execute(
            "SELECT v.*, d.source_type, d.active_version_id, d.name FROM documents d "
            "JOIN document_versions v USING(document_id) WHERE d.kb_id=? AND v.status IN ('ready','archived') "
            "ORDER BY d.document_id, v.created_at, v.version_id", (kb_id,),
        ).fetchall()
        products = {
            row["product_id"]: dict(row) | {"aliases": json.loads(row["aliases"])}
            for row in db.execute("SELECT * FROM products WHERE kb_id=? ORDER BY name,product_id", (kb_id,))
        }
        versions = {}
        active = {}
        for row in records:
            key, document_id = row["version_id"], row["document_id"]
            if key == row["active_version_id"]:
                active[document_id] = key
            elif key not in history:
                continue
            ids = [item[0] for item in db.execute(
                "SELECT dp.product_id FROM document_products dp JOIN products p USING(product_id) "
                "WHERE dp.version_id=? AND p.kb_id=? ORDER BY dp.product_id", (key, kb_id),
            )]
            versions[key] = dict(row) | {"product_ids": ids}
        if history - versions.keys():
            raise RetrievalError("One or more requested historical versions are unavailable.")
    return RunScope(kb_id, dict(index) if index else None, versions, active, products)

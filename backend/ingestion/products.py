import json
import re
from urllib.parse import unquote, urlsplit

from backend.ingestion.jobs import IngestionError
from backend.ingestion.readers import headings


def registry(connection, kb_id):
    rows = connection.execute(
        "SELECT product_id,kb_id,name,aliases,parent_product_id FROM products WHERE kb_id=? ORDER BY name,product_id",
        (kb_id,),
    )
    return [dict(row) | {"aliases": json.loads(row["aliases"])} for row in rows]


def validate_products(connection, kb_id, product_ids):
    products = {row["product_id"]: row for row in registry(connection, kb_id)}
    if set(product_ids) - products.keys():
        raise IngestionError("One or more product IDs do not belong to this knowledge base.")
    return products


def match_aliases(text, products):
    matches = []
    for product in products:
        for alias in {product["name"], *product["aliases"]}:
            escaped = re.escape(alias.casefold())
            pattern = (r"(?<![a-z0-9])" + escaped + r"(?![a-z0-9])"
                       if re.search(r"[a-z0-9]", alias, flags=re.I) else escaped)
            for match in re.finditer(pattern, text.casefold()):
                matches.append((match.start(), match.end(), alias, product["product_id"]))
    kept = []
    for start, end, alias, product_id in sorted(matches, key=lambda match: (
        -(match[1] - match[0]), match[0], match[2], match[3],
    )):
        if not any(start < right and left < end and (start, end) != (left, right)
                   for left, right, _, _ in kept):
            kept.append((start, end, alias, product_id))
    ids = list(dict.fromkeys(product for _, _, _, product in kept))
    first = kept[0][2] if kept else None
    ambiguous = any(
        len({item[3] for item in kept if item[:2] == span}) > 1
        for span in {item[:2] for item in kept}
    )
    return ids, first, ambiguous


def extract_product_metadata(kb_id, filename, source_url, markdown, user_product_ids, *, connection):
    products = validate_products(connection, kb_id, user_product_ids or [])
    if user_product_ids is not None:
        return {"product_ids": list(dict.fromkeys(user_product_ids)), "source": "user",
                "matched_alias": None, "requires_confirmation": False}
    title = next((name for level, name in headings(markdown) if level == 1), "")
    inputs = (("url", unquote(urlsplit(source_url).path).replace("-", " ") if source_url else ""),
              ("filename", (filename or "").replace("_", " ").replace("-", " ")), ("heading", title))
    matches = []
    for source, value in inputs:
        ids, alias, ambiguous = match_aliases(value, products.values())
        if ids:
            matches.append((source, ids, alias, ambiguous))
    if not matches:
        return {"product_ids": [], "source": None, "matched_alias": None, "requires_confirmation": False}
    source, ids, alias, ambiguous = matches[0]
    return {"product_ids": ids, "source": source, "matched_alias": alias,
            "requires_confirmation": ambiguous or any(set(other) != set(ids) for _, other, _, _ in matches[1:])}

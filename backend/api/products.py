import json
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints

from backend.api.ingestion import KB, ensure_kb
from backend.ingestion.products import registry
from backend.storage.database import connect

router = APIRouter()
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ProductInput(BaseModel):
    name: Label
    aliases: list[Label] = Field(default_factory=list)
    parent_product_id: str | None = None


class ProductUpdate(BaseModel):
    name: Label | None = None
    aliases: list[Label] | None = None
    parent_product_id: str | None = None


def check_parent(products, product_id, parent):
    seen = {product_id}
    while parent is not None:
        if parent in seen or parent not in products:
            raise HTTPException(422, "Invalid product parent")
        seen.add(parent)
        parent = products[parent]["parent_product_id"]


@router.get("/products")
def list_products(request: Request, kb_id: KB = "default"):
    with connect(request.app.state.database, rows=True) as connection:
        ensure_kb(connection, kb_id)
        return registry(connection, kb_id)


@router.post("/products", status_code=201)
def add_product(request: Request, payload: ProductInput, kb_id: KB = "default"):
    product_id = uuid4().hex
    with connect(request.app.state.database, rows=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        ensure_kb(connection, kb_id)
        products = {row["product_id"]: row for row in registry(connection, kb_id)}
        check_parent(products, product_id, payload.parent_product_id)
        connection.execute("INSERT INTO products(product_id,kb_id,name,aliases,parent_product_id) VALUES (?,?,?,?,?)",
                           (product_id, kb_id, payload.name, json.dumps(payload.aliases), payload.parent_product_id))
    return {"product_id": product_id, "kb_id": kb_id, **payload.model_dump()}


@router.patch("/products/{product_id}")
def patch_product(request: Request, product_id: str, payload: ProductUpdate, kb_id: KB = "default"):
    with connect(request.app.state.database, rows=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        products = {row["product_id"]: row for row in registry(connection, kb_id)}
        if product_id not in products:
            raise HTTPException(404, "Product not found")
        product = products[product_id] | payload.model_dump(exclude_unset=True)
        if product["name"] is None or product["aliases"] is None:
            raise HTTPException(422, "Product name and aliases must be present")
        check_parent(products, product_id, product["parent_product_id"])
        connection.execute("UPDATE products SET name=?,aliases=?,parent_product_id=? WHERE kb_id=? AND product_id=?",
                           (product["name"], json.dumps(product["aliases"]), product["parent_product_id"],
                            kb_id, product_id))
    return product

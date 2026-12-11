"""Ingest each official URL once into a fresh evaluation backend."""
import json
import sys
import time
import tomllib
from pathlib import Path

import httpx


def ingest(backend):
    if backend.rstrip("/") not in {"http://127.0.0.1:8014", "http://127.0.0.1:8015"}:
        raise ValueError("Choose the isolated original or document evaluation endpoint.")
    urls = tomllib.loads(Path(__file__).with_name("corpus.toml").read_text())["urls"]
    with httpx.Client(base_url=backend, timeout=30) as client:
        routes = client.get("/openapi.json").raise_for_status().json()["paths"]
        if client.get("/documents").raise_for_status().json():
            raise RuntimeError("Use a fresh evaluation backend.")
        products = {}
        if "/products" in routes:
            for model in ["matrice_5t", "matrice_400"]:
                products[model] = client.post("/products", json={"name": model}).raise_for_status().json()["product_id"]
        for url in urls:
            payload = {"url": url}
            if products:
                model = url.split("/")[4].replace("-", "_")
                payload["product_ids"] = [products[model]]
            job_id = client.post("/documents/url", json=payload).raise_for_status().json()["job_id"]
            while True:
                job = client.get(f"/jobs/{job_id}").raise_for_status().json()
                if job["state"] in {"Ready", "Failed", "Skipped"}:
                    break
                time.sleep(0.5)
            print(json.dumps({"source": payload, "job": job}, ensure_ascii=False), flush=True)
            if job["state"] != "Ready" or not (job["result"] or {}).get("chunk_count"):
                raise RuntimeError(job["error"] or "Incomplete corpus import.")


if __name__ == "__main__":
    ingest(sys.argv[1])

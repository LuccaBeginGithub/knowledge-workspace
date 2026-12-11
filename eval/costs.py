"""Enrich saved trials with OpenRouter accounting, without reissuing model requests."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx

from backend.config import load_settings
from eval.compare import save


def accounting(client, call, prices):
    generation = call["provider_id"]
    if generation:
        try:
            response = client.get("/generation", params={"id": generation})
            if response.is_success:
                data = response.json()["data"]
                if data.get("total_cost") is not None:
                    return {"usd": float(data["total_cost"]), "basis": "provider"}
        except httpx.HTTPError:
            pass
    usage = call.get("usage")
    price = prices.get(call["model_requested"])
    if usage and price and all(k in usage for k in ("prompt_tokens", "completion_tokens")):
        amount = usage["prompt_tokens"] * float(price["prompt"]) + usage["completion_tokens"] * float(price["completion"])
        return {"usd": amount, "basis": "uncached list-price estimate", "price_per_token": price}
    return {"usd": None, "basis": "unavailable"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settings_root", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1] / "results"
    key = load_settings(args.settings_root.resolve()).chat_key
    with httpx.Client(base_url="https://openrouter.ai/api/v1", headers={"Authorization": "Bearer " + key}, timeout=12) as client:
        models = client.get("/models").raise_for_status().json()["data"]
        prices = {model["id"]: model["pricing"] for model in models}
        for arm in ("original", "document-centric", "top5"):
            path = root / (arm + ".json")
            rows = json.loads(path.read_text())
            for row in rows:
                if row.get("status") == "N/A":
                    continue
                costs = [accounting(client, call, prices) for call in row["trace"]["calls"]]
                row["billing"] = {"calls": costs, "as_of": datetime.now(timezone.utc).date().isoformat(),
                                  "known_usd": round(sum(c["usd"] for c in costs if c["usd"] is not None), 10),
                                  "complete": bool(costs) and all(c["usd"] is not None for c in costs)}
            save(path, rows)


if __name__ == "__main__":
    main()

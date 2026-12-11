"""Run either clean checkout against its own disposable state."""
import os
import sys
from dataclasses import replace
from pathlib import Path

import uvicorn

if __name__ == "__main__":
    checkout = Path.cwd().resolve()
    sys.path.insert(0, str(checkout))
    from backend.config import load_settings
    from backend.main import create_app

    arm = os.environ["EVAL_ARM"]
    if arm not in {"original", "document"}:
        raise ValueError("Choose original or document.")
    root = Path(os.environ["EVAL_DATA_DIR"]).resolve()
    database = Path(os.environ["EVAL_DB"]).resolve()
    namespace = os.environ["EVAL_COLLECTION"]
    port = int(os.environ["EVAL_PORT"])
    if root != checkout / "data-4d" or database != root / "app.db" or namespace != f"test_4d_{arm}":
        raise ValueError("Use this worktree's data-4d, its app.db and the arm-specific test alias.")
    if port in (3000, 6333, 8000):
        raise ValueError("Choose an isolated application port.")
    owner = Path(os.environ["EVAL_SETTINGS_ROOT"]).resolve()
    if checkout == owner or root.is_relative_to(owner) or not (checkout / ".git").is_file():
        raise ValueError("The evaluation server needs a separate linked worktree.")
    credentials = load_settings(owner)
    settings = replace(credentials, data_dir=root, parameters=load_settings(checkout).parameters,
                       qdrant_url=os.environ.get("EVAL_QDRANT_URL", credentials.qdrant_url),
                       langfuse_public_key="", langfuse_secret_key="")
    app = create_app(settings, ingestion_namespace=namespace)
    if arm == "document":
        from eval.top5_rag import router
        app.include_router(router)
    uvicorn.run(app, host="127.0.0.1", port=port)

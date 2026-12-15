# 本机 Matrice 400 工作区运行指南 · Local workspace runbook

[中文项目介绍](../README.zh-CN.md) · [English project overview](../README.en.md)

本指南适用于已配置的 Matrice 400 资料库。其原件、Markdown、SQLite 数据库（`app.db`）和 Qdrant 存储位于相邻工作树的 `../knowledge-workspace-4d/data-4d/`。服务已启动时可直接打开[已有工作区](http://127.0.0.1:3015/workspace)。

These commands restart the provisioned Matrice 400 library. Its original files, Markdown, SQLite database (`app.db`) and Qdrant storage live in the adjacent worktree under `../knowledge-workspace-4d/data-4d/`. If the services are running, open the [existing workspace](http://127.0.0.1:3015/workspace).

重启时，每个服务各用一个终端，均从主仓库根目录开始。For a restart, start each service in its own terminal from the main repository root.

## 1. Qdrant

```sh
cd ../knowledge-workspace-4d/data-4d/qdrant-service
QDRANT__SERVICE__HOST=127.0.0.1 QDRANT__SERVICE__HTTP_PORT=16333 \
QDRANT__SERVICE__GRPC_PORT=16334 QDRANT__TELEMETRY_DISABLED=true ./qdrant
```

## 2. FastAPI

后端使用已有的模型缓存和主仓库的对话配置。The API uses the existing model cache and reads chat settings from the main checkout.

```sh
cd ../knowledge-workspace-4d
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 \
HF_HUB_OFFLINE=1 FASTEMBED_CACHE_PATH="$HOME/.cache/fastembed" \
UV_PROJECT_ENVIRONMENT=../knowledge-workspace/.venv \
EVAL_ARM=document EVAL_DATA_DIR=data-4d EVAL_DB=data-4d/app.db \
EVAL_COLLECTION=test_4d_document EVAL_PORT=8015 EVAL_SETTINGS_ROOT=../knowledge-workspace \
EVAL_QDRANT_URL=http://127.0.0.1:16333 uv run --locked python eval/server.py
```

## 3. Next.js

前端使用主仓库的构建。首次运行 `start` 前先执行 `pnpm --dir frontend build`。The frontend uses the main checkout’s build. Run `pnpm --dir frontend build` before the first `start`.

```sh
WORKSPACE_BACKEND_URL=http://127.0.0.1:8015 pnpm --dir frontend start -p 3015
```

[工作区 · Workspace](http://127.0.0.1:3015/workspace) · [服务状态 · API health](http://127.0.0.1:8015/health)

# Knowledge Workspace 中文指南

[项目首页](./README.md) · [English](./README.en.md) · [架构设计](#架构设计) · [本地启动](#本地启动)

Knowledge Workspace 是一个单用户知识库。你可以导入手册、规格页和笔记，向 Copilot 提问，再从回答中的引用回到对应版本的原文。如果想了解某个段落为什么被找到，可以在检索实验室单独运行同一个问题。

## 从资料到回答

![工作区左侧列出已导入的来源，中间打开 Matrice 400 快速入门指南的装箱清单原页，右侧是已有的中文问答](./docs/images/workspace.png)

图中的装箱清单用插图展示物品。工作区把 PDF 原页和对话并排放置，方便在提取的文字不足以列出所有物品时，直接核对插图。

- **管理来源**　上传 PDF、DOCX、PPTX、XLSX、Markdown 或 TXT，也可以导入静态网页或 PDF 链接。来源列表显示原始文件名或网址、上传日期。导入进度显示处理阶段，重复内容会被识别，更新资料时可保留旧版本。
- **阅读文档**　在原件、带目录的 Markdown 和分块视图之间切换，查看同一段内容在原文和索引中的样子。PDF 原页保留插图，索引保留可读文字、图注、表格和来源位置。
- **使用 Copilot**　下拉菜单切换已有对话，「新建会话」另开会话。每轮可以选择模型，并在「智能体活动」中查看实际使用的模型、工具调用和检索证据。界面支持简体中文和英文，浏览器会记住选择，资料与消息保留原文。

### 核对一条引用

在已有回答中打开图传规格的引用，可以看到文档 `matrice-400/specs · v1`、章节路径和完整分块。这样可以一并读到距离和适用条件。在无干扰、无遮挡时，FCC 对应 40 公里，CE/SRRC/MIC 对应 20 公里。引用卡和分块查看器显示同一份文本。若旧索引的分块已被替换，历史引用仍可显示已校验的引文。

<img src="./docs/images/citation.png" width="540" alt="图传规格引用卡，显示文档版本、章节路径及不同标准下的最大信号有效距离">

### 复现一次检索

在检索实验室中选中 `matrice-400/specs · v1`，输入「最大信号有效距离（无干扰、无遮挡）」，选择混合检索并将「返回数量 (Top-k)」设为 3。这次实际查询返回了三个分块，排在首位的正是上图的图传段落。切换到关键词或语义检索，可以对照排名、耗时和上下文 token 数。实验室也支持预览分块和建立实验索引。

<details>
<summary>查看这次检索的设置和首条结果</summary>

![检索实验室中限定规格文档版本，使用混合检索查询最大信号有效距离，首条结果包含 FCC 和 CE 的距离](./docs/images/retrieval-lab.png)

</details>

## 架构设计

| 环节 | 实现 |
| --- | --- |
| 工作区 | Next.js 和 React 提供来源、阅读器和对话界面。普通操作通过 REST 访问 FastAPI，CopilotKit 通过 AG-UI 接收回答和工具事件。 |
| 导入与存储 | 后台任务保存原件，将其解析为 Markdown。PDF 和 Office 文件用 Docling 解析，扫描件可用 RapidOCR 识别。原件和 Markdown 分别保存在 `data/original/` 和 `data/parsed/`，SQLite 的 `data/app.db` 记录文档版本、任务、对话和运行记录。 |
| 索引与检索 | 按 Markdown 章节和句子分块，保留文档标题、章节路径和正文。内嵌图片的编码在索引前移除。Qdrant 存放 Qwen3 语义向量和 BM25 稀疏向量，默认以倒数排名融合（RRF）合并两路结果。 |
| 回答与引用 | LlamaIndex 的 FunctionAgent 通过 OpenRouter 调用模型。它可搜索当前版本、浏览目录、读取章节或文档、展开相邻分块。后端用本轮取得的证据逐字校验引文，并记录版本和来源位置。 |

每个问题有独立的工具调用、证据 token 和时间预算。达到检索上限时，Copilot 会用已取得的证据整理回答，证据不足时说明缺口。模型、检索默认值和预算见[应用配置](./config.yaml)，依赖版本见[技术栈](./TECH_STACK.md)。

## 本地启动

**本机已有 Matrice 400 资料库**可直接打开[现有工作区](http://127.0.0.1:3015/workspace)。它使用独立的数据目录和索引。新安装请按下列步骤启动，默认工作区端口为 3000。

### 新安装

准备 Python 3.12.16、uv 0.13.8、Node.js 22.14.0、pnpm 10.6.4 和带 Compose 的 Docker。以下命令在仓库根目录运行。

```sh
uv sync --locked
pnpm --dir frontend install --frozen-lockfile
test -f .env || cp .env.example .env
```

要使用对话，在根目录的 `.env` 中填写 `OPENROUTER_API_KEY` 和支持工具调用的 `MODEL_NAME`。留空也可使用导入、阅读和检索。首次索引需要下载约 1.2 GB 的 Qwen3 嵌入模型，解析 PDF 或 Office 文件还可能下载 Docling 和 OCR 模型。

在第一个终端启动 Qdrant 和 API。

```sh
docker compose up -d qdrant
uv run --locked uvicorn backend.main:app --reload
```

在第二个终端启动前端。

```sh
WORKSPACE_BACKEND_URL=http://127.0.0.1:8000 pnpm --dir frontend dev
```

打开[本地工作区](http://127.0.0.1:3000/workspace)，导入一份文件，等导入任务完成后即可查看分块或提问。可通过[健康检查](http://127.0.0.1:8000/health)查看服务状态，或浏览 [API 文档](http://127.0.0.1:8000/docs)。

<details>
<summary>重启本机已有的 Matrice 400 资料库</summary>

这套实例使用相邻工作树 `../knowledge-workspace-4d/data-4d/` 中的文件、SQLite 数据库和 Qdrant 存储。若服务已停止，分别在三个终端执行以下命令。每个终端都从主仓库根目录开始。

**1. Qdrant**（HTTP 端口 16333）

```sh
cd ../knowledge-workspace-4d/data-4d/qdrant-service
QDRANT__SERVICE__HOST=127.0.0.1 QDRANT__SERVICE__HTTP_PORT=16333 \
QDRANT__SERVICE__GRPC_PORT=16334 QDRANT__TELEMETRY_DISABLED=true ./qdrant
```

**2. FastAPI**（端口 8015，使用本机已有的模型缓存和主仓库的对话配置）

```sh
cd ../knowledge-workspace-4d
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 \
HF_HUB_OFFLINE=1 FASTEMBED_CACHE_PATH="$HOME/.cache/fastembed" \
UV_PROJECT_ENVIRONMENT=../knowledge-workspace/.venv \
EVAL_ARM=document EVAL_DATA_DIR=data-4d EVAL_DB=data-4d/app.db \
EVAL_COLLECTION=test_4d_document EVAL_PORT=8015 EVAL_SETTINGS_ROOT=../knowledge-workspace \
EVAL_QDRANT_URL=http://127.0.0.1:16333 uv run --locked python eval/server.py
```

**3. 前端**（端口 3015，使用主仓库的前端构建）

首次运行 `start` 前先执行 `pnpm --dir frontend build`。

```sh
WORKSPACE_BACKEND_URL=http://127.0.0.1:8015 pnpm --dir frontend start -p 3015
```

</details>

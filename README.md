# Technical Sales Copilot — 工业产品 AI 售前技术助手

[English](./README.en.md) · [开发验证记录](./docs/STATUS.md)

## 项目概览

在工业产品销售过程中，客户经常提出涉及产品规格、型号差异、使用条件及技术限制的问题。由于技术资料分散、产品型号众多且文档持续更新，销售人员往往需要花费大量时间查阅资料，或反复向研发团队确认，影响客户响应效率，也增加了技术团队的沟通成本。

基于此前在工业产品公司的实际工作观察，本项目构建了一个基于 Agentic RAG 的售前技术咨询助手，将产品知识库、智能问答与原文核查集成在同一工作台中。

**核心业务价值：**

- **提高客户响应效率：** 通过自然语言快速查询产品参数及技术限制。
- **减少重复技术咨询：** 让销售人员自主获取有文档依据的技术信息。
- **辅助售前选型：** 比较不同产品型号、技术规格及适用条件。
- **降低错误答复风险：** 通过文档版本管理与可验证引用，避免误用过时资料或混淆产品规格。

项目使用 DJI 官方公开的工业无人机及机场产品技术资料进行开发与测试，覆盖中英文技术术语、复杂表格、相近型号及固件版本等真实检索挑战。

当前为独立开发的单用户原型，尚未在真实企业环境中部署。测试知识库仅用于本地验证，不随仓库分发。

![售前技术咨询工作台](./docs/images/workspace.zh-CN.png)

## 核心功能

- **产品知识库**支持 PDF、DOCX、PPTX、XLSX、Markdown、TXT，以及静态网页或 PDF 链接。可以查看导入进度、识别重复内容，并在更新时保留历史版本。
- **技术咨询助手与文档查看器**将客户问题与原件、Markdown、分块并排展示。可以核查参数和使用限制、比较型号，或从版本列表打开不同修订版核对变化。「智能体活动」展示本轮使用的工具和证据。界面支持中文和英文。
- **检索实验室**可预览分块，在选定文档版本上按排名、延迟和上下文 token 数比较语义、关键词与混合检索。

例如，`matrice-400/specs · v1` 的引用同时给出了无干扰、无遮挡这一适用条件。FCC 标准下为 40 公里，CE/SRRC/MIC 标准下为 20 公里。

<img src="./docs/images/citation.zh-CN.png" width="540" alt="Matrice 400 规格引用卡，保留文档版本、图传章节、各标准下的距离和测试条件">

## 架构与设计决策

导入任务用 Docling 解析 PDF 和 Office 文档，用 RapidOCR 识别扫描 PDF，生成作为原文依据的 Markdown。索引可由这些文件重建。查询时，前端通过 REST 获取文档视图，通过 CopilotKit 和 AG-UI 接收智能体的回答流。[技术栈](./TECH_STACK.md)

```mermaid
flowchart LR
    UI["售前工作台 / Next.js"] --> API["FastAPI"]
    API --> W["后台导入与解析"]
    W --> F["文件存储：原件与 Markdown"]
    W -->|分块与向量| Q[(Qdrant)]
    API -->|版本、任务与会话| S[(SQLite)]
    W --> S
    API -->|问答与运行快照| A["LlamaIndex FunctionAgent"]
    A -->|搜索 / 相邻分块| Q
    A -->|目录 / 正文| F
    A -->|模型调用| M[OpenRouter]
```

1. **以文档为中心的检索。** 早期一次导入因产品 ID 未注册而失败。移除强制产品注册表（Product Registry）后，销售人员可以直接添加手册。每轮开始时，智能体获得活动文档标题清单。工具接受标题、章节路径或证据标签，分块自带文档标题、章节路径与正文，从首次命中即可辨认型号出处，省去先查产品的步骤。
2. **混合检索。** Qwen3 稠密向量用来匹配客户问法和手册术语。对于精确术语，BM25 在文档与查询两端生成重叠的中文双字组合（bigram），并将 `V13.01.00.10` 这类固件标识归一化为 `V13_01_00_10`。Qdrant 用倒数排名融合（RRF）合并稠密与稀疏两路结果。[查询实现](./backend/retrieval/search.py)
3. **智能体按需检索。** 查单项规格可用 `search`。适用条件延续到下一分块时，`expand` 可取同版本相邻段落。客户要求列全一组参数时，`outline` 和 `read_section` 按章节和原始行序读取。明确要求通读整本手册时，可用 `read_document` 分页读取。[文档工具](./backend/agent/tools.py)
4. **检索预算控制。** 早期实验中，Q9 用满 10 次工具调用后结束，用户没有收到回答。现在达到工具上限、证据达到 16,000 tokens，或下一条结果将超出证据预算时，系统关闭检索工具。一旦开始检索，系统就从 120 秒总时限中预留 24 秒，让模型在触限后仍能用本轮证据作答。后端校验最终回答的引用，缺少可核实的引文时提示证据不足。[运行流程](./backend/agent/workflow.py)
5. **版本感知检索。** 技术规格会随修订变化。每轮用快照固定物理集合、可用版本和活动版本指针。工作台按快照中的活动版本检索，历史版本可在文档查看器打开。后端从所引版本的 Markdown 还原带定位的段落，用本轮实际取得的证据逐字校验引文。[运行快照](./backend/retrieval/scope.py) · [引用校验](./backend/agent/citations.py)
6. **隔离的索引实验。** 适合规格页的分块大小可能会截断手册表格。实验室为选定版本建立独立的 Qdrant 集合，复用原件、Markdown 和 SQLite。将实验参数应用到生产时，系统在新集合中重建所有就绪及归档版本，验证通过才切换生产别名，发布失败可恢复原指向。[索引发布](./backend/ingestion/pipeline.py)

## 评估与优化

首轮用 `deepseek/deepseek-v4.1-flash-1017` 比较三种方法。两组索引的三份 DJI 网页原件和 Markdown 正文逐一相同，两种 Agent 的预算相同。Fixed Top-5 复用 Document-centric 索引，每题执行一次固定混合检索和一次禁用工具的模型调用。随后用 `z-ai/glm-5.3-flash` 复测改进后的 Document-centric Agent，沿用相同文档版本和十道原题。Q1–Q9 每题新开会话，Q10 在同一会话中连续问两次，仅对 Agent 测试。[实验语料](./eval/corpus.toml) · [首轮对照](./docs/STATUS.md#phase-4d-step-7-measured-comparison-2026-12-11) · [GLM 复测](./docs/STATUS.md#document-centric-glm-retest-2026-12-16)

| 题组 | 方法 | 交付回答轮数 | 工具调用 | 模型调用 | 输入 / 输出 tokens | 已知成本（美元） | 总耗时 / 中位耗时（秒） |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Q1–Q9 | Fixed Top-5 · DeepSeek | 9/9 | 0 | 9 | 7,790 / 3,046 | 0.00186988 | 22.49 / 2.74 |
| Q1–Q9 | Original Agent · DeepSeek | 6/9 | 35 | 31 | 156,689 / 5,705 | 0.01494455 | 73.39 / 7.43 |
| Q1–Q9 | Document-centric · DeepSeek | 8/9 | 20 | 20 | 43,435 / 4,088 | 0.00417250 | 34.45 / 3.23 |
| Q1–Q9 | Document-centric · GLM | 9/9 | 7 | 15 | 25,206 / 3,447 | 0.00404591 | 52.12 / 5.48 |
| Q10 | Original Agent · DeepSeek | 2/2 | 9 | 8 | 34,880 / 1,472 | 0.00313024 | 18.00 / 9.00 |
| Q10 | Document-centric · DeepSeek | 2/2 | 2 | 4 | 7,359 / 450 | 0.00047764 | 6.21 / 3.10 |
| Q10 | Document-centric · GLM | 2/2 | 2 | 4 | 7,061 / 361 | 0.00041061 | 10.22 / 5.11 |

**首轮对照。** 在 Q1–Q9 上，Document-centric 比 Original 少调用模型 11 次、少调用工具 15 次，已记录的输入 tokens 减少 72.3%，已知成本降低 72.1%。对要求列全图传参数的 Q5，两种 Agent 都读到了八组参数，Fixed Top-5 漏掉了距离和下载速率。表中计入失败轮次，耗时包含 HTTP 请求到读取运行记录的全过程。Original 在 Q1 缺少一次用量及费用回执。

**GLM 复测。** 十题共 11 轮，全部返回回答。Q6 按提问语言用英文作答。Q9「你知道什么」直接根据文档清单列出三份资料，调用模型一次、检索工具零次，全程 3.33 秒。与首轮 Document-centric 的 11 轮相比，工具调用从 22 次降至 9 次，模型调用从 24 次降至 19 次，费用降低 4.2%，总耗时从 40.66 秒增至 62.33 秒。

**人工复核。** 项目作者逐轮查看了本次 GLM 的 11 个回答，均认为正确。另有 14 条引用通过程序校验，引文均可在对应版本的 Markdown 中逐字找到。表中「交付回答」按有回复的轮次计数。每个场景只测一次，两次 Document-centric 测试的模型和代码版本都发生了变化，因此这些观察仅适用于本组样本。

| 工程验证 | 实测结果 |
| --- | --- |
| 含大量图片的 PDF | 八页快速入门指南含 53 张 Base64 编码图片，最初生成 **1,891 个分块**。在分词前剔除图片编码，保留文字、图注和来源位置后，降至 **48 个分块**。全部 48 条引用均通过原 Markdown 校验，其中 10 个表格分块分别记录表头和数据行的位置。重建前后 PDF 与原 Markdown 的哈希均一致。[图片索引审计](./docs/STATUS.md#document-centric-image-indexing-2026-12-12) |
| 稀疏检索与索引恢复 | 重新打开含六个版本的旧 BM25 测试库时，系统触发隔离重建。「充电」恢复命中，精确固件版本查询只返回目标文件。六份原件和六份 Markdown 的哈希全部一致。[重建记录](./docs/STATUS.md#phase-2-final-acceptance-matrix) |
| 版本隔离与索引发布 | 人为注入 v3 导入故障后，v2 仍是活动版本且可查询。引用测试覆盖了从错误版本查找分块的情况。单独的发布失败测试验证了别名回滚和重试。[版本验证](./docs/STATUS.md#phase-2-final-acceptance-matrix) · [引用验证](./docs/STATUS.md#document-centric-workspace-interface-and-citation-storage-2026-12-12) · [发布验证](./docs/STATUS.md#phase-5-step-3-2026-12-10) |
| 触及工具上限后作答 | 十题复测的所有轮次都在预算内结束。单独回放「Matrice 400 物品清单」时，GLM 用满十次工具调用，随后用预留的最终调用生成回答。全程 40.6 秒，四条引用通过校验，回答指出哪些装箱信息需要查看插图。[回放记录](./docs/STATUS.md#phase-5d-live-replay-and-illustration-handling-2026-12-12) |

<details>
<summary>查看 Matrice 400 图传距离查询的真实检索结果</summary>

对同一版本的浏览器实测中，三种模式均将图传段落排在第一。从语义切换到关键词检索并重新提交后，第二、三名交换了位置。

![检索实验室限定 Matrice 400 规格版本，混合检索将图传段落排在第一](./docs/images/retrieval-lab.zh-CN.png)

</details>

## 快速启动

准备 Python 3.12.16、uv 0.13.8、Node.js 22.14.0、pnpm 10.6.4 和带 Compose 的 Docker。在仓库根目录安装依赖并启动 Qdrant。

```sh
uv sync --locked
pnpm --dir frontend install --frozen-lockfile
test -f .env || cp .env.example .env
docker compose up -d qdrant
```

要使用对话，在根目录的 `.env` 中填写 `OPENROUTER_API_KEY` 和支持工具调用的 `MODEL_NAME`。留空也可使用导入、阅读和检索。分别在两个终端从仓库根目录启动 API 和前端。

```sh
uv run --locked uvicorn backend.main:app --reload
```

```sh
pnpm --dir frontend dev
```

打开[售前工作台](http://127.0.0.1:3000/workspace)，自行添加工业产品手册或规格页网址。首次索引会下载约 1.2 GB 的嵌入模型。本地测试实例的启动与恢复见[本机运行指南](./docs/local-workspace.md)。

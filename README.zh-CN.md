# Knowledge Workspace

[English](./README.en.md) · [项目首页](./README.md) · [开发验证记录](./docs/STATUS.md)

## 项目概览

Knowledge Workspace 是面向技术文档的单用户检索增强生成（RAG）应用。来源、阅读器和对话并排展示，方便读者回到支撑回答的文档版本核对原文。下图是 Matrice 400 的装箱清单。Copilot 可以引用文字中的发货说明。物品名称和数量只能从插图辨认时，读者可以直接查看旁边的 PDF 原页。

![Matrice 400 资料库，装箱清单的 PDF 原页与询问箱内物品的对话并排展示](./docs/images/workspace.png)

## 核心功能

- **带版本的来源管理。** 支持 PDF、DOCX、PPTX、XLSX、Markdown、TXT，以及静态网页或 PDF 链接。可以查看导入进度、识别重复内容，并在更新时保留历史版本。
- **文档阅读与问答。** 同一份资料可以查看 PDF 原页、Markdown 目录和索引分块。打开引用即可看到完整段落、章节路径和版本。工作区支持恢复会话、逐轮选择模型、查看工具调用记录，以及切换中英文界面。
- **检索实验室。** 可预览分块，为选定版本构建实验索引，并按排名、耗时和上下文 token 数比较关键词、语义与混合检索。每个实验在同一 Qdrant 服务里使用独立集合，复用原件、Markdown 和 SQLite 数据库。主页继续使用活动生产索引。

下图的引用把数值与测试条件保存在同一段落。`matrice-400/specs · v1` 给出的图传距离是在无干扰、无遮挡条件下测得的，FCC 为 40 公里，CE/SRRC/MIC 为 20 公里。

<img src="./docs/images/citation.png" width="540" alt="Matrice 400 规格引用卡，显示文档版本、图传章节、测试条件及不同标准下的距离">

## 架构与设计决策

Next.js 和 React 通过 REST 调用 FastAPI，CopilotKit 通过 AG-UI 接收智能体事件流。后台任务保存原件并生成作为原文依据的 Markdown。PDF 和 Office 文件由 Docling 解析，扫描 PDF 可用 RapidOCR 识别文字。SQLite 记录文档、版本、任务、会话和运行轨迹，Qdrant 存储可重建的分块索引。LlamaIndex FunctionAgent 通过 OpenRouter 调用生成模型。[技术栈](./TECH_STACK.md)

1. **以文档为中心的检索。** 早期方案依赖产品注册表（Product Registry），回答前常要先查产品、再查文档。一次导入因产品 ID 尚未注册而失败，注册后才成功。现在每轮开始时直接给模型活动文档的标题清单，五个工具接受可读标题、章节路径或证据标签。索引分块自带文档标题、章节路径和正文，首次检索就能辨认来源。对照实验中，询问资料库有哪些文件时，模型无需调用工具就列出了全部三份文档。
2. **混合检索。** Qwen3 稠密向量按语义查找不同措辞或语言表达的内容。最初的 BM25 测试漏掉了「充电」，查询 `V13.01.00.10` 时还命中了相近固件版本。现在，稀疏编码器对文档和查询使用相同规则，将连续汉字切成重叠的双字组合（bigram），并将该固件标识归一化为 `V13_01_00_10`。混合模式用 Qdrant 的倒数排名融合（RRF）合并稠密与稀疏两路结果。实验室也可以单独运行其中一路。[查询实现](./backend/retrieval/search.py)
3. **智能体按需检索。** 查一个规格值通常只需搜索分块。要列全一组参数，智能体可以从命中结果或 `outline` 取得章节路径，再用 `read_section` 按原文顺序读取。命中段落在中途截断时，`expand` 按证据标签取同一版本的相邻分块。用户明确要求通读文档时，可用 `read_document` 分页读取。[文档工具](./backend/agent/tools.py)
4. **检索预算控制。** 早期运行已有证据，却可能在作答前耗尽预算。现在，执行满 10 次工具调用、已接纳证据达到 16,000 tokens，或下一条结果将超出该上限时，都会停止检索。开始检索后，120 秒总时限中的最后 24 秒留给作答。触限时，模型用已接纳的证据进行一次禁用工具的生成。无法给出可验证回答时，应用会说明证据不足。[运行流程](./backend/agent/workflow.py)
5. **版本感知检索。** 每轮开始时，快照固定物理索引集合、可用文档版本和各文档的活动版本。主页按快照中的活动版本检索。后端从该版本的 Markdown 还原带来源定位的段落，再用本轮证据逐字校验引文。通过校验的引用会保留版本和可用的原文位置。将实验参数应用到生产时，系统在独立集合中为所有就绪及归档版本重建索引，验证通过后才切换生产别名。发布失败时可恢复原指向。[运行快照](./backend/retrieval/scope.py) · [引用校验](./backend/agent/citations.py) · [索引发布](./backend/ingestion/pipeline.py)

## 评估与优化

2026 年 12 月 11 日的对照实验使用三份 DJI 官方网页，两组索引的源文件字节和 Markdown 正文逐一相同。Fixed Top-5 复用 Document-centric 索引，每题执行一次固定混合检索，再调用一次禁用工具的模型。两种 Agent 都使用 `deepseek/deepseek-v4.1-flash-1017` 和相同预算。Q1–Q9 每题新开会话，Q10 只比较两种 Agent 在同一会话中的两轮追问。[实验语料](./eval/corpus.toml) · [测量记录与逐题结果](./docs/STATUS.md#phase-4d-step-7-measured-comparison-2026-12-11)

| 题组 | 方法 | 交付回答轮数 | 工具调用 | 模型调用 | 输入 / 输出 tokens | 已知成本（美元） | 总耗时 / 中位耗时（秒） |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Q1–Q9 | Fixed Top-5 | 9/9 | 0 | 9 | 7,790 / 3,046 | 0.00186988 | 22.49 / 2.74 |
| Q1–Q9 | Original Agent | 6/9 | 35 | 31 | 156,689 / 5,705 | 0.01494455 | 73.39 / 7.43 |
| Q1–Q9 | Document-centric Agent | 8/9 | 20 | 20 | 43,435 / 4,088 | 0.00417250 | 34.45 / 3.23 |
| Q10 | Original Agent | 2/2 | 9 | 8 | 34,880 / 1,472 | 0.00313024 | 18.00 / 9.00 |
| Q10 | Document-centric Agent | 2/2 | 2 | 4 | 7,359 / 450 | 0.00047764 | 6.21 / 3.10 |

在 Q1–Q9 上，Document-centric Agent 比 Original Agent 少调用模型 11 次、少调用工具 15 次，已记录的输入 tokens 减少 72.3%，已知成本降低 72.1%，总耗时从 73.39 秒降至 34.45 秒。汇总包含失败轮次。耗时包括 HTTP 请求、响应处理和读取运行记录。Original Agent 在这组的 31 次模型调用中有 30 次返回了用量和费用，其余各组的记录完整。

**如何解读。** 「交付回答」只统计该轮是否返回了回答。要求列出完整图传章节时，Fixed Top-5 返回了部分内容，两种 Agent 都读取了章节并列全八组参数。Document-centric Agent 也曾用中文回答英文问题，并在 Q9 触及工具上限。每个适用场景只运行一次，当时尚无正式的逐题评分，而且产品处理、提示词、工具和分块输入同时改变。这组样本无法给出准确率、普遍的提速幅度或某项改动的独立贡献。

| 工程验证 | 实测结果 |
| --- | --- |
| 含大量图片的 PDF | 八页快速入门指南含 53 张 Base64 编码图片，最初生成 **1,891 个分块**。在分词前剔除图片编码，保留文字、图注和来源位置后，降至 **48 个分块**。全部 48 条引用均通过原 Markdown 校验，其中 10 个表格分块分别记录表头和数据行的位置。重建前后 PDF 与原 Markdown 的哈希均一致。[图片索引审计](./docs/STATUS.md#document-centric-image-indexing-2026-12-12) |
| 稀疏检索与索引恢复 | 重新打开含六个版本的旧 BM25 测试库时，系统触发隔离重建。「充电」恢复命中，精确固件版本查询只返回目标文件。六份原件和六份 Markdown 的哈希全部一致。另一次人为注入的发布失败验证了别名回滚和重试。[重建记录](./docs/STATUS.md#phase-2-final-acceptance-matrix) · [发布验证](./docs/STATUS.md#phase-5-step-3-2026-12-10) |
| 触及工具上限后作答 | 在之后的一次实机回放中，GLM 用满十次工具调用，随后利用预留的最终调用，在 40.6 秒内返回了带四条已验证引用的回答，并指出哪些装箱信息需要查看插图。这次回放单独记录，不计入上方对照数据。[回放记录](./docs/STATUS.md#phase-5d-live-replay-and-illustration-handling-2026-12-12) |

<details>
<summary>查看 Matrice 400 图传距离查询的真实检索结果</summary>

对同一版本的浏览器实测中，三种模式均将图传段落排在第一。从语义切换到关键词检索并重新提交后，第二、三名交换了位置。

![检索实验室限定 Matrice 400 规格版本，混合检索将图传段落排在第一](./docs/images/retrieval-lab.png)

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

打开[工作区](http://127.0.0.1:3000/workspace)并导入一份文档。首次索引会下载约 1.2 GB 的嵌入模型。已有 Matrice 400 资料库的启动和恢复步骤见[本机运行指南](./docs/local-workspace.md)。

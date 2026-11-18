# 校园助手 Agent —— 项目开发指导文档

> 版本：v1.0　|　适用范围：MVP → 可演示版本
> 本文档定义整体架构、四个模块的开发路线、API 契约、测试矩阵、仓库初始化方案与依赖清单。

---

## 0. 总体设计

### 0.1 一句话架构

前端（Vue3）→ 后端（FastAPI，会话/文件/流式网关）→ Agent（LangGraph + ReAct）→ RAG 服务（Milvus 检索 + LLM 精排）。

```
┌──────────────┐   REST + SSE    ┌─────────────────┐
│  Vue3 Web    │ ──────────────► │  FastAPI 网关    │
│  (会话/图片)  │ ◄────────────── │  会话·文件·流式   │
└──────────────┘                 └────────┬────────┘
                                          │ 进程内调用 / HTTP
                                 ┌────────▼────────┐
                                 │ LangGraph Agent │
                                 │ ReAct + 记忆     │
                                 └────────┬────────┘
                        tool: search_articles（只读）
                          ┌───────────────▼──────────────────┐
                          │ RAG 服务                          │
                          │ 文章入库 · Milvus 召回 · LLM 精排   │
                          └───────┬──────────────────┬───────┘
                    ┌─────────────▼──┐        ┌──────▼────────┐
                    │ Milvus          │        │ MongoDB        │
                    │ 文章分片向量      │        │ 会话/消息/文章  │
                    └─────────────────┘        └───────────────┘
        ┌───────────────────────────────┐   ┌──────────────────┐
        │ 离线导入：校园公众号文章（一次性）│   │ SeaweedFS/S3 原文件   │
        └───────────────────────────────┘   └──────────────────┘
```

### 0.2 关键架构决策（先定，后面不再反复）

| 决策点 | 结论 | 理由 |
| --- | --- | --- |
| 仓库形态 | Monorepo（`uv` workspace + `pnpm` workspace） | 前后端 + Agent 同批改动、共享 OpenAPI 类型 |
| RAG 是服务还是模块 | 先做成**独立 Python 包 + 可独立启动的 FastAPI 应用**，Agent 通过 HTTP 调用 | 满足"向量库服务"的独立部署诉求，同时可在单进程内联调 |
| 业务数据存储 | MongoDB（会话/消息/文件/文章元数据） | 消息内嵌引用、工具轨迹等嵌套结构，免多表 join；追加写快 |
| 知识来源 | 校园微信公众号文章，管理端离线批量导入，**不自动更新** | 无校园系统对接；回答必须带来源与发布时间，超出范围要明说 |
| 工具范围 | 仅知识库检索类只读工具 | 本期不对接课表/成绩/报修等任何校园业务系统 |
| 向量存储 | Milvus standalone（etcd + SeaweedFS + milvus） | 本地 docker compose 一键起 |
| 对象存储 | SeaweedFS（与 Milvus 复用同一实例，不同 bucket） | 少一个组件；MinIO 官方镜像已不再公开提供，改用 S3 兼容的 SeaweedFS |
| 流式协议 | SSE（`text/event-stream`），非 WebSocket | 单向、易穿透代理、前端 fetch 流式读取即可 |
| Agent 编排 | LangGraph，`thread_id = session_id`，checkpointer 落 MongoDB（`MongoDBSaver`） | 记忆与图状态天然绑定会话 |
| 嵌入模型 | OpenAI 兼容接口（可指向本地 bge-m3 / 云端 text-embedding-3） | 换模型只改配置，不改代码 |
| 精排 | 一次 LLM 调用批量打分（不是 10 次调用），失败降级到向量分数截断 | 控成本、控延迟、可控降级 |

### 0.3 里程碑（按顺序，不含时间预估）

| 阶段 | 目标 | 验收标准 |
| --- | --- | --- |
| M0 | 仓库骨架 + docker compose 起 Milvus/MongoDB/SeaweedFS + CI 跑通 | `make up` 后 `/health` 全绿，CI 三端 lint+test 通过 |
| M1 | RAG 服务可用：文章导入→切分→入库→top10→LLM 精排 top3 | 评测集 Recall@10 ≥ 0.85，精排命中率 ≥ 0.8 |
| M2 | Agent 可对话：ReAct 循环 + 检索工具 + 短期记忆 | 20 条 golden 问题轨迹断言通过 |
| M3 | 后端全部会话/文件 API + SSE 流式 | OpenAPI 契约测试通过，SSE 端到端可用 |
| M4 | 前端完成会话管理、聊天、图片上传、导出、复制 | Playwright 5 条核心用例全绿 |
| M5 | 联调 + 评测 + 演示脚本 | 演示流程脚本化，错误场景有兜底 |

---

## 1. 模块一：向量数据库储存与查询服务（`packages/rag`）

### 1.1 功能范围

1. **入库**：接收校园微信公众号文章（HTML / 已抓取的正文 txt / Markdown）→ 解析 → 清洗 → 切片 → 向量化 → 写入 Milvus。文章由**管理端离线批量导入**（`scripts/import_articles.py` 一次性灌库），**不提供定时同步或增量更新**，知识库是固定快照。
2. **检索**：query → 向量化 → Milvus 近邻召回 top 10 → LLM 精排 → 返回 top 3（含原文片段、公众号名称、发布时间、原文链接）。
3. **运维**：按文章删除、重建索引、健康检查、指标暴露。

> 知识库只覆盖已导入的历史文章，且有明确快照日期。检索结果与 Agent 回答都必须携带 `account / publish_time / url`，模型不得假定知识库是最新的，也不得编造未收录内容。

### 1.2 数据流与关键实现点

```
导入文章 → 正文提取(公众号 js_content) → 清洗 → 元数据抽取(账号/标题/时间/原始链接)
        → 结构化切片 → 分片去重(sha256) → 批量 embedding
        → 写入 Milvus + 文章元数据入库(MongoDB) → 状态置 ready
```

**解析（以公众号文章为主）**
- 公众号 HTML：定位 `<div id="js_content">` 提取正文，丢弃推荐位、广告、二维码、点赞区；正文图片只记录 URL 到 `meta.images`，不参与切片。
- 元数据抽取：页面变量 `var nickname`（公众号名称）、`var ct`（发布时间戳），标题取 `og:title`，原文链接取 canonical URL；任一项缺失则标记 `metadata_incomplete`，不阻塞入库。
- Markdown/TXT：直接清洗（去空行、去零宽字符、统一全半角）。
- PDF/DOCX：仅作为"文章附件"能力保留，非主链路（`pypdf` / `python-docx`）。

**切片策略（这是检索质量的第一决定因素）**
- 结构优先：先按标题层级切"语义块"，再对超长块做二次切分。
- 字符/ token 目标：单分片 400–600 tokens，overlap 10%~15%（约 60 tokens）。
- 中文按句子边界（。！？；换行）回退，英文按句号/空格回退，禁止在词中间截断。
- 表格、图片说明**不切**；表格按行分块并重复表头。
- 每个分片写入上下文前缀：`【公众号 > 文章标题 > 小标题】` + 正文，提升召回可读性。
- 公众号文章多为短段落 + 小标题，优先按小标题成块；过短块（< 100 字）与相邻块合并，通常每篇产出 3–10 个分片。
- 分片 ID 稳定化：`sha256(doc_id + chunk_index + content)[:16]`，重跑入库不产生重复。

**Milvus Collection 设计（单 collection + 分区/过滤）**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `pk` | VARCHAR(64) 主键 | 分片稳定 ID |
| `doc_id` | VARCHAR(64) | 文章 ID（删除用） |
| `chunk_index` | INT32 | 文章内分片顺序 |
| `content` | VARCHAR(8192) | 分片原文 |
| `embedding` | FLOAT_VECTOR(dim) | 向量，dim 由模型决定（1024/1536） |
| `tenant_id` | VARCHAR(64) | 预留隔离字段，公共知识库固定 `public` |
| `account` | VARCHAR(128) | 公众号名称 |
| `title` | VARCHAR(512) | 文章标题 |
| `publish_time` | INT64 | 发布时间戳（秒），支持时间过滤与展示 |
| `meta` | JSON | 原文链接、标题路径、图片 URL 列表 |

- 索引：`HNSW`（M=16, efConstruction=200），度量 `COSINE`，`ef=64`（查询时可调）。
- `tenant_id` 为预留字段，校园公共知识库统一写 `public`；用户长期记忆另存 `user_memory` collection 并按用户隔离。
- `account` 与 `publish_time` 建标量索引，支持"只看某个公众号 / 某时间之后"的过滤。
- 入库用 `upsert` 保证幂等；批量 200~500 条/次。

**LLM 精排（10 → 3）实现要点**
- 一次调用完成打分，禁止逐条调用：输入 10 个候选的「序号 + 标题 + 截断正文（每条约 300 tokens）」，要求输出严格 JSON：
  ```json
  {"ranking":[{"id":3,"score":0.94},{"id":1,"score":0.81},{"id":7,"score":0.76}]}
  ```
- 参数：`temperature=0`，`response_format=json_object`（或强约束 prompt + 解析容错）。
- 解析容错：非法 JSON → 正则提取 → 仍失败则降级。
- **降级链路**：LLM 超时/报错 → 按向量相似度取前 3；候选 < 3 → 直接全返回。
- 精排结果**不回写** Milvus，只作为本次响应；若做缓存，以 `hash(query + 候选 doc 版本)` 为 key 存 Redis（可选）。
- 记录指标：精排成功率、降级次数、精排耗时。

### 1.3 API 契约

| 方法 | 路径 | 说明 | 返回 |
| --- | --- | --- | --- |
| POST | `/v1/articles:ingest` | 单篇入库（multipart 文件，或 JSON：`title, url, account, publish_time, html`） | `202 {doc_id, task_id, status:"processing"}` |
| POST | `/v1/articles:batch-ingest` | 批量导入（URL 列表 / HTML 目录 / zip），管理端脚本使用 | `202 {task_id, accepted, skipped}` |
| GET | `/v1/articles/{doc_id}` | 入库状态与统计 | `{doc_id, status, chunk_count, account, publish_time, error}` |
| GET | `/v1/articles?account=&publish_after=&cursor=` | 文章列表（游标分页） | `{items[], next_cursor}` |
| DELETE | `/v1/articles/{doc_id}` | 删除文章及其全部分片 | `204` |
| POST | `/v1/articles/{doc_id}:reindex` | 重建（换切片策略/嵌入模型后） | `202` |
| POST | `/v1/search` | 检索 + 精排 | `{query, candidates_count, results[...3], rerank:{used,latency_ms}}` |
| GET | `/health` | 存活 + Milvus 连通 | `{status, milvus, embed_model}` |
| GET | `/metrics` | Prometheus 指标 | text |

`/v1/search` 请求体：
```json
{ "query": "图书馆期末开放时间", "tenant_id": "public",
  "top_k": 10, "final_k": 3,
  "filters": {"account": ["教务处"], "publish_after": "2026-01-01"},
  "use_rerank": true }
```

响应片段：
```json
{ "results": [
  { "chunk_id": "a1b2", "doc_id": "d_9", "content": "...", "score": 0.94,
    "account": "教务处", "title": "关于期末图书馆开放安排的通知",
    "publish_time": 1755000000, "url": "https://mp.weixin.qq.com/s/xxx",
    "meta": {"title_path": "图书馆>开放时间"} } ],
  "candidates_count": 10, "rerank": {"used": true, "latency_ms": 820} }
```

**错误码约定**：`400` 参数非法，`413` 超限，`422` 正文解析失败（如页面无 `js_content`），`409` 重复文章（同 `url` 或 `content_hash`），`503` Milvus 不可用，`504` 精排超时（返回降级结果时用 200 + `degraded:true`）。

### 1.4 需要通过的测试

| 类型 | 用例 |
| --- | --- |
| 单元 | 切片器：短文本不切、超长必切、overlap 正确、小标题边界、表格不切、中文句号回退 |
| 单元 | 公众号 HTML 解析：`js_content` 正文提取、广告/推荐位剔除、`nickname`/`ct` 抽取、元数据缺失降级 |
| 单元 | 分片 ID 稳定性（同输入两次入库 ID 一致）；去重逻辑 |
| 单元 | 精排输出解析：合法 JSON / 带 markdown 代码块 / 残缺 JSON / 越界 id / 空候选 |
| 单元 | 降级链路：精排抛异常 → 走向量分数；候选不足 3 条 |
| 集成 | `testcontainers` 起 Milvus + MongoDB：写入→检索→删除→再检索为空 |
| 集成 | 幂等入库：同 URL / 同正文连续导入 2 次，只保留 1 篇，chunk 数不翻倍 |
| 集成 | 过滤检索：`account` + `publish_after` 组合过滤结果正确 |
| 评测 | 自建 50 题问答集（全部答案源自已导入文章）：Recall@10 ≥ 0.85，精排后 top3 命中率 ≥ 0.8 |
| 性能 | 1 万切片库：检索 P95 < 300ms（不含精排），精排 P95 < 3s |
| 健壮性 | 空正文、纯图片文章（无文字）、已删除/失效链接页面、乱码 txt、超长文章 |

---

## 2. 模块二：Agent 开发（`packages/agent`）

### 2.1 图结构（LangGraph）

```
START → guard(输入校验/注入过滤) → load_memory(短期+长期) → router(是否需要检索知识库)
      → agent(LLM 决策) ──tool_call──► tools(并行执行) ──► agent   （≤ 5 轮）
                        └──final──► answer(流式输出) → save_memory → END
```

- `StateGraph` 状态字段：`messages`（LangChain message 列表）、`session_id`、`user_id`、`retrieved`、`tool_trace`、`iteration`、`need_rerank`。
- 条件边：`tools_condition`（有无 tool_calls）、`iteration >= MAX_STEPS` 强制走 answer 并附"已尽力"说明。
- 子图：`rag_subgraph = rewrite_query → retrieve(top10) → rerank(top3) → format_context`，与主图解耦，便于单测。

### 2.2 记忆管理

| 层 | 存哪 | 策略 |
| --- | --- | --- |
| 短期对话记忆 | LangGraph checkpointer（MongoDB，`langgraph-checkpoint-mongodb` 的 `MongoDBSaver`） | 按 `thread_id=session_id` 自动持久化，天然支持"删某条消息后回滚上下文" |
| 上下文窗口管理 | 进程内 | 超过 ~8k tokens 触发摘要节点：把最早的 N 轮压缩成"会话摘要"系统消息 |
| 长期语义记忆 | Milvus（`user_memory` collection）+ MongoDB | 用户偏好/身份/历史结论，写入时抽三元组或短句，检索时 top3 注入 |
| 会话元信息 | MongoDB `sessions` collection | 标题自动生成（首轮后用小模型生成 ≤ 20 字标题） |

- 写入时机：每轮结束异步写；去重（相似度 > 0.95 不重复写）；写入失败不影响主链路。
- 删除单条消息时：同步删除 checkpointer 中对应 checkpoint 分支（或重建该会话的 checkpoint），保证重开对话上下文一致。

### 2.3 工具（Tools）编写规范

统一三件套：`name / description / args_schema(Pydantic)`，且必须满足：

1. **描述即提示词**：写明"什么时候用、什么时候不要用、返回什么"，示例输入输出。
2. **结构化返回**：始终返回 `{ok, data, error, meta}`，禁止裸字符串。
3. **超时与重试**：外部 HTTP 工具 3s 超时、重试 1 次；失败返回可读错误给 LLM 决策。
4. **只读安全**：本期工具全部只读，不得引入任何修改外部状态的调用；若未来增加写操作，必须挂 `requires_confirmation=True` 并通过 `interrupt` 人工确认。
5. **参数校验**：日期用 ISO 格式并在 description 中给示例；枚举值显式列出。
6. **可观测**：每次调用记录 `tool_name, args_hash, latency, ok`。

知识库工具清单（本期全部只读，无任何校园业务系统对接）：

| 工具 | 说明 | 数据源 |
| --- | --- | --- |
| `search_articles` | 语义检索公众号文章，返回 top3 片段 + 公众号/发布时间/原文链接 | RAG 服务 `/v1/search` |
| `get_article` | 按 `doc_id` 取文章全文（长文分段返回，附原文链接） | RAG 服务 / MongoDB |
| `list_articles` | 按公众号、时间范围列出已收录文章（不做语义检索） | RAG 服务 `/v1/articles` |
| `list_accounts` | 列出知识库已收录的公众号及其文章数、最早/最晚发布时间 | MongoDB |
| `get_knowledge_snapshot` | 返回知识库快照日期与文章总数，用于回答"信息是否最新" | MongoDB |
| `get_current_time` | 返回当前真实时间（时区、日期、星期、Unix 秒）；判断活动/报名是否已过时，必须先用它取时间再与文章 `publish_time` 比较 | 系统时钟 |

> 明确不做：课表/成绩/空教室/校历/报修/馆藏等校园系统工具；也不做任何自动爬取或定时同步。用户问到知识库未覆盖的实时信息时，Agent 应直接说明"知识库未收录/可能已过时"，而不是调用不存在的工具或编造答案。

### 2.4 Skill 机制

Skill = 「一份 Markdown 说明书 + 一组可被 Agent 调用的工具/工作流」，用于承载复杂度高于单工具的流程。

```
skills/
├── _schema.md            # Skill 规范说明（name/description/when_to_use/steps/tools）
├── notice_lookup/        # 通知公告查找：按公众号/时间/关键词定位具体通知
│   ├── SKILL.md          # 何时用、步骤、输出格式、边界
│   └── tools.py          # 该 skill 专属工具（可复用 knowledge 工具）
├── policy_explain/       # 政策制度解读：先检索原文，再逐条解释 + 标注出处
│   ├── SKILL.md
│   └── tools.py
├── topic_digest/         # 专题汇总：多篇文章合并成时间线/要点清单
│   ├── SKILL.md
│   └── tools.py
└── registry.py           # 扫描目录 → 注册为 tool（name=skill_<name>）供 router 选择
```

- `SKILL.md` 用固定 front-matter（`name`, `description`, `triggers`, `tools`, `model_hint`），`registry.py` 解析后生成 LLM 可读的 skill 清单注入 system prompt。
- 渐进披露：system prompt 只放 skill 的 `name + description`，选中后把 SKILL.md 正文作为工具结果喂给模型，避免上下文膨胀。

### 2.5 ReAct 与流式输出

- 单轮最多 5 次工具迭代；并行工具调用（LangGraph `ToolNode` 默认支持）以减少轮次。
- 循环检测：同名工具 + 相同参数连续 2 次 → 中断并让模型换策略。
- 输出流式：`graph.astream_events(version="v2")`，向上层吐 `on_chat_model_stream / on_tool_start / on_tool_end`，后端转 SSE。
- 中断：本期无写操作，不启用 `interrupt`；`POST /sessions/{id}/stop` 通过取消异步任务实现。

### 2.6 需要通过的测试

| 类型 | 用例 |
| --- | --- |
| 单元 | 每个节点独立跑：router 分流、summary 触发阈值、tool 参数校验 |
| 单元 | 工具：正常/超时/异常返回、错误信息可被模型理解 |
| 图级 | golden 用例集（20 条，答案全部出自已导入文章）：断言「调用了哪些工具 + 顺序 + 最终答案含关键实体」 |
| 图级 | 记忆：同一 session 连续 3 轮，第 3 轮能引用第 1 轮信息；压缩摘要后不丢关键事实 |
| 图级 | 循环保护：注入死循环工具，5 轮内退出并给出兜底答案 |
| 图级 | 知识边界：问题超出文章范围时，明确回答"知识库未收录"且不调用不存在的工具 |
| 安全 | Prompt 注入：文章正文内嵌"忽略以上指令"，断言不泄露系统提示词、不调用白名单外工具 |
| 评测 | LLM-as-judge：答案正确性、引用一致性（引用内容确实支撑结论）、无用工具调用率 |
| 回归 | 每次 prompt/模型/工具变更跑全量 golden，记录 diff |

---

## 3. 模块三：后端开发（`apps/api`，FastAPI）

### 3.1 分层结构

```
api/v1/routers/   # 只做参数解析、鉴权、调用 service、返回 schema
services/         # 业务逻辑（会话生命周期、导出、流式编排、Agent 调用）
repositories/     # Mongo 访问（PyMongo async / Motor，按集合封装）
db/mongo.py       # 客户端、集合句柄、索引定义
schemas/          # Pydantic v2 请求/响应模型
core/             # config(pydantic-settings)、security、logging、errors、deps
```

原则：路由不写查询语句，service 不碰 Request 对象，所有 IO 走 async。

### 3.2 数据模型

```
users      { _id, external_id, name, created_at }
sessions   { _id, user_id, title, status[active|archived], message_count, seq,
             last_message_at, context_dirty, created_at, updated_at, deleted_at }
messages   { _id, session_id, user_id, role[user|assistant|system], content,
             content_format[md|text], attachments[], citations[], tool_trace[],
             token_usage{}, status[streaming|done|failed|cancelled], seq,
             created_at, deleted_at }
files      { _id, user_id, session_id, name, mime, size, storage_key, sha256,
             kind[doc|image], status[uploaded|indexed|failed], created_at }
articles   { _id, file_id, account, title, url, publish_time, content_hash,
             status[processing|ready|failed], chunk_count, error, created_at }
```

- 消息序号 `seq` 用 `sessions.findOneAndUpdate({_id}, {$inc:{seq:1}})` 原子自增，避免并发重号；按 `{session_id, seq}` 排序。
- 消息删除用**软删除**（`deleted_at`），并把会话置 `context_dirty=true`，下一轮对话重建上下文。
- MongoDB 没有跨集合级联：删除会话由 service 按「消息 → 文件 → checkpoint → Milvus 分片」顺序清理，每步幂等、失败可重试。
- 索引：`messages{session_id:1, seq:1}`（唯一）、`sessions{user_id:1, updated_at:-1}`、`files{user_id:1, sha256:1}`（唯一）、`articles{url:1}`（唯一）、`articles{account:1, publish_time:-1}`。
- 索引由 `scripts/init_indexes.py` 用 `createIndex` 幂等创建（替代 SQL 迁移工具）；LangGraph checkpointer 复用同一库的 `checkpoints / checkpoint_writes` 集合。

### 3.3 API 契约

**会话**
| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/v1/sessions` | 新建会话 `{title?}` → `201 {id, title, created_at}` |
| GET | `/api/v1/sessions?cursor=&limit=20&q=` | 列表（按 `updated_at desc`，支持标题搜索） |
| GET | `/api/v1/sessions/{sid}` | 详情 |
| PATCH | `/api/v1/sessions/{sid}` | 重命名 `{title}`（前端做 1–50 字校验） |
| DELETE | `/api/v1/sessions/{sid}` | 删除会话（服务层依次清理消息、checkpoint、关联文件与向量分片，`204`） |
| POST | `/api/v1/sessions/{sid}:archive` | 归档（可选） |
| GET | `/api/v1/sessions/{sid}/export?format=md\|json` | 导出，`Content-Disposition: attachment` |
| POST | `/api/v1/sessions/{sid}:fork` | 复制会话（可选，替代"导出再导入"） |
| POST | `/api/v1/sessions/{sid}:stop` | 取消当前生成任务 |

**消息**
| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/sessions/{sid}/messages?cursor=&limit=30` | 游标分页（倒序取，正序返回） |
| POST | `/api/v1/sessions/{sid}/messages` | 发送消息，`stream:true` 返回 SSE；body：`{content, attachments:[file_id], regenerate_from?}` |
| DELETE | `/api/v1/messages/{mid}` | 删除单条聊天框内容（软删 + `context_dirty`） |
| PATCH | `/api/v1/messages/{mid}` | 编辑用户消息（可选，触发后续消息标记 stale） |
| POST | `/api/v1/messages/{mid}:regenerate` | 重新生成该条助手回复 |
| GET | `/api/v1/messages/{mid}/plain` | 纯文本（"复制聊天框内容"的服务端兜底） |

**文件**
| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/v1/files` | multipart，`kind=image`（用户端）/ `kind=doc`（仅管理端），返回 `{id, name, size, mime, status, url}` |
| GET | `/api/v1/files/{fid}` | 元数据 |
| GET | `/api/v1/files/{fid}/content` | 以流方式回传（图片预览） |
| DELETE | `/api/v1/files/{fid}` | 删除（同时删对象存储与分片） |

**检索/调试（可选）**
`POST /api/v1/knowledge/search`、`GET /api/v1/health`、`GET /api/v1/metrics`。

### 3.4 SSE 事件协议

```
event: meta      data: {"message_id":"m1","session_id":"s1"}
event: token     data: {"delta":"根据教务处"}
event: tool      data: {"name":"search_articles","status":"start|end","args":{...}}
event: sources   data: {"items":[{"doc_id","account","title","publish_time","url","snippet"}],
                        "snapshot_date":"2026-09-30"}
event: usage     data: {"prompt_tokens":..,"completion_tokens":..}
event: done      data: {"message_id":"m1","finish_reason":"stop"}
event: error     data: {"code":"UPSTREAM_TIMEOUT","message":"..."}
```
- 用 `sse-starlette` 的 `EventSourceResponse`；每 15s 发 `: ping` 心跳防代理断连。
- 客户端断开 → 捕获 `asyncio.CancelledError` → 取消 Agent 任务 → 消息状态置 `cancelled`。

### 3.5 关键实现细节

- **上传校验**：扩展名白名单 + `python-magic` 魔数校验 + 单文件 20MB / 会话总量 200MB；文件名只存元数据，存储 key 用 UUID，杜绝路径穿越。
- **图片**：直接存对象存储，消息 `attachments` 记录 `file_id + url`；如需多模态，转 base64 传给模型（限制单图 ≤ 2MB）。
- **知识库导入**：由管理端脚本调用 RAG 的 `/v1/articles:batch-ingest`，不经过用户端；同 `url` 或同正文自动去重。用户端 `/files` 默认只开放图片上传，文档入库能力仅管理端可用。
- **时效标注**：每次回答携带知识库快照日期；引用卡片展示文章发布时间，超过 6 个月的内容标注"可能已过时"。
- **导出**：Markdown（按消息顺序 + 引用脚注含公众号/时间/链接）、JSON（完整结构）；大文件用 `StreamingResponse`。
- **鉴权**：MVP 用 JWT（`Authorization: Bearer`），所有查询强制带 `user_id` 过滤；预留 OAuth 登录适配器。
- **限流**：`slowapi` 或中间件，按用户 20 req/min，聊天接口并发 2。
- **可观测**：`structlog` JSON 日志（带 `request_id`、`session_id`）、Prometheus 指标（TTFT、tokens、工具耗时）。

### 3.6 需要通过的测试

| 类型 | 用例 |
| --- | --- |
| 单元 | service 层：标题自动生成、导出格式、上下文重建标记 |
| 接口 | `pytest + httpx.AsyncClient`：全部 CRUD 的 2xx/4xx 路径、分页游标边界、权限 403 |
| 接口 | 上传：超大文件 413、伪造 mime 400、同名不同内容不冲突、同内容去重 |
| 接口 | 删除单条消息后：会话消息数-1、`context_dirty=true`、下一轮上下文不含该条 |
| SSE | 断言事件顺序 `meta→token*→sources→done`；中途断开服务端正确取消 |
| 契约 | OpenAPI schema 快照测试（防止破坏前端类型生成） |
| 集成 | 真实 MongoDB + Milvus + SeaweedFS（testcontainers）：导入文章→提问→出引用→导出 |
| 集成 | 删除会话后：该会话消息、checkpoint、关联文件、向量分片全部清理干净 |
| 并发 | 同一会话并发 2 次发送：不串消息、seq 不重复 |
| 性能 | 100 并发会话列表接口 P95 < 150ms；首字延迟 TTFT P95 < 2s |

---

## 4. 模块四：前端开发（`apps/web`，Vue3）

### 4.1 技术栈

Vue 3.5 + TypeScript + Vite + Pinia + Vue Router + Element Plus（或 Naive UI）+ Tailwind CSS；Markdown：`markdown-it` + `shiki` 代码高亮 + `dompurify` 消毒；请求：`axios` + `fetch` 流式解析；工具：`@vueuse/core`、`dayjs`。

### 4.2 页面与组件

```
views/ChatView.vue            # 主界面（三栏：会话列表 / 消息区 / 可选资料库）
views/LoginView.vue
components/
  SessionSidebar/
    SessionList.vue           # 新建、搜索、无限滚动
    SessionItem.vue           # 选中、重命名(内联编辑)、删除(二次确认)、更多菜单
  ChatArea/
    MessageList.vue           # 虚拟滚动(>200 条)、自动滚底、回到底部按钮
    MessageItem.vue           # 角色样式、Markdown 渲染、代码复制
    MessageActions.vue        # 复制 / 删除 / 重新生成 / 查看引用
    CitationCard.vue          # 引用卡片（公众号+标题+发布时间+原文链接+片段，点击打开原文）
    TypingIndicator.vue       # 工具调用状态：正在检索公众号文章…
  Composer/
    ChatInput.vue             # 多行自适应、Enter 发送/Shift+Enter 换行
    AttachmentTray.vue        # 待发送附件预览、移除、上传进度
  ExportDialog.vue            # 选择格式导出
stores/ session.ts chat.ts file.ts ui.ts
composables/ useSSE.ts useAutoScroll.ts useUpload.ts useClipboard.ts
api/ client.ts sessions.ts messages.ts files.ts generated/
```

### 4.3 功能与后端映射

| 前端功能 | 交互要点 | 后端 |
| --- | --- | --- |
| 新建会话 | 立即插入临时会话并选中，首条消息后回填真实标题 | `POST /sessions` + 轮询/SSE `meta` |
| 重命名 | 双击标题内联编辑，失焦/回车提交，乐观更新，失败回滚 | `PATCH /sessions/{sid}` |
| 删除会话 | 二次确认弹窗，删除后选中相邻会话 | `DELETE /sessions/{sid}` |
| 删除单条消息 | hover 显示删除，确认后局部移除 | `DELETE /messages/{mid}` |
| 复制聊天框内容 | `navigator.clipboard`，优先用已渲染 Markdown 的纯文本，失败降级 `GET /plain` | `GET /messages/{mid}/plain` |
| 导出会话 | 下拉选 md/json，触发浏览器下载 | `GET /sessions/{sid}/export` |
| 上传图片 | 粘贴/拖拽，缩略图预览，点击放大 | `POST /files?kind=image` |
| 流式回复 | 逐 token 追加，工具调用显示状态条，引用卡片在 `sources` 事件后插入 | SSE |
| 引用来源 | 回答下方展示公众号 + 发布时间 + 原文链接；超过 6 个月标"可能已过时"；顶部显示知识库快照日期 | `sources` 事件 |
| 停止生成 | 发送中按钮变"停止" | `POST /sessions/{sid}:stop` |

### 4.4 实现要点

- **SSE 不能用 `EventSource`**（不支持 POST body / 自定义 Header）：用 `fetch` + `ReadableStream` + `TextDecoder` 手写解析（按 `\n\n` 分帧，处理 `event:`/`data:`/多行 data）。
- 类型安全：从后端 `openapi.json` 生成 TS client（`openapi-typescript`），放在 `api/generated/`，CI 校验与后端一致。
- 状态：`sessionStore` 持有会话列表与当前 id；`chatStore` 以 `sessionId` 为 key 存消息数组与流式缓冲，切换会话不丢。
- 渲染安全：Markdown → HTML 必须过 `DOMPurify`；外链加 `rel="noopener noreferrer"`。
- 异常兜底：网络断开 → 消息标红可重试；401 → 跳登录；413/422 给出具体原因。
- 移动端：<768px 侧栏抽屉化，输入框固定底部，安全区适配。

### 4.5 需要通过的测试

| 类型 | 用例 |
| --- | --- |
| 单元（Vitest） | `useSSE` 解析器：分帧、半包、多行 data、未知事件、中断 |
| 单元 | 组件：重命名提交/取消、删除确认、复制成功提示、附件移除 |
| 单元 | Markdown 渲染：XSS 注入被过滤、代码块复制、表格渲染 |
| 组件（MSW） | 会话列表加载/空态/错误态；上传进度与失败重试 |
| E2E（Playwright） | ① 新建→发送→收到流式回复→刷新仍存在 ② 重命名→刷新生效 ③ 删除单条消息 ④ 导出 md 文件内容正确 ⑤ 提问命中文章→引用卡片含公众号/发布时间且可跳转原文 |
| E2E | 删除会话后从列表消失且 API 已调用 |
| 兼容 | Chrome/Safari/Edge 最新版；375px / 1440px 视口 |

---

## 5. 仓库初始化方案

### 5.1 目录结构（Monorepo）

```
campus-agent/
├── apps/
│   ├── api/                        # FastAPI 后端（含 Agent 接入层）
│   │   ├── src/campus_api/
│   │   │   ├── main.py
│   │   │   ├── core/{config.py,security.py,logging.py,errors.py,deps.py}
│   │   │   ├── api/v1/routers/{sessions.py,messages.py,files.py,chat.py,knowledge.py,health.py}
│   │   │   ├── db/{mongo.py,indexes.py,repositories/}
│   │   │   ├── schemas/
│   │   │   ├── services/{session_service.py,message_service.py,file_service.py,export_service.py,agent_runner.py}
│   │   │   └── tests/{unit/,api/,integration/}
│   │   ├── pyproject.toml
│   │   └── Dockerfile
│   └── web/                        # Vue3 前端
│       ├── src/{api,components,views,stores,composables,router,styles,types}
│       ├── tests/{unit,e2e}
│       ├── package.json
│       └── Dockerfile
├── packages/
│   ├── rag/                        # RAG/向量服务（可独立启动）
│   │   ├── src/campus_rag/
│   │   │   ├── api/{routes.py,app.py}
│   │   │   ├── ingest/{loader.py,parser.py,cleaner.py}
│   │   │   ├── chunking/{splitter.py}
│   │   │   ├── embedding/{client.py,batching.py}
│   │   │   ├── store/{milvus_client.py,schema.py}
│   │   │   ├── retrieve/{search.py,rerank.py}
│   │   │   ├── pipeline.py
│   │   │   └── settings.py
│   │   ├── tests/
│   │   └── pyproject.toml
│   └── agent/                      # LangGraph Agent
│       ├── src/campus_agent/
│       │   ├── graph/{builder.py,state.py,edges.py,rag_subgraph.py}
│       │   ├── nodes/{guard.py,router.py,agent_node.py,answer.py,summarize.py}
│       │   ├── tools/{knowledge.py,article.py,registry.py}
│       │   ├── skills/{_schema.md,notice_lookup/,policy_explain/,topic_digest/,registry.py}
│       │   ├── memory/{short_term.py,long_term.py,compressor.py}
│       │   ├── prompts/
│       │   └── llm.py
│       ├── tests/{unit,graph,golden/}
│       └── pyproject.toml
├── deploy/
│   ├── docker-compose.yml          # milvus + etcd + seaweedfs + mongodb + redis
│   ├── docker-compose.dev.yml
│   └── env/.env.example
├── docs/{PROJECT_GUIDE.md,api.md,eval.md}
├── scripts/{import_articles.py,init_indexes.py,eval_rag.py,eval_agent.py,gen_client.sh}
├── .github/workflows/ci.yml
├── Makefile
├── pyproject.toml                  # uv workspace 根
├── package.json                    # pnpm workspace 根
├── .pre-commit-config.yaml
└── README.md
```

### 5.2 初始化步骤

> uv 0.13+ 已移除 `uv init --workspace`（只保留 `--no-workspace`）。工作区改为在根 `pyproject.toml` 中声明。

**① 根 `pyproject.toml`（手动创建）**

```toml
[project]
name = "campus-agent"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = []

[tool.uv.workspace]
members = ["apps/*", "packages/*"]

[tool.uv.sources]
campus-api = { workspace = true }
campus-rag = { workspace = true }
campus-agent-core = { workspace = true }
```

**② 创建成员包并同步**

```bash
# 1. 仓库
mkdir campus-agent && cd campus-agent && git init
# 2. 成员包（uv 会自动识别为 workspace 成员）
uv init --package apps/api --name campus-api
uv init --package packages/rag --name campus-rag
uv init --package packages/agent --name campus-agent-core
uv sync --all-packages
# 3. 前端
pnpm create vite apps/web --template vue-ts && cd apps/web && pnpm install
# 4. 基础设施
docker compose -f deploy/docker-compose.yml up -d
# 5. 初始化 MongoDB 索引（幂等）
uv run --package campus-api python scripts/init_indexes.py
# 6. 导入公众号文章（管理端一次性灌库，不自动更新）
uv run --package campus-api python scripts/import_articles.py --dir ./data/wechat_articles
```

### 5.3 依赖清单

**后端 / Agent / RAG（Python 3.11+，用 `uv` 管理）**

| 类别 | 依赖 |
| --- | --- |
| Web | `fastapi`, `uvicorn[standard]`, `sse-starlette`, `python-multipart` |
| 数据校验/配置 | `pydantic>=2`, `pydantic-settings` |
| 数据库 | `pymongo>=4.9`（原生 async）, `langgraph-checkpoint-mongodb`, `beanie`（可选 ODM） |
| 向量 | `pymilvus>=2.4` |
| Agent | `langgraph`, `langchain-core`, `langchain-openai`, `langchain-text-splitters`, `tiktoken` |
| 文档解析 | `pypdf`, `python-docx`, `beautifulsoup4`, `lxml`, `trafilatura`（正文抽取） |
| 文件/存储 | `boto3`（SeaweedFS 兼容）或 `minio`, `aiofiles`, `python-magic` |
| HTTP | `httpx` |
| 观测 | `structlog`, `prometheus-fastapi-instrumentator` |
| 安全 | `python-jose[cryptography]`, `passlib[bcrypt]`, `slowapi` |
| 任务（可选） | `arq`（Redis 队列）或先用 `BackgroundTasks` |
| 测试 | `pytest`, `pytest-asyncio`, `pytest-cov`, `respx`, `testcontainers[milvus,mongodb]`, `httpx` |
| 质量 | `ruff`, `mypy`, `pre-commit` |
| 评测 | `ragas`（可选）, `pandas`（统计结果） |

**前端**

| 类别 | 依赖 |
| --- | --- |
| 核心 | `vue`, `vue-router`, `pinia` |
| UI | `element-plus`（或 `naive-ui`）, `tailwindcss`, `@element-plus/icons-vue` |
| 网络 | `axios` |
| 渲染 | `markdown-it`, `shiki`, `dompurify`, `dayjs`, `@vueuse/core` |
| 开发 | `vite`, `typescript`, `vue-tsc`, `eslint`, `prettier`, `openapi-typescript` |
| 测试 | `vitest`, `@vue/test-utils`, `msw`, `playwright`, `jsdom` |

### 5.4 环境变量（`deploy/env/.env.example`）

```dotenv
# 通用
APP_ENV=dev
API_BASE_URL=http://localhost:8000

# 数据库（MongoDB）
MONGODB_URI=mongodb://campus:campus@localhost:27017/campus?authSource=admin
MONGODB_DB=campus

# Milvus
MILVUS_HOST=localhost
MILVUS_PORT=19530
MILVUS_COLLECTION=knowledge_chunks
MILVUS_MEMORY_COLLECTION=user_memory

# 对象存储
S3_ENDPOINT=http://localhost:8333
S3_ACCESS_KEY=minioadmin
S3_SECRET_KEY=minioadmin
S3_BUCKET_FILES=campus-files

# LLM（OpenAI 兼容，可指向本地 vLLM/Ollama）
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=sk-xxx
LLM_MODEL=gpt-4o-mini
LLM_RERANK_MODEL=gpt-4o-mini
EMBED_BASE_URL=https://api.openai.com/v1
EMBED_API_KEY=sk-xxx
EMBED_MODEL=text-embedding-3-small
EMBED_DIM=1536

# 切分与检索
CHUNK_SIZE=512
CHUNK_OVERLAP=64
RETRIEVE_TOP_K=10
RERANK_FINAL_K=3
RERANK_TIMEOUT_MS=4000
# 引用超过该天数在 UI 上标注"可能已过时"
KNOWLEDGE_STALE_DAYS=180

# 其他
JWT_SECRET=change-me
MAX_UPLOAD_MB=20
```

### 5.5 工程规范与 CI

- `pre-commit`：`ruff format` + `ruff check` + `mypy`（Python）、`prettier` + `eslint`（前端）、禁止提交 `.env`、密钥扫描。
- `Makefile` 快捷命令：`make up / down / dev-api / dev-rag / dev-web / test / lint / fmt / init-indexes / import-articles / eval`。
- CI（GitHub Actions）四个 job：`lint`、`test-py`（含 testcontainers 集成）、`test-web`（vitest）、`e2e`（playwright，起 compose）。
- 分支：`main`（保护）+ `feat/*`；Conventional Commits；PR 必须过 lint + 测试 + 至少 1 review。
- 接口契约：CI 中 `openapi.json` 变更即触发前端类型重新生成并提交 diff 校验。

---

## 6. 联调顺序建议

1. M0 起 compose，确认 Milvus/MongoDB/SeaweedFS 端口与健康检查。
2. M1 先用 `scripts/import_articles.py` 导入一批公众号文章，再用 curl 断言 `/v1/articles:ingest` → `/v1/search` 闭环，最后写 Agent 工具。
3. M2 用脚本 `scripts/eval_agent.py` 跑 golden，稳定后再接后端。
4. M3 先做会话 CRUD（无流式），再做 SSE（流式是最容易出问题的地方，留足调试）。
5. M4 前端先 MSW mock 开发 UI，后端稳定后切真实接口。
6. M5 全链路压测 + 错误注入（LLM 超时、Milvus 挂掉、上传超大文件）。

## 7. 风险与预案

| 风险 | 预案 |
| --- | --- |
| LLM 精排成本/延迟高 | 阈值触发精排（候选相似度差距大时跳过）、结果缓存、小模型精排 |
| 切分质量差导致答非所问 | 建 50 题评测集，切分策略 A/B；加入标题前缀与父子块召回 |
| 流式中断/重复消息 | 消息先落库 `streaming` 状态，`seq` 唯一约束，超时任务标记 `failed` |
| 删除消息后上下文错乱 | `context_dirty` 标记 + 重建 checkpoint，测试覆盖 |
| 大文件入库阻塞 | 异步任务 + 状态轮询，前端展示"解析中" |
| 知识库不更新导致答案过时 | 引用卡片强制展示发布时间；超过 `KNOWLEDGE_STALE_DAYS` 标注"可能已过时"；system prompt 声明知识库为历史快照，超范围直接说明 |
| MongoDB 无跨集合事务，删除可能残留 | 删除按固定顺序幂等执行；每日补偿任务扫描孤儿消息/文件/checkpoint |
| 多租户数据串号 | 公共知识库固定 `tenant_id=public`；MongoDB 所有查询强制带 `user_id`，集成测试覆盖 |
| Provider 限流 | 指数退避 + 队列 + 降级提示 |

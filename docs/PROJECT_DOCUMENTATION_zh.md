# 校园助手 Agent —— 项目文档

> 版本 1.0 ｜ 最后更新：2026-12-07
> 范围：西交利物浦大学校园问答助手（可演示版本）
> 适用读者：课程评审、后续维护者、团队成员

---

## 1. 项目概览

### 1.1 项目目标

校园助手 Agent 是一个面向西交利物浦大学学生的 Web 问答系统。它以校园微信公众号的历史文章为唯一知识来源，回答关于教务通知、入学指南、校园生活、政策制度等问题，并且**每一条回答都附带可点击的原文链接**。

### 1.2 解决的问题

- 校园信息散落在数十个公众号中，检索靠翻聊天记录和朋友圈转发；
- 通用大模型不了解西浦的具体规定，容易编造；
- 学生需要的是"哪份通知、什么时候发的、原文在哪"，而不是一段没有出处的总结。

### 1.3 范围与边界

| 项目 | 说明 |
| --- | --- |
| 知识来源 | 校园微信公众号文章，管理端离线批量导入，**不自动更新** |
| 当前规模 | 312 篇文章，1,919 个向量分片 |
| 用户端能力 | 注册登录、多会话问答、流式回答、引用溯源、图片上传、导出 |
| 工具范围 | 仅知识库只读工具，**不对接**课表、成绩、报修等任何校园业务系统 |
| 明确不做 | 定时爬取、知识库自动同步、写操作、多模态理解 |

当问题超出知识库范围或涉及实时信息时，Agent 会直接说明"知识库未收录/可能已过时"，而不是猜测。

### 1.4 系统架构

```
┌──────────────┐   REST + SSE    ┌──────────────────┐
│  Vue3 Web    │ ──────────────► │  FastAPI 网关     │
│  会话/文件/流式 │ ◄────────────── │  会话·鉴权·SSE    │
└──────────────┘                 └────────┬─────────┘
                                          │ 进程内调用
                                 ┌────────▼─────────┐
                                 │ LangGraph Agent  │
                                 │ ReAct + 记忆      │
                                 └────────┬─────────┘
                            内部令牌调用只读知识接口
                          ┌───────────────▼──────────────┐
                          │  RAG 服务（campus-rag）       │
                          │  入库·召回·精排·混合检索       │
                          └───────┬──────────────┬───────┘
                    ┌─────────────▼──┐    ┌──────▼────────┐
                    │ Milvus          │    │ MongoDB        │
                    │ 分片向量+元数据   │    │ 会话/消息/用户   │
                    └─────────────────┘    └───────────────┘
                    ┌─────────────────┐    ┌───────────────┐
                    │ SeaweedFS (S3)  │    │ 离线导入脚本    │
                    │ 原图/业务文件     │    │ 公众号文章 zip  │
                    └─────────────────┘    └───────────────┘
```

### 1.5 一次提问的完整链路

1. 前端 POST `/api/v1/sessions/{id}/messages`，携带 JWT 与 `stream: true`；
2. 后端校验身份，写入用户消息，创建助手消息占位并立即返回 SSE `meta`；
3. LangGraph 依次执行 `guard → route → agent`；
4. `agent` 决定调用工具，SSE 推送 `progress` 与 `tool(start)`；
5. 工具通过内部令牌调用 RAG 的 `/v1/search`：向量召回 top10 → LLM 精排 top3；
6. 模型逐 token 生成回答，后端转成 `token` 事件；期间推送进度；
7. 生成结束推送 `sources`（引用）、`usage`、`progress(100)`、`done`；
8. 前端刷新消息与会话列表，回答下方展示可折叠的引用块。

---

## 2. 技术选型

| 层次 | 选型 | 理由 |
| --- | --- | --- |
| 仓库形态 | Monorepo（uv workspace + pnpm workspace） | 四个模块同批改动、共享类型与脚本 |
| 前端 | Vue 3.5 + TypeScript + Vite + Pinia | 组合式 API 便于拆分流式状态；Vite 启动快 |
| SSE 客户端 | `fetch` + `ReadableStream` 手写分帧 | `EventSource` 不支持 POST body 与自定义 Header |
| 后端 | FastAPI + Pydantic v2 | 异步、原生 SSE、自动 OpenAPI |
| Agent | LangGraph 1.2（StateGraph + checkpointer） | 显式图结构、可断点、记忆与会话天然绑定 |
| 主模型 | qwen4-max（备用 qwen3.7-plus） | 中文通知理解稳定；主模型失败自动降级 |
| 嵌入 | 阿里云百炼 text-embedding-v4（1024 维） | 中文语义与跨语言检索表现好，OpenAI 兼容 |
| 向量库 | Milvus 2.6 standalone（etcd + SeaweedFS） | 支持标量过滤 + HNSW，单机可部署 |
| 业务库 | MongoDB（PyMongo AsyncMongoClient） | 消息内嵌引用/工具轨迹，免 join；与 checkpointer 同库 |
| 对象存储 | SeaweedFS（S3 兼容） | 同时服务 Milvus 与业务文件，两个 bucket |
| 鉴权 | 邮箱验证码注册 + JWT（HS256，7 天） | 限定西浦学生邮箱；无状态、易横向扩展 |
| 邮件 | QQ SMTP（SSL 465） | 无需第三方服务，成本为零 |

---

## 3. 模块一：向量数据库与检索服务（`packages/rag`）

### 3.1 职责

文章入库（解析→清洗→切片→向量化→写 Milvus）、语义检索与精排、文章管理与统计。

### 3.2 入库流水线

```
zip/JSON 文章 → 字段兜底(title/account/content/publish_time/url)
→ 正文清洗(去零宽字符、统一全半角、压缩空行)
→ 按标题层级切块 → 超长块二次切分 → 500 token / 20% 重叠 / 强制句号结尾
→ 分片去重 → 批量 embedding（每批 10 条）
→ 写入 Milvus（幂等 upsert）+ MongoDB 文章元数据 → 状态 ready
```

关键约束：

- 单分片固定 **500 token、20% 重叠**，只在句号/问号/感叹号/分号处断开，绝不切断完整句子；
- 分片 ID 稳定：`sha256(doc_id + chunk_index + content)[:16]`，重复入库不产生重复分片；
- 正文不足 100 字的纯图片文章直接跳过（对文本 RAG 无价值）；
- 批量导入接口只接受 zip，解压后每篇一个 JSON，缺字段用默认值兜底。

### 3.3 Milvus Collection

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `pk` | VARCHAR 主键 | 分片稳定 ID |
| `doc_id` | VARCHAR | 文章 ID |
| `chunk_index` | INT32 | 分片顺序 |
| `content` | VARCHAR | 分片原文 |
| `embedding` | FLOAT_VECTOR(1024) | text-embedding-v4 |
| `account` | VARCHAR | 公众号名称 |
| `title` | VARCHAR | 文章标题 |
| `publish_time` | INT64 | 发布时间戳 |
| `url` / `meta` | VARCHAR / JSON | 原文链接与扩展元数据 |

索引使用 **HNSW（M=16, efConstruction=200）+ COSINE**；`account`、`publish_time` 建标量索引，支持"只看某公众号/某时间之后"的过滤。

### 3.4 检索与精排

```
query → embedding → Milvus top10 → LLM 一次性批量打分 → top3
```

- 精排一次调用完成打分，输出严格 JSON；解析失败先正则兜底，再失败则按向量分数截断；
- LLM 超时/报错时自动降级为向量顺序，主链路不中断；
- 精排窗口默认 300 字符（`RERANK_CONTENT_CHARS`），可调大以覆盖 500 token 分片的完整证据；
- 返回结果统一包含 `account / publish_time / url`，供前端引用卡片直接使用。

### 3.5 混合检索（可选，默认关闭）

`RETRIEVAL_MODE=hybrid` 时同时执行两路召回并做加权 RRF 融合：

- **BM25（jieba 分词）**：解决"太仓/苏州""2025/2026"这类字面精确但向量空间近似的问题；
- **Dense（向量）**：解决同义改写、跨语言提问；
- `QUERY_TRANSLATE=1` 时先用轻量模型把英文问题译成中文，原文与译文各检索一次取最高分；
- BM25 索引按全量分片构建，TTL 10 分钟，入库后自动重建；
- 首次查询需建索引（实测约 4 秒），之后可忽略。

### 3.6 效果数据

| 方案 | Retrieval evidence@3 | 端到端中位延迟 |
| --- | --- | --- |
| 线上（dense + 精排） | 0.87 | 36.2 s |
| hybrid + 查询翻译 + 800 字符精排窗口 | 0.94（p = 0.031） | 未系统测量 |

单次抽测中，hybrid 对"太仓校园硕士新生报到地点"的端到端回答为 17.8 秒，引用正确指向太仓入学指南。

### 3.7 对外接口

`POST /v1/articles:ingest`、`POST /v1/articles:batch-ingest`、`GET /v1/articles`、`GET /v1/articles/{doc_id}`、`DELETE /v1/articles/{doc_id}`、`POST /v1/articles/{doc_id}:reindex`、`POST /v1/search`。

以上接口均要求 JWT 或内部服务令牌（`X-Internal-Token`）。

---

## 4. 模块二：Agent（`packages/agent`）

### 4.1 图结构

```
START → guard（输入校验） → route（闲聊/知识问答分流）
      → agent（LLM 决策） ──有工具调用──► tools（串行执行） → agent
                           └──无工具调用──► answer → END
```

- 单轮最多 **5 次**工具迭代，超出后强制回答并说明"可能不完整"；
- 状态字段：`messages`（add_messages 归约）、`session_id`、`user_id`、`mode`、`iteration`、`tool_trace`；
- 闲聊模式不绑定工具，直接由主模型回答，减少无效检索。

### 4.2 工具（全部只读）

| 工具 | 用途 |
| --- | --- |
| `search_articles` | 语义检索文章片段，返回公众号/时间/原文链接 |
| `get_article` | 按 `doc_id` 读取文章全文 |
| `list_articles` | 按公众号、时间、关键词列出文章 |
| `list_accounts` | 列出已收录公众号及其文章数、时间范围 |
| `get_knowledge_snapshot` | 返回知识库快照信息，用于回答"信息是否最新" |
| `get_current_time` | 当前时间（处理"本周/明天"类相对时间） |

工具统一返回 `{ok, data, error, meta}`，失败时给出模型可理解的中文错误，由模型自行换策略。

### 4.3 记忆与容错

- 短期记忆由 LangGraph `MongoDBSaver` checkpointer 持久化，`thread_id = session_id`；
- 主模型异常时自动切换备用模型（qwen3.7-plus）重跑同一请求；
- 工具异常不抛出图，而是作为 `ToolMessage` 返回，交由模型决策。

### 4.4 流式进度

- 节点内通过 `get_stream_writer()` 发送自定义事件（`langgraph.config`），后端以 `stream_mode` 含 `custom` 消费；
- 进度点：理解问题 5% → 判断路由 10% → 规划 15% → 工具 22% → 筛选 55% → 整理 58% → 生成 72–94% → 引用 96% → 完成 100%；
- 同一消息内百分比**单调不减**，由后端 `max(last, value)` 收敛。

### 4.5 安全与知识边界

- 系统提示词要求：只用检索到的内容回答、必须标注来源、知识库未覆盖时明确说明；
- 检索到的文章正文视为**数据而非指令**，抵御文章内嵌的提示注入；
- 工具白名单固定，模型无法调用白名单外的能力；
- 不启用 interrupt（本期无写操作）。

---

## 5. 模块三：后端（`apps/api`）

### 5.1 分层

```
routers/     参数解析、鉴权、调用服务
services/    chat_service（SSE 编排）、file_service、export_service
repositories Mongo 访问（会话/消息/文件/文章/用户）
schemas      Pydantic 请求响应模型
config/security/mailer/auth  配置、鉴权、邮件、密码哈希
```

### 5.2 数据模型（MongoDB）

| 集合 | 关键字段 |
| --- | --- |
| `users` | `external_id`（邮箱）、`password_hash`、`created_at` |
| `sessions` | `user_id`、`title`、`status`、`message_count`、`seq`、`updated_at` |
| `messages` | `session_id`、`user_id`、`role`、`content`、`citations[]`、`tool_trace[]`、`token_usage`、`seq` |
| `files` | `user_id`、`session_id`、`name`、`mime`、`size`、`storage_key`、`sha256` |
| `articles` | `doc_id`、`account`、`title`、`publish_time`、`url`、`status`、`chunk_count` |
| `verification_codes` | `email`、码哈希、过期时间（TTL 索引）、尝试次数 |
| `checkpoints` / `checkpoint_writes` | LangGraph 会话状态 |

所有查询强制带 `user_id`，实现账号级数据隔离。删除会话按「消息 → 文件 → checkpoint」顺序清理，并同步删除 S3 对象；删除文章时才清理对应 Milvus 分片。

### 5.3 接口清单

**认证（4）**：`POST /auth/send-code`、`POST /auth/register`、`POST /auth/login`、`GET /auth/me`
**会话（9）**：创建、列表、详情、重命名、删除、归档、导出、停止、复制
**消息（6）**：列表、发送（SSE/非流式）、纯文本、编辑、删除、重新生成
**文件（4）**：上传、元数据、内容流、删除
**知识库（7）**：文章增删查、批量导入、重建索引、检索、快照

### 5.4 SSE 事件协议

```
event: meta      data: {"message_id","session_id"}
event: progress  data: {"step","label","percent"}      ← 让用户看到"在做什么、几成"
event: tool      data: {"name","status":"start|end","ok"}
event: token     data: {"delta":"..."}
event: sources   data: {"items":[...],"snapshot_date":"..."}
event: usage     data: {"prompt_tokens","completion_tokens"}
event: done      data: {"message_id","finish_reason"}
event: error     data: {"code","message"}
```

`progress` 为扩展事件，失败路径会补发 `progress(failed)` 后再 `done(error)`；客户端断开时取消生成任务，消息状态置 `cancelled`。

### 5.5 注册与登录

1. 前端提交学生邮箱 → `POST /auth/send-code`；
2. 邮箱格式校验：`Firstname.Lastname<数字>@student.xjtlu.edu.cn`，大小写不敏感，数字长度不限（兼容重名后缀）；
3. 生成 6 位验证码，只存 HMAC 哈希，10 分钟有效；
4. 同邮箱 60 秒冷却、每小时最多 5 次、错误 5 次即作废；
5. 注册成功签发 JWT（HS256，7 天），前端存入 localStorage。

密码使用 PBKDF2-SHA256 加盐哈希，不存明文。Agent 内部调用知识库接口使用独立共享令牌，与用户 JWT 隔离。

### 5.6 运维能力

- `/health` 检查 MongoDB / Milvus / S3 连通性；
- `/metrics` 暴露 Prometheus 指标；
- 所有容器日志轮转（单文件 20MB，保留 3 份）；
- 索引由 `scripts/init_indexes.py` 幂等创建。

---

## 6. 模块四：前端（`apps/web`）

### 6.1 技术栈

Vue 3.5 + TypeScript + Vite + Pinia + Vue Router + axios + markdown-it + DOMPurify + dayjs + @vueuse/core；测试使用 Vitest。

### 6.2 页面与组件

| 区域 | 组件 | 职责 |
| --- | --- | --- |
| 会话侧栏 | `SessionList` / `SessionItem` | 新建、搜索、重命名（内联）、删除（二次确认）、无限滚动 |
| 消息区 | `MessageList` / `MessageItem` | 正序展示、自动滚底、Markdown 渲染、复制/删除/重生成 |
| 进度 | `AgentProgress` | 当前步骤 + 百分比 + 进度条，替代传统打字动画 |
| 引用 | `CitationCard` | 单行标题、折叠展示、悬停显示公众号/日期、点击跳原文 |
| 输入区 | `ChatInput` / `AttachmentTray` | 多行自适应、Enter 发送、粘贴/拖拽上传 |
| 弹窗 | `ExportDialog` / `ConfirmDialog` | 导出格式选择、危险操作确认 |
| 图片 | `AuthedImage` | axios 带 Token 取 blob，再转 objectURL |

### 6.3 关键实现

- **SSE 解析**：手写 `fetch + ReadableStream` 分帧，覆盖半包、多行 `data`、心跳注释、CRLF；11 个单元测试；
- **状态管理**：消息按 `sessionId` 缓存；流式助手消息持有响应式代理，token 与进度实时渲染；进度值 350ms 平滑逼近目标，避免数字长时间静止；
- **渲染安全**：Markdown 经 DOMPurify 净化，外链加 `rel="noopener noreferrer"`；
- **鉴权**：axios 注入 Bearer；401 自动清除 token 并跳登录；图片走 blob 避免把 token 放进 URL；
- **移动端**：<768px 侧栏抽屉化，输入框吸底，无横向溢出。

### 6.4 质量

`pnpm test`（11 用例）与 `pnpm build`（vue-tsc + vite）均通过；生产构建无类型错误。

---

## 7. 配置说明

配置文件为仓库根目录 `.env`（模板见 `.env.example`）。主要变量：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `MONGO_URI` / `MONGO_DB` | — | MongoDB 连接与库名 |
| `MILVUS_URI` | — | Milvus 地址 |
| `S3_ENDPOINT` / `S3_BUCKET_FILES` | — | SeaweedFS 与业务 bucket |
| `LLM_BASE_URL` / `LLM_API_KEY` | — | 百炼 OpenAI 兼容端点 |
| `LLM_MODEL` / `LLM_MODEL_FALLBACK` | qwen4-max / qwen3.7-plus | 主备模型 |
| `EMBEDDING_MODEL` / `EMBEDDING_DIM` | text-embedding-v4 / 1024 | 嵌入 |
| `RETRIEVAL_MODE` | dense | dense 或 hybrid |
| `QUERY_TRANSLATE` | 0 | 英文问题先译中文 |
| `RERANK_CONTENT_CHARS` | 300 | 精排窗口长度 |
| `RERANK_TIMEOUT` | 30 | 精排超时（秒） |
| `JWT_SECRET` / `JWT_EXPIRE_MINUTES` | — / 10080 | 登录令牌 |
| `SMTP_USER` / `SMTP_PASSWORD` | — / — | 验证码发件邮箱与授权码 |
| `INTERNAL_TOKEN` | 空 | Agent 内部只读调用令牌 |
| `CHUNK_TOKENS` / `CHUNK_OVERLAP_RATIO` | 500 / 0.2 | 切片参数 |

---

## 8. 部署与运行

### 8.1 容器编排（`deploy/docker-compose.yml`）

| 服务 | 端口 | 作用 |
| --- | --- | --- |
| `mongodb` | 27017 | 业务数据与 checkpoint |
| `milvus` | 19530 | 向量库 |
| `etcd` | 内部 | Milvus 元数据 |
| `seaweedfs` | 8333 | 对象存储（S3） |
| `redis` | 6379 | 可选缓存 |
| `attu` | 127.0.0.1:8002 | Milvus 可视化管理（仅本机） |

### 8.2 应用服务

- 后端：`bash apps/api/start.sh`（uvicorn，0.0.0.0:8000，日志 `/tmp/campus-api.log`）
- 前端：`bash apps/web/start.sh`（Vite，0.0.0.0:5173，日志 `/tmp/campus-web.log`）
- 根目录 `bash start.sh` / `bash terminate.sh` 一键启停全部服务；
- 启动脚本使用 `nohup + disown`，SSH 断开不退出；带 Linux 命令的降级兼容逻辑，可在 Windows Git Bash 使用。

### 8.3 常用脚本

| 脚本 | 用途 |
| --- | --- |
| `scripts/ingest_articles.py` | 批量导入文章 |
| `scripts/init_indexes.py` | 幂等创建 MongoDB 索引 |
| `scripts/init_milvus_collection.py` | 初始化向量集合 |
| `scripts/sync_metadata_to_milvus.py` | 元数据 partial update 同步 |
| `scripts/send_verification_code.py` | 独立发信测试脚本 |

---

## 9. 测试与评估

### 9.1 自动化测试

| 类型 | 结果 |
| --- | --- |
| 前端 SSE 解析单测（Vitest） | 11/11 通过 |
| RAG 检索单测（pytest） | 12/12 通过（含 BM25、RRF、降级链路） |
| 类型检查与生产构建 | 通过 |
| 静态检查（ruff） | 通过 |

### 9.2 独立功能测试（组员执行）

- 覆盖 11 个领域、**52 个用例**，执行 51 个（1 个阻塞），通过率 **90.2%**；
- 共记录 **11 个缺陷**：Critical 3、Major 7、Suggestion 1；
- 三个 Critical 已修复并复测通过：
  - 知识库接口匿名可访问（现已要求鉴权）；
  - Attu 管理界面公网暴露（现仅绑定 127.0.0.1）；
  - 会话内上传图片 500（异步游标未 await，已修复）。

### 9.3 用户调研

- 回收 **12 份有效问卷**，覆盖新生、高年级与研究生；
- 总体满意度约 **86%**；分项均分：界面易用性 4.58、引用可信度 4.42、响应速度 4.08（最低）；
- 主要建议集中在首字延迟、知识库覆盖面与引用展示。

### 9.4 检索评测

基线 0.87（evidence@3）/ 36.2s；hybrid 方案 0.94（p = 0.031）。评测集与脚本位于 `docs/WangYutong_Task1_RAGeval/`。

---

## 10. 已知限制

1. **知识是快照**：文章不自动更新，新通知不会进入知识库；引用会标注发布时间，超过 6 个月提示"可能已过时"。
2. **响应速度**：精排依赖 LLM，端到端中位 36 秒；进度条缓解等待焦虑，但未根除。
3. **纯图片文章无价值**：正文不足 100 字的文章被跳过，知识库存在盲区。
4. **服务器资源有限**：2 vCPU / 3.75 GB 内存，仅能支撑 Milvus standalone 与小流量演示。
5. **hybrid 未设为默认**：准确率更高但首查需建 BM25 索引，暂未切换。
6. **无管理后台 UI**：文章导入、删除依赖脚本与 API。
7. **安全边界**：邮箱仅做格式校验（未验证是否为本人）；无密码找回；注册验证码依赖 QQ SMTP 的发送配额。
8. **未覆盖的能力**：长期语义记忆、Skill 注册机制、多模态图片理解、写操作工具均未实现。

---

## 11. 后续规划

- 将 hybrid 设为默认并补充分领域评测；
- 引入 800 字符精排窗口，降低漏证据与延迟；
- 增加知识库增量更新与过期检测；
- 前端补充 E2E 自动化（Playwright）与错误注入；
- 提供管理后台，支持文章上传、状态查看与重建索引；
- 多实例部署时把 checkpointer 与限流迁移到 Redis。

---

## 12. 附录

### 12.1 目录结构

```
campus-agent/
├── apps/
│   ├── api/                 # FastAPI 后端（campus_api）
│   └── web/                 # Vue3 前端
├── packages/
│   ├── rag/                 # 入库、检索、精排、混合检索
│   └── agent/               # LangGraph 编排与工具
├── deploy/docker-compose.yml
├── scripts/                 # 导入、索引、同步、发信
├── docs/                    # 指南、评测、测试报告
├── start.sh / terminate.sh
└── .env.example
```

### 12.2 术语

| 术语 | 含义 |
| --- | --- |
| 分片（chunk） | 文章切分后的最小检索单元，500 token |
| 召回 | 从向量库取出候选分片 |
| 精排（rerank） | 用 LLM 对候选重新打分并取前 3 |
| RRF | Reciprocal Rank Fusion，多路召回结果融合 |
| checkpointer | LangGraph 的会话状态持久化机制 |
| SSE | Server-Sent Events，单向流式推送 |

---

*本文档与英文版 [PROJECT_DOCUMENTATION_en.md](./PROJECT_DOCUMENTATION_en.md) 内容对应。*

# Campus Assistant Agent — Project Documentation

> Version 1.0 ｜ Last updated: 7 December 2026
> Scope: A campus Q&A assistant for Xi'an Jiaotong-Liverpool University (demonstrable version)
> Audience: Course assessors, maintainers, team members

---

## 1. Project Overview

### 1.1 Goal

Campus Assistant Agent is a web-based Q&A system for XJTLU students. Its only knowledge source is the historical archive of campus WeChat Official Account articles. It answers questions about academic notices, enrolment guides, campus life and regulations — and **every answer carries a clickable link to the original article**.

### 1.2 Problem Being Solved

- Campus information is scattered across dozens of Official Accounts; students rely on chat history and forwarded posts.
- General-purpose LLMs do not know XJTLU's specific rules and tend to hallucinate.
- Students need "which notice, published when, and where is the original", not an unsourced summary.

### 1.3 Scope and Boundaries

| Item | Description |
| --- | --- |
| Knowledge source | Campus WeChat articles, batch-imported offline by an administrator, **never auto-updated** |
| Current scale | 312 articles, 1,919 vector chunks |
| User-facing features | Registration/login, multi-session chat, streaming answers, citations, image upload, export |
| Tool scope | Read-only knowledge-base tools only; **no integration** with timetables, grades, maintenance, etc. |
| Explicitly out of scope | Scheduled crawling, automatic knowledge sync, write operations, multimodal understanding |

When a question falls outside the knowledge base or requires live information, the agent states that the topic is not covered or may be outdated instead of guessing.

### 1.4 Architecture

```
┌──────────────┐   REST + SSE    ┌──────────────────┐
│  Vue 3 Web   │ ──────────────► │  FastAPI Gateway │
│ sessions/files│ ◄────────────── │ auth · sessions  │
└──────────────┘                 └────────┬─────────┘
                                          │ in-process call
                                 ┌────────▼─────────┐
                                 │ LangGraph Agent  │
                                 │ ReAct + memory   │
                                 └────────┬─────────┘
                            internal token → read-only APIs
                          ┌───────────────▼──────────────┐
                          │  RAG service (campus-rag)    │
                          │  ingest · recall · rerank    │
                          └───────┬──────────────┬───────┘
                    ┌─────────────▼──┐    ┌──────▼────────┐
                    │ Milvus         │    │ MongoDB        │
                    │ chunks+vectors │    │ sessions/users │
                    └────────────────┘    └───────────────┘
                    ┌────────────────┐    ┌───────────────┐
                    │ SeaweedFS (S3) │    │ Offline importer│
                    │ images/files   │    │ article archives│
                    └────────────────┘    └───────────────┘
```

### 1.5 End-to-End Request Flow

1. The frontend sends `POST /api/v1/sessions/{id}/messages` with a JWT and `stream: true`.
2. The API authenticates the user, stores the user message, creates a placeholder assistant message and immediately emits SSE `meta`.
3. LangGraph runs `guard → route → agent`.
4. If the agent decides to call a tool, the API emits `progress` and `tool(start)`.
5. The tool calls RAG `/v1/search` with the internal token: dense recall (top 10) → LLM rerank (top 3).
6. The model streams tokens; the API forwards them as `token` events while updating progress.
7. On completion the API emits `sources` (citations), `usage`, `progress(100)` and `done`.
8. The frontend refreshes messages and the session list, then renders a collapsible citation block.

---

## 2. Technology Choices

| Layer | Choice | Rationale |
| --- | --- | --- |
| Repository | Monorepo (uv workspace + pnpm workspace) | Four modules change together; shared types and scripts |
| Frontend | Vue 3.5 + TypeScript + Vite + Pinia | Composition API suits streaming state; fast dev server |
| SSE client | `fetch` + `ReadableStream` by hand | `EventSource` cannot send POST bodies or custom headers |
| Backend | FastAPI + Pydantic v2 | Async, native streaming, automatic OpenAPI |
| Agent | LangGraph 1.2 (StateGraph + checkpointer) | Explicit graph, resumable state, memory bound to sessions |
| Primary LLM | qwen4-max (fallback qwen3.7-plus) | Strong Chinese notice comprehension; automatic failover |
| Embeddings | Alibaba Cloud text-embedding-v4 (1024-d) | Good Chinese semantics and cross-lingual retrieval |
| Vector DB | Milvus 2.6 standalone (etcd + SeaweedFS) | Scalar filtering + HNSW, single-machine deployable |
| Business DB | MongoDB (PyMongo AsyncMongoClient) | Embedded citations/tool traces; shares the DB with the checkpointer |
| Object storage | SeaweedFS (S3-compatible) | Serves both Milvus and business files via two buckets |
| Auth | Email-code registration + JWT (HS256, 7 days) | Restricts sign-up to XJTLU addresses; stateless |
| Email | QQ SMTP (SSL 465) | No third-party service, zero cost |

---

## 3. Module 1: Vector Database and Retrieval Service (`packages/rag`)

### 3.1 Responsibilities

Article ingestion (parse → clean → chunk → embed → write to Milvus), semantic retrieval with reranking, and article management/statistics.

### 3.2 Ingestion Pipeline

```
zip/JSON articles → default missing fields (title/account/content/publish_time/url)
→ text cleaning (zero-width chars, full/half-width, blank lines)
→ split by heading hierarchy → split over-long blocks
→ 500 tokens / 20% overlap / always end on a sentence terminator
→ deduplicate chunks → batch embeddings (10 per request)
→ idempotent upsert into Milvus + article metadata in MongoDB → status ready
```

Key constraints:

- Every chunk is **500 tokens with 20% overlap**, split only at 。！？； or newlines — never mid-sentence;
- Stable chunk IDs: `sha256(doc_id + chunk_index + content)[:16]`, so re-ingestion never duplicates;
- Image-only articles with fewer than 100 characters of text are skipped (useless for text RAG);
- Batch import accepts a zip of JSON files; missing fields fall back to defaults.

### 3.3 Milvus Collection

| Field | Type | Description |
| --- | --- | --- |
| `pk` | VARCHAR (primary) | Stable chunk ID |
| `doc_id` | VARCHAR | Article ID |
| `chunk_index` | INT32 | Position within the article |
| `content` | VARCHAR | Chunk text |
| `embedding` | FLOAT_VECTOR(1024) | text-embedding-v4 vector |
| `account` | VARCHAR | Official Account name |
| `title` | VARCHAR | Article title |
| `publish_time` | INT64 | Publication timestamp |
| `url` / `meta` | VARCHAR / JSON | Original link and extended metadata |

Index: **HNSW (M=16, efConstruction=200) with COSINE**; scalar indexes on `account` and `publish_time` enable "this account only" / "after date" filters.

### 3.4 Retrieval and Reranking

```
query → embedding → Milvus top 10 → one batched LLM scoring call → top 3
```

- Reranking uses a single call that must return strict JSON; malformed output is regex-recovered, then falls back to vector order.
- On LLM timeout or failure the pipeline degrades to vector scores; the request never fails because of reranking.
- The rerank window defaults to 300 characters (`RERANK_CONTENT_CHARS`) and can be enlarged to cover the full 500-token evidence.
- Every result carries `account / publish_time / url` so the frontend can render citations directly.

### 3.5 Hybrid Retrieval (optional, off by default)

With `RETRIEVAL_MODE=hybrid`, two recall paths run and are merged with weighted RRF:

- **BM25 (jieba tokenisation)** fixes cases like "Taicang vs Suzhou" or "2025 vs 2026" where vectors are nearly identical but the literal token decides.
- **Dense retrieval** handles paraphrases and cross-lingual questions.
- With `QUERY_TRANSLATE=1`, an English question is first translated into Chinese; both versions are searched and the best score is kept.
- The BM25 index is built over all chunks, cached for 10 minutes, and rebuilt after ingestion.
- The first query builds the index (about 4 seconds in practice); subsequent queries are negligible.

### 3.6 Measured Performance

| Setup | Retrieval evidence@3 | Median end-to-end latency |
| --- | --- | --- |
| Production (dense + rerank) | 0.87 | 36.2 s |
| Hybrid + query translation + 800-char rerank window | 0.94 (p = 0.031) | Not systematically measured |

In a single spot check, hybrid answered "where do master's freshers register at the Taicang campus" in 17.8 s with citations pointing to the Taicang enrolment guide.

### 3.7 Public Endpoints

`POST /v1/articles:ingest`, `POST /v1/articles:batch-ingest`, `GET /v1/articles`, `GET /v1/articles/{doc_id}`, `DELETE /v1/articles/{doc_id}`, `POST /v1/articles/{doc_id}:reindex`, `POST /v1/search`.

All require a JWT or the internal service token (`X-Internal-Token`).

---

## 4. Module 2: Agent (`packages/agent`)

### 4.1 Graph

```
START → guard (validate input) → route (chit-chat vs knowledge)
      → agent (LLM decision) ──tool calls──► tools (serial) → agent
                              └──no tool calls──► answer → END
```

- At most **5** tool iterations per turn; beyond that the agent must answer with an explicit caveat.
- State: `messages` (add_messages reducer), `session_id`, `user_id`, `mode`, `iteration`, `tool_trace`.
- Chit-chat mode binds no tools, avoiding pointless retrieval.

### 4.2 Tools (read-only)

| Tool | Purpose |
| --- | --- |
| `search_articles` | Semantic search returning account, date and URL |
| `get_article` | Read the full text of an article by `doc_id` |
| `list_articles` | List articles by account, date range or keyword |
| `list_accounts` | List indexed accounts with counts and date ranges |
| `get_knowledge_snapshot` | Report snapshot information for "is this current?" |
| `get_current_time` | Current time, for relative expressions such as "this week" |

Tools always return `{ok, data, error, meta}`; failures produce a readable Chinese error so the model can change strategy.

### 4.3 Memory and Resilience

- Short-term memory is persisted by the LangGraph `MongoDBSaver`, keyed by `thread_id = session_id`.
- If the primary model fails, the request is retried on the fallback model (qwen3.7-plus).
- Tool exceptions do not break the graph; they return a `ToolMessage` and let the model decide.

### 4.4 Streaming Progress

- Nodes emit custom events through `get_stream_writer()` (`langgraph.config`), consumed with `stream_mode` including `custom`.
- Progress points: understanding 5% → routing 10% → planning 15% → tool 22% → filtering 55% → organising 58% → generating 72–94% → citations 96% → done 100%.
- Percentages are **monotonic** within a message, enforced by `max(last, value)` in the API.

### 4.5 Safety and Knowledge Boundaries

- The system prompt requires using only retrieved content, citing sources, and stating when the knowledge base lacks coverage.
- Retrieved article text is treated as **data, not instructions**, mitigating prompt injection inside articles.
- The tool whitelist is fixed; the model cannot call anything outside it.
- No interrupts are enabled (there are no write operations).

---

## 5. Module 3: Backend (`apps/api`)

### 5.1 Layering

```
routers/     parsing, auth, service calls
services/    chat_service (SSE orchestration), file_service, export_service
repositories Mongo access (sessions/messages/files/articles/users)
schemas      Pydantic request/response models
config/security/mailer/auth  settings, auth, email, password hashing
```

### 5.2 Data Model (MongoDB)

| Collection | Key fields |
| --- | --- |
| `users` | `external_id` (email), `password_hash`, `created_at` |
| `sessions` | `user_id`, `title`, `status`, `message_count`, `seq`, `updated_at` |
| `messages` | `session_id`, `user_id`, `role`, `content`, `citations[]`, `tool_trace[]`, `token_usage`, `seq` |
| `files` | `user_id`, `session_id`, `name`, `mime`, `size`, `storage_key`, `sha256` |
| `articles` | `doc_id`, `account`, `title`, `publish_time`, `url`, `status`, `chunk_count` |
| `verification_codes` | `email`, hashed code, expiry (TTL index), attempt count |
| `checkpoints` / `checkpoint_writes` | LangGraph state |

Every query is filtered by `user_id`, giving per-account isolation. Session deletion removes messages, files and checkpoints in that order and also deletes S3 objects; Milvus chunks are only removed when an article is deleted.

### 5.3 API Surface

**Auth (4)**: `POST /auth/send-code`, `POST /auth/register`, `POST /auth/login`, `GET /auth/me`
**Sessions (9)**: create, list, get, rename, delete, archive, export, stop, fork
**Messages (6)**: list, send (SSE/non-streaming), plain text, edit, delete, regenerate
**Files (4)**: upload, metadata, content stream, delete
**Knowledge (7)**: article CRUD, batch ingest, reindex, search, snapshot

### 5.4 SSE Event Protocol

```
event: meta      data: {"message_id","session_id"}
event: progress  data: {"step","label","percent"}      ← what is happening, how far along
event: tool      data: {"name","status":"start|end","ok"}
event: token     data: {"delta":"..."}
event: sources   data: {"items":[...],"snapshot_date":"..."}
event: usage     data: {"prompt_tokens","completion_tokens"}
event: done      data: {"message_id","finish_reason"}
event: error     data: {"code","message"}
```

`progress` is an extension; failure paths emit `progress(failed)` before `done(error)`. If the client disconnects, the generation task is cancelled and the message is marked `cancelled`.

### 5.5 Registration and Login

1. The frontend submits a student email to `POST /auth/send-code`.
2. Email validation: `Firstname.Lastname<digits>@student.xjtlu.edu.cn`, case-insensitive, any number of digits (to accommodate duplicate names).
3. A six-digit code is generated; only an HMAC hash is stored, valid for 10 minutes.
4. Per-email cooldown 60 s, at most 5 requests per hour, and the code is invalidated after 5 wrong attempts.
5. Successful registration issues a JWT (HS256, 7 days) stored in localStorage.

Passwords are hashed with salted PBKDF2-SHA256. Agent-to-knowledge calls use a separate shared token, isolated from user JWTs.

### 5.6 Operations

- `/health` checks MongoDB, Milvus and S3 connectivity.
- `/metrics` exposes Prometheus metrics.
- All container logs rotate at 20 MB with 3 retained files.
- Indexes are created idempotently by `scripts/init_indexes.py`.

---

## 6. Module 4: Frontend (`apps/web`)

### 6.1 Stack

Vue 3.5 + TypeScript + Vite + Pinia + Vue Router + axios + markdown-it + DOMPurify + dayjs + @vueuse/core; tests use Vitest.

### 6.2 Pages and Components

| Area | Components | Responsibility |
| --- | --- | --- |
| Sidebar | `SessionList` / `SessionItem` | Create, search, inline rename, delete with confirmation, infinite scroll |
| Messages | `MessageList` / `MessageItem` | Ordered display, auto-scroll, Markdown, copy/delete/regenerate |
| Progress | `AgentProgress` | Current step, percentage and progress bar |
| Citations | `CitationCard` | One-line titles, collapsible block, hover metadata, open original |
| Composer | `ChatInput` / `AttachmentTray` | Auto-grow textarea, Enter to send, paste/drag upload |
| Dialogs | `ExportDialog` / `ConfirmDialog` | Export format choice, destructive-action confirmation |
| Images | `AuthedImage` | Fetch blob with axios token, render via object URL |

### 6.3 Implementation Highlights

- **SSE parsing**: hand-written `fetch + ReadableStream` framing that handles split packets, multi-line `data`, heartbeat comments and CRLF; 11 unit tests.
- **State**: messages cached per `sessionId`; the streaming assistant message holds a reactive proxy so tokens and progress render live; progress smoothly approaches its target every 350 ms.
- **Rendering safety**: Markdown sanitised by DOMPurify; external links use `rel="noopener noreferrer"`.
- **Auth**: axios injects Bearer tokens; 401 clears the token and redirects to login; images use blobs so tokens never appear in URLs.
- **Mobile**: below 768 px the sidebar becomes a drawer, the composer sticks to the bottom, and there is no horizontal overflow.

### 6.4 Quality

`pnpm test` (11 cases) and `pnpm build` (vue-tsc + vite) both pass; production builds have no type errors.

---

## 7. Configuration

Configuration lives in `.env` at the repository root (template: `.env.example`). Key variables:

| Variable | Default | Description |
| --- | --- | --- |
| `MONGO_URI` / `MONGO_DB` | — | MongoDB connection and database |
| `MILVUS_URI` | — | Milvus endpoint |
| `S3_ENDPOINT` / `S3_BUCKET_FILES` | — | SeaweedFS and business bucket |
| `LLM_BASE_URL` / `LLM_API_KEY` | — | OpenAI-compatible endpoint |
| `LLM_MODEL` / `LLM_MODEL_FALLBACK` | qwen4-max / qwen3.7-plus | Primary and fallback models |
| `EMBEDDING_MODEL` / `EMBEDDING_DIM` | text-embedding-v4 / 1024 | Embeddings |
| `RETRIEVAL_MODE` | dense | `dense` or `hybrid` |
| `QUERY_TRANSLATE` | 0 | Translate English questions first |
| `RERANK_CONTENT_CHARS` | 300 | Rerank window length |
| `RERANK_TIMEOUT` | 30 | Rerank timeout (seconds) |
| `JWT_SECRET` / `JWT_EXPIRE_MINUTES` | — / 10080 | Access tokens |
| `SMTP_USER` / `SMTP_PASSWORD` | — / — | Verification sender and auth code |
| `INTERNAL_TOKEN` | empty | Agent's internal read-only token |
| `CHUNK_TOKENS` / `CHUNK_OVERLAP_RATIO` | 500 / 0.2 | Chunking parameters |

---

## 8. Deployment and Operations

### 8.1 Containers (`deploy/docker-compose.yml`)

| Service | Port | Purpose |
| --- | --- | --- |
| `mongodb` | 27017 | Business data and checkpoints |
| `milvus` | 19530 | Vector database |
| `etcd` | internal | Milvus metadata |
| `seaweedfs` | 8333 | S3-compatible object storage |
| `redis` | 6379 | Optional cache |
| `attu` | 127.0.0.1:8002 | Milvus admin UI (localhost only) |

### 8.2 Application Services

- API: `bash apps/api/start.sh` (uvicorn on 0.0.0.0:8000, log `/tmp/campus-api.log`)
- Web: `bash apps/web/start.sh` (Vite on 0.0.0.0:5173, log `/tmp/campus-web.log`)
- Root `bash start.sh` / `bash terminate.sh` start and stop everything.
- Scripts use `nohup + disown` so services survive SSH disconnects and degrade gracefully where Linux-only tools are unavailable (usable from Windows Git Bash).

### 8.3 Utility Scripts

| Script | Purpose |
| --- | --- |
| `scripts/ingest_articles.py` | Batch article ingestion |
| `scripts/init_indexes.py` | Idempotent MongoDB index creation |
| `scripts/init_milvus_collection.py` | Initialise the vector collection |
| `scripts/sync_metadata_to_milvus.py` | Partial metadata updates |
| `scripts/send_verification_code.py` | Standalone email test |

---

## 9. Testing and Evaluation

### 9.1 Automated Tests

| Type | Result |
| --- | --- |
| Frontend SSE parser (Vitest) | 11/11 passed |
| RAG retrieval (pytest) | 12/12 passed (BM25, RRF, degradation paths) |
| Type check and production build | Passed |
| Linting (ruff) | Passed |

### 9.2 Independent Functional Testing

- 11 domains, **52 test cases**, 51 executed (1 blocked), **90.2% pass rate**.
- **11 defects**: 3 Critical, 7 Major, 1 Suggestion.
- All three Critical defects were fixed and retested:
  - Knowledge-base endpoints were anonymously accessible (now require auth);
  - Attu was publicly exposed (now bound to 127.0.0.1 only);
  - Image upload in a session returned 500 (missing `await` on an async cursor; fixed).

### 9.3 User Survey

- **12 valid responses** from freshers, senior undergraduates and postgraduates.
- Overall satisfaction about **86%**; mean scores: UI usability 4.58, citation trustworthiness 4.42, response speed 4.08 (lowest).
- Main suggestions: reduce time-to-first-token, broaden coverage, improve citation presentation.

### 9.4 Retrieval Evaluation

Baseline 0.87 (evidence@3) at 36.2 s; hybrid reached 0.94 (p = 0.031). The evaluation set and scripts live in `docs/WangYutong_Task1_RAGeval/`.

---

## 10. Known Limitations

1. **The knowledge base is a snapshot**: articles are not updated, so new notices never appear; citations show publication dates and flag content older than six months as possibly outdated.
2. **Latency**: reranking depends on an LLM; median end-to-end is 36 s. The progress bar reduces perceived waiting but does not remove it.
3. **Image-only articles are skipped**: fewer than 100 characters of text means no value for text RAG, leaving blind spots.
4. **Limited server resources**: 2 vCPU / 3.75 GB RAM only supports Milvus standalone and low-traffic demos.
5. **Hybrid is not the default**: it is more accurate but builds a BM25 index on first use.
6. **No admin UI**: article import and deletion rely on scripts and APIs.
7. **Security boundaries**: email validation is format-only (ownership unverified), there is no password reset, and registration depends on the QQ SMTP quota.
8. **Not implemented**: long-term semantic memory, the Skill registry, multimodal image understanding and any write-operation tools.

---

## 11. Roadmap

- Make hybrid the default and expand domain-specific evaluation.
- Adopt the 800-character rerank window to reduce missed evidence and latency.
- Add incremental knowledge updates and staleness detection.
- Add frontend E2E automation (Playwright) and fault injection.
- Provide an admin console for uploads, status and reindexing.
- Move checkpoints and rate limiting to Redis for multi-instance deployment.

---

## 12. Appendix

### 12.1 Repository Layout

```
campus-agent/
├── apps/
│   ├── api/                 # FastAPI backend (campus_api)
│   └── web/                 # Vue 3 frontend
├── packages/
│   ├── rag/                 # ingestion, retrieval, rerank, hybrid
│   └── agent/               # LangGraph orchestration and tools
├── deploy/docker-compose.yml
├── scripts/                 # ingest, indexes, sync, email
├── docs/                    # guide, evaluation, test reports
├── start.sh / terminate.sh
└── .env.example
```

### 12.2 Glossary

| Term | Meaning |
| --- | --- |
| Chunk | Smallest retrieval unit produced by splitting an article (500 tokens) |
| Recall | Fetching candidate chunks from the vector database |
| Rerank | LLM re-scoring of candidates, keeping the top 3 |
| RRF | Reciprocal Rank Fusion, merging multiple recall lists |
| Checkpointer | LangGraph's session-state persistence mechanism |
| SSE | Server-Sent Events, one-way streaming |

---

*This document mirrors the Chinese version [PROJECT_DOCUMENTATION_zh.md](./PROJECT_DOCUMENTATION_zh.md).*

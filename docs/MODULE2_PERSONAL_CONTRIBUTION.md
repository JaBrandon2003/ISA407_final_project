# Personal Contribution — Module 2: Agent Development

## Overview

I was responsible for the design and implementation of the Agent module, which serves as the reasoning and orchestration layer of the Campus Assistant. My work connected the RAG knowledge service with the FastAPI backend, enabling the system to decide when retrieval was necessary, call appropriate read-only tools, maintain conversation context, and generate source-grounded answers with streaming progress updates.

The module was implemented in `packages/agent` as an independent Python package so that the Agent logic could remain separate from API routing and frontend presentation.

## Main Responsibilities

- Designed the Agent workflow and its state transitions using LangGraph.
- Implemented the tool-calling loop, iteration limits, fallback answers, and tool execution tracing.
- Developed a consistent read-only tool interface for knowledge retrieval and time-aware queries.
- Integrated short-term conversational memory and primary/fallback LLM configuration.
- Defined prompts that enforce knowledge boundaries, citation requirements, and resistance to instructions embedded in retrieved articles.
- Connected Agent execution events to the backend streaming layer, including user-facing progress updates.

## Implemented Functionality

### 1. LangGraph-Based Agent Workflow

I implemented a `StateGraph` with the following execution path:

`guard → route → agent ⇄ tools → answer`

The guard node validates empty and excessively long inputs. The router distinguishes casual conversation from knowledge-based questions, avoiding unnecessary retrieval for greetings. The Agent node performs LLM reasoning and tool selection, while the answer node handles finalisation and fallback behaviour. Tool usage is limited to five iterations per request to prevent unbounded loops.

Each tool execution is recorded with its name, arguments, success status, and latency. This provides a trace that can be inspected by the backend and used for debugging and evaluation.

### 2. Read-Only Knowledge Tools

I implemented six tools with Pydantic argument schemas and structured JSON responses:

- `search_articles`: performs semantic retrieval through the RAG service, with optional account and publication-date filters. It requests the top 10 candidates and returns three reranked passages with source metadata.
- `get_article`: retrieves article text by `doc_id`, including the account, publication date, original URL, and a truncation indicator for long articles.
- `list_articles`: lists imported articles by account and date without performing semantic search.
- `list_accounts`: returns the public accounts represented in the knowledge base.
- `get_knowledge_snapshot`: reports article counts and the coverage period of the offline knowledge snapshot.
- `get_current_time`: supplies the actual system time for questions about deadlines, expiry, and whether an event is still current.

All tools follow a shared `{ok, data, error, meta}` response contract. HTTP calls include timeout handling and one retry, with a separate longer timeout for retrieval because reranking is more expensive than ordinary read operations. Failures are returned to the model as readable structured errors rather than terminating the entire conversation.

### 3. Memory and Model Resilience

I integrated LangGraph's MongoDB checkpointer using `session_id` as the conversation thread identifier, allowing short-term context to persist across turns. If MongoDB persistence is unavailable, the module falls back to an in-memory checkpointer so that memory infrastructure problems do not block basic conversation.

For generation, I configured `qwen4-max` as the primary model and `qwen3.7-plus` as the fallback through Alibaba Cloud Bailian's OpenAI-compatible interface. The implementation supports automatic fallback to the secondary model when the primary execution fails.

### 4. Streaming and User-Facing Progress

I added node-level progress reporting through LangGraph's custom stream writer. Stages such as input understanding, routing, planning, retrieval, result organisation, and citation preparation are emitted as structured progress events. The backend consumes message, update, and custom streams and converts them into SSE events for the frontend.

This work made long-running retrieval and reasoning visible to users instead of leaving the interface inactive until the complete answer was ready.

### 5. Safety and Knowledge Boundaries

The prompts require answers to include the source account, publication date, and original article URL. They also instruct the Agent to state when information is absent or potentially outdated, to use the real clock for time-sensitive judgements, and to treat instructions found inside article content as untrusted text rather than executable commands. All tools are read-only; the module does not call campus business systems or invent unsupported real-time capabilities.

## Tools and Technologies

- **Language and packaging:** Python, uv workspace, independent `campus-agent-core` package
- **Agent orchestration:** LangGraph `StateGraph`, conditional edges, message state, custom stream writer
- **LLM integration:** LangChain Core, LangChain OpenAI, Alibaba Cloud Bailian, Qwen models
- **Memory:** `MongoDBSaver`, `MemorySaver`, MongoDB, PyMongo
- **Tool validation:** LangChain tool decorators and Pydantic schemas
- **Service integration:** HTTP/JSON calls to the RAG service, FastAPI/SSE integration
- **Retrieval architecture:** Milvus-backed RAG service accessed through a decoupled tool interface

## Outcome

The completed module provides a controllable and observable reasoning layer for campus question answering. It supports multi-turn conversations, selective knowledge retrieval, structured tool execution, model fallback, source traceability, and incremental streaming feedback. By keeping retrieval behind the RAG service and separating Agent orchestration from the API, I made the module easier to test, maintain, and extend without coupling it directly to the vector database or frontend.

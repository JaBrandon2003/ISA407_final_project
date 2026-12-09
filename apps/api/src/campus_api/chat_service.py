"""聊天编排：SSE 流式输出、消息落库、停止 / 重新生成。"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.messages.base import BaseMessage

from campus_api import repositories as repo
from campus_api.config import settings

_agent: Any = None
_agent_lock = asyncio.Lock()
_semaphores: dict[str, asyncio.Semaphore] = {}
_active: dict[str, asyncio.Task] = {}

TOOL_LABELS: dict[str, tuple[str, str]] = {
    "search_articles": ("retrieving", "正在检索公众号文章（约 10–30 秒）…"),
    "get_article": ("reading", "正在阅读文章全文…"),
    "list_articles": ("listing", "正在浏览文章列表…"),
    "list_accounts": ("accounts", "正在查询公众号列表…"),
    "get_knowledge_snapshot": ("snapshot", "正在获取知识库快照…"),
    "get_current_time": ("time", "正在确认当前时间…"),
}


async def get_agent() -> Any:
    global _agent
    if _agent is None:
        async with _agent_lock:
            if _agent is None:
                _agent = await asyncio.to_thread(_build_agent)
    return _agent


def _build_agent() -> Any:
    from campus_agent_core import CampusAgent, get_checkpointer

    return CampusAgent(checkpointer=get_checkpointer())


def _sse(event: str, data: dict) -> dict:
    return {"event": event, "data": json.dumps(data, ensure_ascii=False)}


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
    return str(content or "")


def _to_message(doc: dict) -> BaseMessage:
    content = doc.get("content") or ""
    if doc.get("role") == "user":
        return HumanMessage(content=content)
    if doc.get("role") == "system":
        return SystemMessage(content=content)
    return AIMessage(content=content)


def _collect_sources(messages: list[BaseMessage]) -> list[dict]:
    sources: dict[str, dict] = {}
    for message in messages:
        if not isinstance(message, ToolMessage) or message.name != "search_articles":
            continue
        try:
            payload = json.loads(_text(message.content))
        except (TypeError, ValueError):
            continue
        for item in (payload.get("data") or {}).get("results") or []:
            doc_id = item.get("doc_id") or ""
            if not doc_id or doc_id in sources:
                continue
            sources[doc_id] = {
                "doc_id": doc_id,
                "account": item.get("account") or "",
                "title": item.get("title") or "",
                "publish_time": int(item.get("publish_time") or 0),
                "url": item.get("url") or "",
                "snippet": (item.get("content") or "")[:160],
            }
    return list(sources.values())


def _extract_usage(messages: list[BaseMessage]) -> dict:
    for message in reversed(messages):
        usage = getattr(message, "usage_metadata", None)
        if usage:
            return {
                "prompt_tokens": usage.get("input_tokens", 0),
                "completion_tokens": usage.get("output_tokens", 0),
                "total_tokens": usage.get("total_tokens", 0),
            }
    return {}


async def _build_inputs(session: dict, content: str) -> tuple[dict, str]:
    session_id = str(session["_id"])
    messages: list[BaseMessage] = [HumanMessage(content=content)]
    thread_id = session_id

    if session.get("context_dirty"):
        history = await repo.recent_messages(session_id, 20)
        messages = [_to_message(doc) for doc in history] + messages
        thread_id = f"{session_id}:r{int(time.time())}"
        await repo.update_session(
            session_id, session["user_id"], {"$set": {"context_dirty": False}}
        )

    return (
        {
            "messages": messages,
            "session_id": session_id,
            "user_id": session["user_id"],
            "iteration": 0,
            "tool_trace": [],
        },
        thread_id,
    )


def _title_for(content: str) -> str:
    return " ".join(content.split())[:20] or "新会话"


async def _stream(
    session: dict,
    user_text: str,
    attachments: list[str],
    *,
    record_user: bool = True,
) -> AsyncIterator[dict]:
    session_id = str(session["_id"])
    user_id = session["user_id"]
    semaphore = _semaphores.setdefault(user_id, asyncio.Semaphore(settings.chat_concurrency))

    async with semaphore:
        if record_user:
            await repo.add_message(
                session_id, user_id, "user", user_text, attachments=attachments
            )
        assistant = await repo.add_message(
            session_id, user_id, "assistant", "", status="streaming"
        )
        message_id = str(assistant["_id"])
        _active[session_id] = asyncio.current_task()

        parts: list[str] = []
        tool_trace: list[dict] = []
        started = time.perf_counter()
        last_percent = 0
        token_count = 0

        def progress(step: str, label: str, percent: int) -> dict:
            """生成一条单调不减的进度事件；同一 message_id 内百分比只增不减。"""
            nonlocal last_percent
            value = max(last_percent, min(100, int(percent)))
            last_percent = value
            return _sse(
                "progress",
                {
                    "message_id": message_id,
                    "step": step,
                    "label": label,
                    "percent": value,
                },
            )

        try:
            yield _sse("meta", {"message_id": message_id, "session_id": session_id})
            yield progress("guard", "正在理解你的问题…", 3)
            agent = await get_agent()
            inputs, thread_id = await _build_inputs(session, user_text)
            config = {"configurable": {"thread_id": thread_id}}

            async for mode, data in agent.graph.astream(
                inputs, config, stream_mode=["messages", "updates", "custom"]
            ):
                if mode == "messages":
                    chunk, metadata = data
                    if (metadata or {}).get("langgraph_node") != "agent":
                        continue
                    text = _text(getattr(chunk, "content", ""))
                    if text:
                        parts.append(text)
                        token_count += 1
                        if token_count == 1:
                            yield progress("generating", "正在组织答案…", 72)
                        elif token_count % 20 == 0:
                            yield progress(
                                "generating",
                                "正在组织答案…",
                                min(94, 72 + token_count // 4),
                            )
                        yield _sse("token", {"delta": text})
                    continue

                if mode == "custom":
                    payload = data or {}
                    if isinstance(payload, dict):
                        yield progress(
                            str(payload.get("step") or "working"),
                            str(payload.get("label") or "正在处理…"),
                            int(payload.get("percent") or last_percent),
                        )
                    continue

                for node, update in (data or {}).items():
                    messages = (update or {}).get("messages") or []
                    if node == "agent":
                        for message in messages:
                            for call in getattr(message, "tool_calls", None) or []:
                                name = call.get("name")
                                step, label = TOOL_LABELS.get(
                                    name or "", ("tool", f"正在调用 {name}…")
                                )
                                yield progress(step, label, 22)
                                yield _sse(
                                    "tool",
                                    {
                                        "name": name,
                                        "status": "start",
                                        "args": call.get("args") or {},
                                    },
                                )
                    elif node == "tools":
                        for message in messages:
                            if not isinstance(message, ToolMessage):
                                continue
                            ok = '"ok": true' in _text(message.content)
                            tool_trace.append(
                                {"tool": message.name, "ok": ok}
                            )
                            yield progress("filtering", "已找到相关资料，正在筛选…", 55)
                            yield _sse(
                                "tool",
                                {"name": message.name, "status": "end", "ok": ok},
                            )

            snapshot = await agent.graph.aget_state(config)
            values = snapshot.values or {}
            history = values.get("messages") or []
            answer = "".join(parts)
            if not answer:
                last = history[-1] if history else None
                answer = _text(getattr(last, "content", ""))
                if answer:
                    yield _sse("token", {"delta": answer})

            yield progress("sources", "正在整理引用来源…", 96)
            sources = _collect_sources(history)
            if sources:
                yield _sse(
                    "sources",
                    {"items": sources, "snapshot_date": await repo.latest_publish_date()},
                )

            usage = _extract_usage(history)
            if usage:
                yield _sse("usage", usage)

            await repo.update_message(
                message_id,
                {
                    "$set": {
                        "content": answer,
                        "status": "done",
                        "citations": sources,
                        "tool_trace": tool_trace or (values.get("tool_trace") or []),
                        "token_usage": usage,
                    }
                },
            )
            fields: dict = {
                "message_count": int(session.get("message_count") or 0)
                + (2 if record_user else 1),
                "last_message_at": repo.utcnow(),
            }
            if not (session.get("title") or "").strip():
                fields["title"] = _title_for(user_text)
            await repo.update_session(session_id, user_id, {"$set": fields})

            yield progress("done", "回答完成", 100)
            yield _sse(
                "done",
                {
                    "message_id": message_id,
                    "finish_reason": "stop",
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                },
            )
        except asyncio.CancelledError:
            await _finalize_cancelled(message_id, "".join(parts))
            raise
        except Exception as exc:  # noqa: BLE001 - 流内错误要回传给前端
            await repo.update_message(
                message_id,
                {
                    "$set": {
                        "content": "".join(parts),
                        "status": "failed",
                    }
                },
            )
            yield _sse("error", {"code": "UPSTREAM_ERROR", "message": str(exc)[:300]})
            yield progress("failed", "生成遇到问题", last_percent)
            yield _sse("done", {"message_id": message_id, "finish_reason": "error"})
        finally:
            _active.pop(session_id, None)


async def _finalize_cancelled(message_id: str, partial: str) -> None:
    try:
        await repo.update_message(
            message_id,
            {"$set": {"content": partial, "status": "cancelled"}},
        )
    except Exception:  # noqa: BLE001, S110 - 取消路径不允许再抛错
        pass


async def stream_chat(
    session: dict, content: str, attachments: list[str]
) -> AsyncIterator[dict]:
    async for event in _stream(session, content, attachments):
        yield event


async def stream_regenerate(session: dict, message: dict) -> AsyncIterator[dict]:
    previous = await repo.previous_user_message(message)
    if previous is None:
        raise ValueError("找不到对应的用户消息，无法重新生成")
    async for event in _stream(
        session,
        previous.get("content") or "",
        previous.get("attachments") or [],
        record_user=False,
    ):
        yield event


def request_stop(session_id: str) -> bool:
    task = _active.get(session_id)
    if task is None or task.done():
        return False
    task.cancel()
    return True

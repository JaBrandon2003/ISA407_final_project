"""LangGraph 编排：guard → route → agent ⇄ tools → answer。

对应 PROJECT_GUIDE 2.1：
- 单轮最多 `max_steps` 次工具迭代，超过则强制走 answer 并给出兜底说明；
- 工具调用逐条记录 `{tool, args, ok, latency_ms}` 便于观测；
- 不启用 interrupt（本期无写操作）。
"""

from __future__ import annotations

import time
from typing import Annotated, Any, TypedDict

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from .config import AgentSettings, get_settings
from .progress import emit_progress
from .prompts import (
    CHAT_PROMPT,
    FALLBACK_ANSWER,
    MAX_INPUT_CHARS,
    SYSTEM_PROMPT,
)
from .tools import ALL_TOOLS
from .tools.common import err

GREETINGS = (
    "你好",
    "您好",
    "hi",
    "hello",
    "hey",
    "在吗",
    "谢谢",
    "早上好",
    "中午好",
    "晚上好",
    "你是谁",
    "介绍一下你自己",
)


class AgentState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    session_id: str
    user_id: str
    mode: str
    iteration: int
    tool_trace: list[dict]


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
    return str(content or "")


def _guard(state: AgentState) -> dict:
    emit_progress("guard", "正在理解你的问题…", 5)
    last = state["messages"][-1]
    text = _text(last.content).strip()
    if not text:
        raise ValueError("输入不能为空")
    if len(text) > MAX_INPUT_CHARS:
        raise ValueError(f"输入过长（超过 {MAX_INPUT_CHARS} 字），请分段提问")
    return {}


def _route(state: AgentState) -> dict:
    emit_progress("route", "正在判断是否需要查资料…", 10)
    text = _text(state["messages"][-1].content).strip().lower()
    mode = "chat" if len(text) <= 20 and any(g in text for g in GREETINGS) else "knowledge"
    return {"mode": mode}


def _make_agent(llm: BaseChatModel, max_steps: int):
    bound = llm.bind_tools(ALL_TOOLS)

    def agent(state: AgentState) -> dict:
        iteration = state.get("iteration", 0)
        mode = state.get("mode", "knowledge")
        if iteration == 0:
            emit_progress("planning", "正在规划回答步骤…", 15)
        else:
            emit_progress("organizing", "正在整理检索结果…", 58)
        system = CHAT_PROMPT if mode == "chat" else SYSTEM_PROMPT
        messages: list[AnyMessage] = [SystemMessage(system), *state["messages"]]
        if iteration >= max_steps:
            messages.append(
                SystemMessage("已达到工具调用上限，请基于已有信息直接给出结论，并说明可能不完整。")
            )
        model = llm if mode == "chat" else bound
        response = model.invoke(messages)
        return {"messages": [response], "iteration": iteration + 1}

    return agent


def _execute_tools(state: AgentState) -> dict:
    last = state["messages"][-1]
    calls = getattr(last, "tool_calls", None) or []
    trace = list(state.get("tool_trace") or [])
    tool_map = {tool.name: tool for tool in ALL_TOOLS}
    results: list[ToolMessage] = []

    for call in calls:
        name = call.get("name", "")
        args = call.get("args") or {}
        started = time.perf_counter()
        failed = False
        try:
            tool = tool_map.get(name)
            if tool is None:
                raise ValueError(f"未知工具: {name}")
            content = tool.invoke(args)
            failed = content.strip().startswith('{"ok": false') or '"ok": false' in content
        except Exception as exc:  # noqa: BLE001 - 工具失败要交给模型自行决策
            content = err(f"工具执行失败: {exc}", tool=name)
            failed = True

        trace.append(
            {
                "tool": name,
                "args": args,
                "ok": not failed,
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
        )
        results.append(
            ToolMessage(content=content, tool_call_id=call.get("id", ""), name=name)
        )

    return {"messages": results, "tool_trace": trace}


def _should_continue(state: AgentState) -> str:
    last = state["messages"][-1]
    if getattr(last, "tool_calls", None):
        return "tools"
    return "answer"


def _answer(state: AgentState) -> dict:
    emit_progress("answering", "正在整理引用来源…", 95)
    last = state["messages"][-1]
    if isinstance(last, AIMessage) and not last.tool_calls:
        return {}
    return {"messages": [AIMessage(FALLBACK_ANSWER)]}


def build_graph(
    llm: BaseChatModel,
    checkpointer: Any | None = None,
    *,
    max_steps: int | None = None,
):
    settings = get_settings()
    steps = max_steps or settings.max_steps

    builder = StateGraph(AgentState)
    builder.add_node("guard", _guard)
    builder.add_node("route", _route)
    builder.add_node("agent", _make_agent(llm, steps))
    builder.add_node("tools", _execute_tools)
    builder.add_node("answer", _answer)

    builder.add_edge(START, "guard")
    builder.add_edge("guard", "route")
    builder.add_edge("route", "agent")
    builder.add_conditional_edges(
        "agent", _should_continue, {"tools": "tools", "answer": "answer"}
    )
    builder.add_edge("tools", "agent")
    builder.add_edge("answer", END)
    return builder.compile(checkpointer=checkpointer)


def build_llm(settings: AgentSettings, model: str) -> ChatOpenAI:
    return ChatOpenAI(
        model=model,
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key or "missing",
        temperature=0,
        timeout=60,
        max_retries=1,
        streaming=True,
    )


class CampusAgent:
    """对外入口：一次问答 = 一次 graph 调用（同一 session_id 共享短期记忆）。"""

    def __init__(
        self,
        settings: AgentSettings | None = None,
        checkpointer: Any | None = None,
    ):
        self.settings = settings or get_settings()
        self.checkpointer = checkpointer
        self.llm = build_llm(self.settings, self.settings.llm_model)
        self.graph = build_graph(self.llm, checkpointer)

        self.fallback_graph = None
        if self.settings.llm_model_fallback:
            try:
                fallback_llm = build_llm(self.settings, self.settings.llm_model_fallback)
                self.fallback_graph = build_graph(fallback_llm, checkpointer)
            except Exception:  # noqa: BLE001
                self.fallback_graph = None

    def chat(
        self,
        message: str,
        session_id: str = "default",
        user_id: str = "anonymous",
    ) -> dict:
        text = (message or "").strip()
        if not text:
            raise ValueError("消息不能为空")

        payload = {
            "messages": [HumanMessage(content=text)],
            "session_id": session_id,
            "user_id": user_id,
            "iteration": 0,
            "tool_trace": [],
        }
        config = {"configurable": {"thread_id": session_id}}

        used = self.settings.llm_model
        try:
            state = self.graph.invoke(payload, config)
        except Exception as primary_error:
            if self.fallback_graph is None:
                raise
            used = self.settings.llm_model_fallback
            state = self.fallback_graph.invoke(payload, config)
            del primary_error

        return {
            "answer": _text(state["messages"][-1].content),
            "session_id": session_id,
            "model": used,
            "tool_trace": state.get("tool_trace") or [],
            "iterations": state.get("iteration", 0),
        }

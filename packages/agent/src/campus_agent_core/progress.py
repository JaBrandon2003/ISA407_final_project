"""节点级进度：通过 LangGraph custom stream 向网关推送“正在做什么 / 大概几成”。

约定：
- `percent` 为 0-100 的整数，网关会再做一次单调收敛，节点侧不必关心并发；
- 进度只是观测信息，任何异常都必须静默吞掉，不能影响问答主链路。
"""

from __future__ import annotations

from typing import Any

try:  # LangGraph >= 0.2 提供 get_stream_writer
    from langgraph.config import get_stream_writer
except Exception:  # pragma: no cover - 老版本降级为无进度
    get_stream_writer = None  # type: ignore[assignment]


def emit_progress(step: str, label: str, percent: int, **detail: Any) -> None:
    """在节点内部写一条进度事件；writer 不可用时静默返回。"""
    if get_stream_writer is None:
        return
    try:
        writer = get_stream_writer()
        if writer is None:
            return
        payload: dict[str, Any] = {
            "step": step,
            "label": label,
            "percent": int(percent),
        }
        if detail:
            payload["detail"] = detail
        writer(payload)
    except Exception:  # noqa: BLE001, S110 - 进度失败不能影响主链路
        pass

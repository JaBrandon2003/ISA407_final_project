"""会话导出：Markdown（带引用脚注）与 JSON。"""

from __future__ import annotations

import json
from datetime import UTC, datetime


def _time(ts: int) -> str:
    if not ts:
        return ""
    return datetime.fromtimestamp(int(ts), UTC).strftime("%Y-%m-%d")


def to_markdown(session: dict, messages: list[dict]) -> str:
    lines = [
        f"# {session.get('title') or '会话导出'}",
        "",
        f"- 会话 ID：{session['_id']}",
        f"- 导出时间：{datetime.now(UTC).strftime('%Y-%m-%d %H:%M:%S')} UTC",
        "",
        "---",
        "",
    ]

    footnotes: list[tuple[int, dict]] = []
    for message in messages:
        role = "用户" if message.get("role") == "user" else "助手"
        lines.append(f"### {role}")
        lines.append("")
        content = (message.get("content") or "").strip() or "（空）"
        markers = []
        for citation in message.get("citations") or []:
            footnotes.append((len(footnotes) + 1, citation))
            markers.append(f"[{len(footnotes)}]")
        if markers:
            content += "\n\n来源：" + " ".join(markers)
        lines.extend([content, ""])

    if footnotes:
        lines.extend(["---", "", "### 引用来源", ""])
        for index, citation in footnotes:
            lines.append(
                f"[{index}] {citation.get('account') or '公众号'}《{citation.get('title') or ''}》"
                f" {_time(citation.get('publish_time') or 0)} {citation.get('url') or ''}"
            )
    return "\n".join(lines).strip() + "\n"


def to_json(session: dict, messages: list[dict]) -> str:
    payload = {
        "session": {
            "id": str(session["_id"]),
            "title": session.get("title"),
            "message_count": session.get("message_count"),
            "created_at": session.get("created_at"),
        },
        "messages": [
            {
                "id": str(message["_id"]),
                "role": message.get("role"),
                "content": message.get("content") or "",
                "status": message.get("status"),
                "seq": message.get("seq"),
                "citations": message.get("citations") or [],
                "tool_trace": message.get("tool_trace") or [],
                "created_at": message.get("created_at"),
            }
            for message in messages
        ],
    }
    return json.dumps(payload, ensure_ascii=False, default=str, indent=2)

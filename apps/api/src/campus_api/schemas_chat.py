"""会话 / 消息 / 文件 请求响应模型。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class SessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=50)


class SessionUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=50)


class SessionOut(BaseModel):
    id: str
    title: str
    status: str
    message_count: int
    last_message_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class SessionListOut(BaseModel):
    items: list[SessionOut]
    next_cursor: str | None = None


class AttachmentIn(BaseModel):
    file_id: str


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    stream: bool = True
    attachments: list[str] = Field(default_factory=list)
    regenerate_from: str | None = None


class MessageUpdate(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class MessageOut(BaseModel):
    id: str
    session_id: str
    role: Literal["user", "assistant", "system"]
    content: str
    status: str
    seq: int
    attachments: list[Any] = Field(default_factory=list)
    citations: list[Any] = Field(default_factory=list)
    tool_trace: list[Any] = Field(default_factory=list)
    token_usage: dict[str, Any] = Field(default_factory=dict)
    created_at: str | None = None


class MessageListOut(BaseModel):
    items: list[MessageOut]
    next_cursor: str | None = None


class FileOut(BaseModel):
    id: str
    name: str
    size: int
    mime: str
    kind: str
    status: str
    url: str
    created_at: str | None = None


class StopOut(BaseModel):
    stopped: bool

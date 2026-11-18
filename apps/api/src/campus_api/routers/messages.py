"""消息 API：列表、发送（SSE / 非流式）、删除、编辑、重新生成、纯文本。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sse_starlette.sse import EventSourceResponse

from campus_api import chat_service
from campus_api import repositories as repo
from campus_api.schemas_chat import (
    MessageCreate,
    MessageListOut,
    MessageOut,
    MessageUpdate,
)
from campus_api.security import current_user

router = APIRouter(prefix="/api/v1", tags=["messages"])


async def _session_or_404(session_id: str, user_id: str) -> dict:
    session = await repo.get_session(session_id, user_id)
    if session is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return session


async def _message_or_404(message_id: str, user_id: str) -> dict:
    message = await repo.get_message(message_id, user_id)
    if message is None:
        raise HTTPException(status_code=404, detail="消息不存在")
    return message


@router.get("/sessions/{session_id}/messages", response_model=MessageListOut)
async def list_messages(
    session_id: str,
    cursor: str | None = None,
    limit: int = Query(default=30, ge=1, le=100),
    user_id: str = Depends(current_user),
) -> MessageListOut:
    await _session_or_404(session_id, user_id)
    try:
        docs, next_cursor = await repo.list_messages(session_id, cursor, limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return MessageListOut(
        items=[MessageOut(**repo.message_view(doc)) for doc in docs],
        next_cursor=next_cursor,
    )


@router.post("/sessions/{session_id}/messages")
async def send_message(
    session_id: str,
    payload: MessageCreate,
    user_id: str = Depends(current_user),
):
    session = await _session_or_404(session_id, user_id)

    if payload.regenerate_from:
        message = await _message_or_404(payload.regenerate_from, user_id)
        if str(message["session_id"]) != session_id:
            raise HTTPException(status_code=400, detail="消息不属于该会话")
        stream = chat_service.stream_regenerate(session, message)
    else:
        stream = chat_service.stream_chat(
            session, payload.content, payload.attachments
        )

    if payload.stream:
        return EventSourceResponse(stream, ping=15)

    async for _ in stream:
        pass
    docs, _ = await repo.list_messages(session_id, None, 1)
    if not docs:
        raise HTTPException(status_code=500, detail="生成失败，未产生消息")
    return MessageOut(**repo.message_view(docs[-1]))


@router.get("/messages/{message_id}/plain", response_class=PlainTextResponse)
async def message_plain(
    message_id: str, user_id: str = Depends(current_user)
) -> PlainTextResponse:
    message = await _message_or_404(message_id, user_id)
    return PlainTextResponse(message.get("content") or "")


@router.patch("/messages/{message_id}", response_model=MessageOut)
async def edit_message(
    message_id: str, payload: MessageUpdate, user_id: str = Depends(current_user)
) -> MessageOut:
    message = await _message_or_404(message_id, user_id)
    if message.get("role") != "user":
        raise HTTPException(status_code=400, detail="只能编辑用户消息")
    doc = await repo.update_message(
        message_id, {"$set": {"content": payload.content, "updated_at": repo.utcnow()}}
    )
    await repo.touch_session(str(message["session_id"]), context_dirty=True)
    return MessageOut(**repo.message_view(doc or message))


@router.delete("/messages/{message_id}", status_code=204)
async def delete_message(message_id: str, user_id: str = Depends(current_user)):
    message = await repo.soft_delete_message(message_id, user_id)
    if message is None:
        raise HTTPException(status_code=404, detail="消息不存在")


@router.post("/messages/{message_id}:regenerate")
async def regenerate_message(
    message_id: str, user_id: str = Depends(current_user)
):
    message = await _message_or_404(message_id, user_id)
    if message.get("role") != "assistant":
        raise HTTPException(status_code=400, detail="只能重新生成助手回复")
    if await repo.previous_user_message(message) is None:
        raise HTTPException(status_code=400, detail="找不到对应的用户消息")
    session = await _session_or_404(str(message["session_id"]), user_id)
    return EventSourceResponse(
        chat_service.stream_regenerate(session, message), ping=15
    )

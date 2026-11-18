"""会话 API：创建、列表、详情、重命名、删除、归档、导出、fork、停止生成。"""

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from campus_api import chat_service, export_service
from campus_api import repositories as repo
from campus_api.schemas_chat import (
    SessionCreate,
    SessionListOut,
    SessionOut,
    SessionUpdate,
    StopOut,
)
from campus_api.security import current_user

router = APIRouter(prefix="/api/v1", tags=["sessions"])


async def _session_or_404(session_id: str, user_id: str) -> dict:
    session = await repo.get_session(session_id, user_id)
    if session is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return session


@router.post("/sessions", response_model=SessionOut, status_code=201)
async def create_session(
    payload: SessionCreate | None = None, user_id: str = Depends(current_user)
) -> SessionOut:
    doc = await repo.create_session(user_id, payload.title if payload else None)
    return SessionOut(**repo.session_view(doc))


@router.get("/sessions", response_model=SessionListOut)
async def list_sessions(
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    q: str | None = None,
    user_id: str = Depends(current_user),
) -> SessionListOut:
    try:
        docs, next_cursor = await repo.list_sessions(user_id, cursor, limit, q)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SessionListOut(
        items=[SessionOut(**repo.session_view(doc)) for doc in docs],
        next_cursor=next_cursor,
    )


@router.get("/sessions/{session_id}", response_model=SessionOut)
async def get_session(session_id: str, user_id: str = Depends(current_user)) -> SessionOut:
    return SessionOut(**repo.session_view(await _session_or_404(session_id, user_id)))


@router.patch("/sessions/{session_id}", response_model=SessionOut)
async def rename_session(
    session_id: str, payload: SessionUpdate, user_id: str = Depends(current_user)
) -> SessionOut:
    doc = await repo.update_session(
        session_id, user_id, {"$set": {"title": payload.title, "updated_at": repo.utcnow()}}
    )
    if doc is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return SessionOut(**repo.session_view(doc))


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(session_id: str, user_id: str = Depends(current_user)) -> Response:
    files = await repo.delete_session(session_id, user_id)
    if files is None:
        raise HTTPException(status_code=404, detail="会话不存在")

    from campus_api.file_service import delete_object

    for file_doc in files:
        await asyncio.to_thread(delete_object, file_doc.get("storage_key") or "")
    return Response(status_code=204)


@router.post("/sessions/{session_id}:archive", response_model=SessionOut)
async def archive_session(
    session_id: str, user_id: str = Depends(current_user)
) -> SessionOut:
    doc = await repo.update_session(
        session_id,
        user_id,
        {"$set": {"status": "archived", "updated_at": repo.utcnow()}},
    )
    if doc is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return SessionOut(**repo.session_view(doc))


@router.get("/sessions/{session_id}/export")
async def export_session(
    session_id: str,
    format: Literal["md", "json"] = Query(default="md"),
    user_id: str = Depends(current_user),
) -> StreamingResponse:
    session = await _session_or_404(session_id, user_id)
    messages = await repo.all_messages(session_id)
    if format == "json":
        body = export_service.to_json(session, messages)
        media_type, suffix = "application/json", "json"
    else:
        body = export_service.to_markdown(session, messages)
        media_type, suffix = "text/markdown; charset=utf-8", "md"

    filename = f"session-{session_id}.{suffix}"
    return StreamingResponse(
        iter([body.encode("utf-8")]),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/sessions/{session_id}:fork", response_model=SessionOut, status_code=201)
async def fork_session(session_id: str, user_id: str = Depends(current_user)) -> SessionOut:
    session = await _session_or_404(session_id, user_id)
    doc = await repo.clone_session(session, user_id)
    return SessionOut(**repo.session_view(doc))


@router.post("/sessions/{session_id}:stop", response_model=StopOut)
async def stop_session(session_id: str, user_id: str = Depends(current_user)) -> StopOut:
    await _session_or_404(session_id, user_id)
    return StopOut(stopped=chat_service.request_stop(session_id))

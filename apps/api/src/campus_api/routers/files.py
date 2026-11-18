"""文件 API：上传、元数据、内容回传、删除。"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response, StreamingResponse

from campus_api import file_service
from campus_api import repositories as repo
from campus_api.config import settings
from campus_api.schemas_chat import FileOut
from campus_api.security import current_user

router = APIRouter(prefix="/api/v1", tags=["files"])


@router.post("/files", response_model=FileOut, status_code=201)
async def upload_file(
    file: UploadFile = File(...),  # noqa: B008 - FastAPI 依赖注入写法
    kind: str = Form(default="image"),
    session_id: str | None = Form(default=None),
    x_admin_token: str | None = Header(default=None),
    user_id: str = Depends(current_user),
) -> FileOut:
    if kind not in {"image", "doc"}:
        raise HTTPException(status_code=400, detail="kind 只能是 image 或 doc")
    if kind == "doc" and (
        not settings.admin_token or x_admin_token != settings.admin_token
    ):
        raise HTTPException(status_code=403, detail="文档入库仅管理端可用")

    doc = await file_service.upload(user_id, file, kind, session_id)
    return FileOut(**repo.file_view(doc))


@router.get("/files/{file_id}", response_model=FileOut)
async def get_file(file_id: str, user_id: str = Depends(current_user)) -> FileOut:
    doc = await repo.get_file(file_id, user_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileOut(**repo.file_view(doc))


@router.get("/files/{file_id}/content")
async def file_content(file_id: str, user_id: str = Depends(current_user)):
    doc = await repo.get_file(file_id, user_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="文件不存在")
    body, media_type = await file_service.open_stream(doc)
    return StreamingResponse(body.iter_chunks(chunk_size=64 * 1024), media_type=media_type)


@router.delete("/files/{file_id}", status_code=204)
async def delete_file(file_id: str, user_id: str = Depends(current_user)) -> Response:
    doc = await repo.delete_file(file_id, user_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="文件不存在")
    await asyncio.to_thread(file_service.delete_object, doc.get("storage_key") or "")
    return Response(status_code=204)

"""文件服务：校验、去重、上传到 SeaweedFS（S3 兼容）、流式回传。"""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile

from campus_api import repositories as repo
from campus_api.config import settings
from campus_api.db import get_s3

IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}
DOC_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".md": "text/markdown",
}


def _sniff(head: bytes) -> str | None:
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"GIF8"):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"%PDF"):
        return "application/pdf"
    if head.startswith(b"PK\x03\x04"):
        return "zip"
    return None


def ensure_bucket() -> None:
    s3 = get_s3()
    try:
        s3.head_bucket(Bucket=settings.s3_bucket_files)
    except Exception:  # noqa: BLE001 - 不存在则创建
        s3.create_bucket(Bucket=settings.s3_bucket_files)


def delete_object(storage_key: str) -> None:
    try:
        get_s3().delete_object(Bucket=settings.s3_bucket_files, Key=storage_key)
    except Exception:  # noqa: BLE001, S110 - 删除幂等
        pass


async def upload(
    user_id: str,
    upload: UploadFile,
    kind: str = "image",
    session_id: str | None = None,
) -> dict:
    filename = upload.filename or "upload"
    ext = Path(filename).suffix.lower()

    allowed = IMAGE_TYPES if kind == "image" else DOC_TYPES
    if ext not in allowed:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型: {ext or '无扩展名'}")
    mime = allowed[ext]

    data = await upload.read()
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"文件超过 {settings.max_upload_bytes // 1024 // 1024}MB 上限",
        )
    if not data:
        raise HTTPException(status_code=400, detail="文件为空")

    sniffed = _sniff(data[:16])
    expected_zip = mime == DOC_TYPES[".docx"]
    if sniffed != mime and not (expected_zip and sniffed == "zip"):
        raise HTTPException(status_code=400, detail="文件内容与扩展名不匹配")

    if session_id:
        used = await repo.session_upload_bytes(session_id)
        if used + len(data) > settings.session_upload_limit:
            raise HTTPException(status_code=413, detail="会话附件总量超出 200MB 上限")

    sha256 = hashlib.sha256(data).hexdigest()
    existing = await repo.get_file_by_sha(user_id, sha256)
    if existing is not None:
        return existing

    storage_key = f"uploads/{uuid4().hex}{ext}"
    await asyncio.to_thread(
        get_s3().put_object,
        Bucket=settings.s3_bucket_files,
        Key=storage_key,
        Body=data,
        ContentType=mime,
    )

    return await repo.add_file(
        {
            "user_id": user_id,
            "session_id": repo.to_oid(session_id) if session_id else None,
            "name": filename,
            "mime": mime,
            "size": len(data),
            "storage_key": storage_key,
            "sha256": sha256,
            "kind": kind,
            "status": "uploaded",
        }
    )


async def open_stream(file_doc: dict):
    """返回 (S3 body, content_type)；调用方负责 StreamingResponse。"""
    response = await asyncio.to_thread(
        get_s3().get_object,
        Bucket=settings.s3_bucket_files,
        Key=file_doc["storage_key"],
    )
    return response["Body"], file_doc.get("mime") or "application/octet-stream"

"""文章管理 API：入库、批量入库、状态、列表、删除、重建索引。"""

from __future__ import annotations

import asyncio
import io
import json
import uuid
import zipfile
from datetime import UTC, datetime

from campus_rag.ingest import hash_id
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from pydantic import ValidationError

from campus_api import db, metrics
from campus_api.security import current_user
from campus_api.schemas import (
    ArticleIngestRequest,
    ArticleListItem,
    ArticleListResponse,
    ArticleStatus,
    BatchAccepted,
    IngestAccepted,
)
from campus_api.services import get_ingestor
from campus_api.utils import (
    coerce_timestamp,
    decode_text,
    parse_publish_after,
    split_title_body,
)

router = APIRouter(prefix="/v1", tags=["articles"])

# account / publish_time 缺失时的兜底默认值
DEFAULT_ACCOUNT = ""
DEFAULT_PUBLISH_TIME = 0

# 单个 zip 最多处理的 json 文件数，避免误传大包打爆内存
MAX_BATCH_MEMBERS = 5000

_INGEST_OPENAPI = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {"schema": ArticleIngestRequest.model_json_schema()},
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "title": {"type": "string"},
                        "url": {"type": "string"},
                        "account": {"type": "string"},
                        "publish_time": {"type": "integer"},
                    },
                    "required": ["file"],
                }
            },
        },
    }
}


def _now() -> datetime:
    return datetime.now(UTC)


def _articles():
    return db.get_db()["articles"]


# ---------------------------------------------------------------------------
# 后台任务
# ---------------------------------------------------------------------------


async def _run_single_ingest(
    doc_id: str,
    title: str,
    text: str,
    url: str,
    account: str,
    publish_time: int,
) -> None:
    try:
        result = await asyncio.to_thread(
            get_ingestor().ingest,
            title,
            text,
            url=url,
            account=account,
            publish_time=publish_time,
            doc_id=doc_id,
        )
        await _articles().update_one(
            {"_id": doc_id},
            {
                "$set": {
                    "status": "ready",
                    "num_chunks": result.num_chunks,
                    "error": None,
                    "updated_at": _now(),
                }
            },
        )
        metrics.inc("campus_ingest_articles_total", result="ok")
    except Exception as exc:  # noqa: BLE001 - 后台任务需把失败写回状态
        await _articles().update_one(
            {"_id": doc_id},
            {
                "$set": {
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}"[:500],
                    "updated_at": _now(),
                }
            },
        )
        metrics.inc("campus_ingest_articles_total", result="failed")


async def _run_batch(task_id: str, items: list[dict]) -> None:
    tasks = db.get_db()["ingest_tasks"]
    articles = _articles()
    done = failed = 0

    for item in items:
        title: str = item["title"]
        text: str = item["text"]
        url: str = item.get("url") or ""
        account: str = item.get("account") or DEFAULT_ACCOUNT
        publish_time: int = item.get("publish_time") or DEFAULT_PUBLISH_TIME
        doc_id: str = item.get("doc_id") or ""

        if not doc_id:
            existing = await articles.find_one(
                {"title": title},
                {"_id": 1, "url": 1, "account": 1, "publish_time": 1},
            )
            if existing:
                doc_id = str(existing["_id"])
                url = url or existing.get("url") or ""
                account = account or existing.get("account") or DEFAULT_ACCOUNT
                publish_time = (
                    publish_time or existing.get("publish_time") or DEFAULT_PUBLISH_TIME
                )
            else:
                doc_id = hash_id(url or title, text[:500])

        await articles.update_one(
            {"_id": doc_id},
            {"$set": {"status": "processing", "title": title, "updated_at": _now()}},
            upsert=True,
        )
        try:
            result = await asyncio.to_thread(
                get_ingestor().ingest,
                title,
                text,
                url=url,
                account=account,
                publish_time=publish_time,
                doc_id=doc_id,
            )
            await articles.update_one(
                {"_id": doc_id},
                {
                    "$set": {
                        "status": "ready",
                        "num_chunks": result.num_chunks,
                        "error": None,
                        "updated_at": _now(),
                    }
                },
            )
            done += 1
        except Exception as exc:  # noqa: BLE001
            await articles.update_one(
                {"_id": doc_id},
                {
                    "$set": {
                        "status": "failed",
                        "error": f"{type(exc).__name__}: {exc}"[:500],
                        "updated_at": _now(),
                    }
                },
            )
            failed += 1

        await tasks.update_one(
            {"_id": task_id},
            {"$set": {"done": done, "failed": failed, "updated_at": _now()}},
        )

    await tasks.update_one(
        {"_id": task_id},
        {
            "$set": {
                "status": "ready" if failed == 0 else "partial",
                "done": done,
                "failed": failed,
                "updated_at": _now(),
            }
        },
    )


# ---------------------------------------------------------------------------
# 入库
# ---------------------------------------------------------------------------


@router.post(
    "/articles:ingest",
    response_model=IngestAccepted,
    status_code=202,
    openapi_extra=_INGEST_OPENAPI,
)
async def ingest_article(request: Request, background: BackgroundTasks, user_id: str = Depends(current_user)) -> IngestAccepted:
    """单篇入库：JSON（纯文本）或 multipart/form-data（txt 文件）。"""
    content_type = request.headers.get("content-type", "")

    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(status_code=422, detail="multipart 请求必须包含 file 字段")
        text = decode_text(await upload.read())
        title = str(form.get("title") or "").strip()
        if not title:
            title, text = split_title_body(text)
        url = str(form.get("url") or "").strip()
        account = str(form.get("account") or "").strip() or DEFAULT_ACCOUNT
        try:
            publish_time = int(form.get("publish_time") or 0)
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail="publish_time 必须为整数时间戳") from None
    else:
        try:
            payload = ArticleIngestRequest(**await request.json())
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=exc.errors()) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=422, detail="请求体必须是 JSON 或 multipart/form-data"
            ) from exc
        title, text = payload.title, payload.text
        url, account = payload.url, payload.account or DEFAULT_ACCOUNT
        publish_time = payload.publish_time or DEFAULT_PUBLISH_TIME

    title = title.strip()
    if not title or not text.strip():
        raise HTTPException(status_code=422, detail="标题与正文不能为空")

    doc_id = hash_id(url or title, text[:500])
    task_id = uuid.uuid4().hex[:16]
    await _articles().update_one(
        {"_id": doc_id},
        {
            "$set": {
                "article_id": doc_id,
                "task_id": task_id,
                "title": title,
                "url": url,
                "account": account,
                "publish_time": publish_time,
                "status": "processing",
                "error": None,
                "updated_at": _now(),
            }
        },
        upsert=True,
    )
    background.add_task(_run_single_ingest, doc_id, title, text, url, account, publish_time)
    return IngestAccepted(doc_id=doc_id, task_id=task_id)


def _parse_zip(raw: bytes) -> tuple[list[dict], int]:
    """解析 zip：包内每个 json 转成入库条目，返回 (条目列表, 跳过文件数)。"""
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise HTTPException(status_code=422, detail=f"不是有效的 zip 文件: {exc}") from exc

    items: list[dict] = []
    skipped = 0
    with archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            if not info.filename.lower().endswith(".json") or len(items) >= MAX_BATCH_MEMBERS:
                skipped += 1
                continue
            try:
                payload = json.loads(archive.read(info).decode("utf-8-sig"))
            except Exception:  # noqa: BLE001 - 单个坏文件不影响整批
                skipped += 1
                continue
            if not isinstance(payload, dict):
                skipped += 1
                continue

            title = str(payload.get("title") or "").strip()
            content = str(payload.get("content") or payload.get("text") or "").strip()
            if not title or not content:
                skipped += 1
                continue

            items.append(
                {
                    "title": title,
                    "text": content,
                    "url": str(payload.get("url") or "").strip(),
                    "account": str(payload.get("account") or "").strip() or DEFAULT_ACCOUNT,
                    "publish_time": coerce_timestamp(payload.get("publish_time")),
                }
            )
    return items, skipped


@router.post("/articles:batch-ingest", response_model=BatchAccepted, status_code=202)
async def batch_ingest(
    background: BackgroundTasks,
    file: UploadFile = File(..., description="zip 包，解压后为若干 json 文件"),  # noqa: B008 - FastAPI 依赖注入写法
    user_id: str = Depends(current_user),
) -> BatchAccepted:
    """批量入库：上传 zip，包内每个 json 为 `{title, account, content, publish_time, url?}`。"""
    items, skipped = _parse_zip(await file.read())
    if not items:
        raise HTTPException(
            status_code=422,
            detail=f"zip 内没有可入库的 json（缺少 title/content），已跳过 {skipped} 个文件",
        )

    task_id = uuid.uuid4().hex[:16]
    await db.get_db()["ingest_tasks"].insert_one(
        {
            "_id": task_id,
            "type": "batch",
            "total": len(items),
            "done": 0,
            "failed": 0,
            "status": "processing",
            "created_at": _now(),
            "updated_at": _now(),
        }
    )
    background.add_task(_run_batch, task_id, items)
    return BatchAccepted(task_id=task_id, accepted=len(items), skipped=skipped)


# ---------------------------------------------------------------------------
# 查询 / 删除 / 重建
# ---------------------------------------------------------------------------


@router.get("/articles", response_model=ArticleListResponse)
async def list_articles(
    account: str | None = Query(default=None, description="按公众号过滤"),
    publish_after: str | None = Query(default=None, description="发布时间下限，ISO 日期或 Unix 秒"),
    cursor: str | None = Query(default=None, description="上一页返回的 next_cursor"),
    limit: int = Query(default=20, ge=1, le=100),
    user_id: str = Depends(current_user),
) -> ArticleListResponse:
    query: dict = {}
    if account:
        query["account"] = account
    after = parse_publish_after(publish_after)
    if after is not None:
        query["publish_time"] = {"$gte": after}
    if cursor:
        query["_id"] = {"$gt": cursor}

    docs = [
        doc
        async for doc in _articles().find(query, {"text": 0}).sort("_id", 1).limit(limit + 1)
    ]
    has_more = len(docs) > limit
    docs = docs[:limit]

    items = [
        ArticleListItem(
            doc_id=str(doc.get("article_id") or doc["_id"]),
            title=doc.get("title") or "",
            account=doc.get("account") or DEFAULT_ACCOUNT,
            publish_time=int(doc.get("publish_time") or DEFAULT_PUBLISH_TIME),
            num_chunks=int(doc.get("num_chunks") or 0),
            status=doc.get("status") or "ready",
            url=doc.get("url") or "",
        )
        for doc in docs
    ]
    return ArticleListResponse(
        items=items, next_cursor=str(docs[-1]["_id"]) if has_more and docs else None
    )


@router.get("/articles/{doc_id}", response_model=ArticleStatus)
async def get_article(doc_id: str, user_id: str = Depends(current_user)) -> ArticleStatus:
    doc = await _articles().find_one({"_id": doc_id}, {"text": 0})
    if doc is None:
        raise HTTPException(status_code=404, detail=f"文章不存在: {doc_id}")
    return ArticleStatus(
        doc_id=str(doc.get("article_id") or doc["_id"]),
        status=doc.get("status") or "ready",
        chunk_count=int(doc.get("num_chunks") or 0),
        title=doc.get("title") or "",
        account=doc.get("account") or DEFAULT_ACCOUNT,
        publish_time=int(doc.get("publish_time") or DEFAULT_PUBLISH_TIME),
        url=doc.get("url") or "",
        error=doc.get("error"),
    )


@router.delete("/articles/{doc_id}", status_code=204)
async def delete_article(doc_id: str, user_id: str = Depends(current_user)) -> Response:
    doc = await _articles().find_one({"_id": doc_id}, {"_id": 1})
    if doc is None:
        raise HTTPException(status_code=404, detail=f"文章不存在: {doc_id}")

    def _delete_chunks() -> None:
        ingestor = get_ingestor()
        ingestor.milvus.delete(
            collection_name=ingestor.settings.milvus_collection,
            filter=f'doc_id == "{doc_id}"',
        )

    try:
        await asyncio.to_thread(_delete_chunks)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Milvus 删除失败: {exc}") from exc

    await _articles().delete_one({"_id": doc_id})
    metrics.inc("campus_article_deleted_total")
    return Response(status_code=204)


@router.post("/articles/{doc_id}:reindex", response_model=IngestAccepted, status_code=202)
async def reindex_article(doc_id: str, background: BackgroundTasks, user_id: str = Depends(current_user)) -> IngestAccepted:
    doc = await _articles().find_one({"_id": doc_id})
    if doc is None:
        raise HTTPException(status_code=404, detail=f"文章不存在: {doc_id}")

    text = doc.get("text") or ""
    if not text.strip():
        raise HTTPException(status_code=422, detail="该文章没有可重建的正文")

    title = doc.get("title") or doc_id
    url = doc.get("url") or ""
    account = doc.get("account") or DEFAULT_ACCOUNT
    publish_time = int(doc.get("publish_time") or DEFAULT_PUBLISH_TIME)
    task_id = uuid.uuid4().hex[:16]

    await _articles().update_one(
        {"_id": doc_id},
        {
            "$set": {
                "task_id": task_id,
                "status": "processing",
                "error": None,
                "updated_at": _now(),
            }
        },
    )
    background.add_task(_run_single_ingest, doc_id, title, text, url, account, publish_time)
    return IngestAccepted(doc_id=doc_id, task_id=task_id)

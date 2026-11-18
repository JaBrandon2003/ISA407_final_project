"""知识库检索类工具（全部只读）。"""

from __future__ import annotations

from datetime import datetime
from urllib.parse import urlencode

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from ..config import get_settings
from .common import err, http_json, mongo_db, ok

MAX_ARTICLE_CHARS = 6000


def _date(ts: int) -> str:
    if not ts:
        return ""
    try:
        return datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d")
    except (OverflowError, OSError, ValueError):
        return ""


class SearchArgs(BaseModel):
    query: str = Field(..., description="自然语言检索问题，例如「奖学金申请条件」")
    account: str | None = Field(default=None, description="只检索某个公众号，如「西交利物浦大学」")
    publish_after: str | None = Field(
        default=None, description="发布时间下限，ISO 日期如 2026-01-01"
    )


@tool("search_articles", args_schema=SearchArgs)
def search_articles(
    query: str,
    account: str | None = None,
    publish_after: str | None = None,
) -> str:
    """语义检索校园公众号文章，返回最相关的 3 个片段。

    什么时候用：任何需要依据校园公众号内容回答的问题（通知、政策、活动、奖学金等）。
    什么时候不要用：闲聊、寒暄、或问题与校园资讯无关时。
    返回：{ok, data: {query, count, results: [{doc_id, chunk_id, title, account,
    publish_time, publish_date, url, content, score}]}}
    注意：results 里的 publish_time 是 Unix 秒，判断是否过期请配合 get_current_time。
    """
    payload: dict = {"query": query, "top_k": 10, "final_k": 3, "use_rerank": True}
    filters: dict = {}
    if account:
        filters["account"] = [account]
    if publish_after:
        filters["publish_after"] = publish_after
    if filters:
        payload["filters"] = filters

    try:
        data = http_json(
            "POST", "/v1/search", payload, timeout=get_settings().search_timeout
        )
    except Exception as exc:  # noqa: BLE001
        return err(f"检索服务不可用: {exc}", query=query)

    results = [
        {
            "doc_id": item.get("doc_id", ""),
            "chunk_id": item.get("chunk_id", ""),
            "title": item.get("title", ""),
            "account": item.get("account", ""),
            "publish_time": item.get("publish_time", 0),
            "publish_date": _date(item.get("publish_time", 0)),
            "url": item.get("url", ""),
            "content": item.get("content", ""),
            "score": round(float(item.get("score", 0)), 4),
        }
        for item in data.get("results", [])
    ]
    return ok(
        {"query": query, "count": len(results), "results": results},
        degraded=bool((data.get("rerank") or {}).get("degraded")),
    )


class GetArticleArgs(BaseModel):
    doc_id: str = Field(..., description="文章 ID，来自 search_articles / list_articles 返回的 doc_id")


@tool("get_article", args_schema=GetArticleArgs)
def get_article(doc_id: str) -> str:
    """按 doc_id 读取文章全文（长文会截断并标记 truncated）。

    什么时候用：检索片段不足以回答、需要看上下文或完整条款时。
    什么时候不要用：还没有 doc_id，或片段已足够回答时（全文很费 token）。
    返回：{ok, data: {doc_id, title, account, publish_time, publish_date, url, text, truncated}}
    """
    doc = mongo_db()["articles"].find_one({"_id": doc_id})
    if doc is None:
        return err(f"文章不存在: {doc_id}", doc_id=doc_id)

    text = doc.get("text") or ""
    truncated = len(text) > MAX_ARTICLE_CHARS
    if truncated:
        text = text[:MAX_ARTICLE_CHARS]
    return ok(
        {
            "doc_id": doc_id,
            "title": doc.get("title") or "",
            "account": doc.get("account") or "",
            "publish_time": int(doc.get("publish_time") or 0),
            "publish_date": _date(doc.get("publish_time") or 0),
            "url": doc.get("url") or "",
            "text": text,
            "truncated": truncated,
        }
    )


class ListArticlesArgs(BaseModel):
    account: str | None = Field(default=None, description="按公众号过滤")
    publish_after: str | None = Field(default=None, description="ISO 日期，如 2026-01-01")
    limit: int = Field(default=20, ge=1, le=50, description="返回条数")


@tool("list_articles", args_schema=ListArticlesArgs)
def list_articles(
    account: str | None = None,
    publish_after: str | None = None,
    limit: int = 20,
) -> str:
    """按公众号 / 时间列出已收录文章（不做语义检索，按文章 ID 排序）。

    什么时候用：用户想看"某个公众号最近发了什么"、"最近有哪些通知"。
    什么时候不要用：有明确问题需要语义匹配时（用 search_articles）。
    返回：{ok, data: {count, items: [{doc_id, title, account, publish_date, url}]}}
    """
    params: dict = {"limit": limit}
    if account:
        params["account"] = account
    if publish_after:
        params["publish_after"] = publish_after

    try:
        data = http_json("GET", f"/v1/articles?{urlencode(params)}")
    except Exception as exc:  # noqa: BLE001
        return err(f"文章列表服务不可用: {exc}")

    items = [
        {
            "doc_id": item.get("doc_id", ""),
            "title": item.get("title", ""),
            "account": item.get("account", ""),
            "publish_date": _date(item.get("publish_time", 0)),
            "url": item.get("url", ""),
        }
        for item in data.get("items", [])
    ]
    return ok({"count": len(items), "items": items, "next_cursor": data.get("next_cursor")})


class KnowledgeSnapshotArgs(BaseModel):
    pass


@tool("get_knowledge_snapshot", args_schema=KnowledgeSnapshotArgs)
def get_knowledge_snapshot() -> str:
    """返回知识库快照信息：文章总数、公众号数、最新发布时间。

    什么时候用：用户问"你的信息是最新的吗"、"这些资料什么时候的"。
    什么时候不要用：普通资讯检索（用 search_articles）。
    返回：{ok, data: {article_count, account_count, earliest_publish, latest_publish, snapshot_date}}
    """
    collection = mongo_db()["articles"]
    total = collection.count_documents({})
    accounts = collection.distinct("account", {"account": {"$nin": ["", None]}})

    published = list(
        collection.find(
            {"publish_time": {"$gt": 0}}, {"publish_time": 1}
        ).sort("publish_time", 1)
    )
    earliest = published[0]["publish_time"] if published else 0
    latest = published[-1]["publish_time"] if published else 0

    return ok(
        {
            "article_count": total,
            "account_count": len(accounts),
            "earliest_publish": _date(earliest),
            "latest_publish": _date(latest),
            "snapshot_date": _date(latest) or datetime.now().strftime("%Y-%m-%d"),
            "note": "知识库为离线导入的固定快照，不会自动更新",
        }
    )

"""知识库目录类工具：公众号清单。"""

from __future__ import annotations

from datetime import datetime

from langchain_core.tools import tool
from pydantic import BaseModel

from .common import mongo_db, ok


def _date(ts: int | None) -> str:
    if not ts:
        return ""
    try:
        return datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d")
    except (OverflowError, OSError, ValueError):
        return ""


class ListAccountsArgs(BaseModel):
    pass


@tool("list_accounts", args_schema=ListAccountsArgs)
def list_accounts() -> str:
    """列出知识库已收录的公众号，以及各自的文章数与最早/最晚发布时间。

    什么时候用：用户问"你都收录了哪些公众号"、"有没有某个部门的通知"。
    什么时候不要用：已知公众号、要直接找内容时（用 search_articles）。
    返回：{ok, data: {count, accounts: [{account, article_count, earliest, latest}]}}
    """
    pipeline = [
        {"$match": {"account": {"$nin": ["", None]}}},
        {
            "$group": {
                "_id": "$account",
                "article_count": {"$sum": 1},
                "earliest": {"$min": "$publish_time"},
                "latest": {"$max": "$publish_time"},
            }
        },
        {"$sort": {"article_count": -1}},
    ]
    rows = list(mongo_db()["articles"].aggregate(pipeline))
    accounts = [
        {
            "account": row["_id"],
            "article_count": row["article_count"],
            "earliest": _date(row.get("earliest")),
            "latest": _date(row.get("latest")),
        }
        for row in rows
    ]
    return ok({"count": len(accounts), "accounts": accounts})

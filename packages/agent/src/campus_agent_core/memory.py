"""对话记忆：短期记忆用 LangGraph checkpointer 持久化到 MongoDB。"""

from __future__ import annotations

from .config import get_settings


def get_checkpointer():
    """优先 MongoDB 持久化，连接失败时退回进程内 MemorySaver。"""
    from langgraph.checkpoint.memory import MemorySaver

    try:
        from langgraph.checkpoint.mongodb import MongoDBSaver
        from pymongo import MongoClient

        settings = get_settings()
        client = MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=2000)
        client.admin.command("ping")
        return MongoDBSaver(client, db_name=settings.mongo_db)
    except Exception:  # noqa: BLE001 - 记忆不可用时不能阻塞对话
        return MemorySaver()

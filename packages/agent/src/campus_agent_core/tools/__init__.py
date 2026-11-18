"""Agent 可用工具集合（本期全部只读）。"""

from __future__ import annotations

from .catalog import list_accounts
from .knowledge import (
    get_article,
    get_knowledge_snapshot,
    list_articles,
    search_articles,
)
from .time import get_current_time

__all__ = [
    "ALL_TOOLS",
    "get_article",
    "get_current_time",
    "get_knowledge_snapshot",
    "list_accounts",
    "list_articles",
    "search_articles",
]

ALL_TOOLS = [
    search_articles,
    get_article,
    list_articles,
    list_accounts,
    get_knowledge_snapshot,
    get_current_time,
]

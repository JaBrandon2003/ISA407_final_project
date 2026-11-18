"""Milvus 存储层：schema 定义与客户端封装。"""

from .milvus_client import ensure_knowledge_collection, get_client
from .schema import DEFAULT_DIM, KNOWLEDGE_COLLECTION, MEMORY_COLLECTION

__all__ = [
    "DEFAULT_DIM",
    "KNOWLEDGE_COLLECTION",
    "MEMORY_COLLECTION",
    "ensure_knowledge_collection",
    "get_client",
]

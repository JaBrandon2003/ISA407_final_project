"""RAG 服务实例（阻塞式客户端，懒加载复用）。"""

from __future__ import annotations

from functools import lru_cache

from campus_rag.ingest import Ingestor
from campus_rag.retrieval import Retriever


@lru_cache
def get_ingestor() -> Ingestor:
    return Ingestor()


@lru_cache
def get_retriever() -> Retriever:
    return Retriever()

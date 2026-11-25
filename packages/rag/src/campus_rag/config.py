"""RAG 侧配置：读取仓库根目录 .env，避免与 API 层耦合。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]


def load_env(path: Path | None = None) -> None:
    """极简 .env 加载，已存在的环境变量优先，不覆盖。"""
    env_path = path or (REPO_ROOT / ".env")
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    milvus_uri: str
    milvus_collection: str
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    llm_model_fallback: str
    embedding_model: str
    embedding_dim: int
    mongo_uri: str
    mongo_db: str
    chunk_tokens: int
    chunk_overlap_ratio: float
    # dense = vector search only (original behaviour); hybrid = vector + BM25 fused with RRF
    retrieval_mode: str = "dense"
    # translate non-Chinese queries to Chinese before retrieval (extra LLM call per English query)
    query_translate: bool = False
    # characters of each candidate shown to the LLM reranker; 300 hides evidence that sits later
    # in a 500-token chunk (rag_eval FINDINGS F7: 800 recovers it, but prompts get longer)
    rerank_content_chars: int = 300
    # timeout (s) of one rerank LLM call; on timeout the retrieval order is kept
    rerank_timeout: float = 30.0


@lru_cache
def get_settings() -> Settings:
    load_env()
    return Settings(
        milvus_uri=os.getenv("MILVUS_URI", "http://127.0.0.1:19530"),
        milvus_collection=os.getenv("MILVUS_COLLECTION", "knowledge_chunks"),
        llm_base_url=os.getenv(
            "LLM_BASE_URL", "https://api.openai.com/v1"
        ),
        llm_api_key=os.getenv("LLM_API_KEY", ""),
        llm_model=os.getenv("LLM_MODEL", "qwen4-max"),
        llm_model_fallback=os.getenv("LLM_MODEL_FALLBACK", "qwen3.7-plus"),
        embedding_model=os.getenv("EMBEDDING_MODEL", "text-embedding-v4"),
        embedding_dim=int(os.getenv("EMBEDDING_DIM", "1024")),
        mongo_uri=os.getenv(
            "MONGO_URI", "mongodb://campus:campus@127.0.0.1:27017/?authSource=admin"
        ),
        mongo_db=os.getenv("MONGO_DB", "campus_agent"),
        chunk_tokens=int(os.getenv("CHUNK_TOKENS", "500")),
        chunk_overlap_ratio=float(os.getenv("CHUNK_OVERLAP_RATIO", "0.2")),
        retrieval_mode=os.getenv("RETRIEVAL_MODE", "dense").strip().lower(),
        query_translate=os.getenv("QUERY_TRANSLATE", "0").strip().lower() in {"1", "true", "yes"},
        rerank_content_chars=int(os.getenv("RERANK_CONTENT_CHARS", "300")),
        rerank_timeout=float(os.getenv("RERANK_TIMEOUT", "30")),
    )

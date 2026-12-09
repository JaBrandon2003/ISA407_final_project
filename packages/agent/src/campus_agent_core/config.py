"""Agent 侧配置：读取仓库根目录 .env。"""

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
class AgentSettings:
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    llm_model_fallback: str
    rag_base_url: str
    mongo_uri: str
    mongo_db: str
    max_steps: int
    http_timeout: float
    search_timeout: float
    internal_token: str = ""


@lru_cache
def get_settings() -> AgentSettings:
    load_env()
    return AgentSettings(
        llm_base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
        llm_api_key=os.getenv("LLM_API_KEY", ""),
        llm_model=os.getenv("LLM_MODEL", "qwen4-max"),
        llm_model_fallback=os.getenv("LLM_MODEL_FALLBACK", "qwen3.7-plus"),
        rag_base_url=os.getenv("RAG_BASE_URL", "http://127.0.0.1:8000"),
        mongo_uri=os.getenv(
            "MONGO_URI", "mongodb://campus:campus@127.0.0.1:27017/?authSource=admin"
        ),
        mongo_db=os.getenv("MONGO_DB", "campus_agent"),
        max_steps=int(os.getenv("AGENT_MAX_STEPS", "5")),
        http_timeout=float(os.getenv("AGENT_HTTP_TIMEOUT", "3")),
        # 检索含 LLM 精排，耗时远高于其它只读接口
        search_timeout=float(os.getenv("AGENT_SEARCH_TIMEOUT", "30")),
        internal_token=os.getenv("INTERNAL_TOKEN", ""),
    )

"""工具公共设施：结构化返回、HTTP 调用、MongoDB 连接。

约定（对应 PROJECT_GUIDE 2.3）：所有工具一律返回
`{"ok": bool, "data": ..., "error": str, "meta": {...}}` 的 JSON 文本。
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from functools import lru_cache
from typing import Any

from pymongo import MongoClient

from ..config import get_settings


def ok(data: Any, **meta: Any) -> str:
    return json.dumps(
        {"ok": True, "data": data, "error": "", "meta": meta}, ensure_ascii=False
    )


def err(message: str, **meta: Any) -> str:
    return json.dumps(
        {"ok": False, "data": None, "error": message, "meta": meta}, ensure_ascii=False
    )


def http_json(
    method: str, path: str, payload: dict | None = None, timeout: float | None = None
) -> Any:
    """调用 RAG 服务：默认 3s 超时，失败重试 1 次。"""
    settings = get_settings()
    url = f"{settings.rag_base_url.rstrip('/')}{path}"
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if settings.internal_token:
        headers["X-Internal-Token"] = settings.internal_token
    wait = timeout or settings.http_timeout

    last_error: Exception | None = None
    for attempt in range(2):
        try:
            request = urllib.request.Request(
                url, data=body, headers=headers, method=method
            )
            with urllib.request.urlopen(
                request, timeout=wait
            ) as response:
                return json.loads(response.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:200]
            last_error = RuntimeError(f"HTTP {exc.code}: {detail}")
            if exc.code < 500:
                break
        except Exception as exc:  # noqa: BLE001
            last_error = exc
        if attempt == 0:
            time.sleep(0.5)

    raise RuntimeError(f"RAG 服务调用失败（{method} {path}）: {last_error}")


@lru_cache
def mongo_db():
    settings = get_settings()
    client = MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=2000)
    return client[settings.mongo_db]

"""FastAPI 应用入口。"""

import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from campus_api import db, metrics
from campus_api import repositories as repo
from campus_api.config import settings
from campus_api.file_service import ensure_bucket
from campus_api.routers import (
    articles,
    auth,
    files,
    knowledge,
    messages,
    search,
    sessions,
)


def _timed(name: str, fn: Callable[[], Any], *, thread: bool = False) -> Awaitable[dict]:
    async def run() -> dict:
        started = time.perf_counter()
        try:
            if thread:
                await asyncio.wait_for(asyncio.to_thread(fn), timeout=5)
            else:
                await asyncio.wait_for(fn(), timeout=5)
            status, detail = "ok", None
        except Exception as exc:  # noqa: BLE001 - 健康检查需把任意失败原因回传给调用方
            status, detail = "error", f"{type(exc).__name__}: {exc}"
        result = {
            "name": name,
            "status": status,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        }
        if detail:
            result["error"] = detail
        return result

    return run()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    try:
        await db.get_mongo().admin.command("ping")
        await repo.ensure_indexes()
    except Exception:  # noqa: BLE001, S110 - 启动时数据库不可用不应阻塞进程
        pass
    try:
        await asyncio.to_thread(ensure_bucket)
    except Exception:  # noqa: BLE001, S110 - 对象存储稍后由健康检查暴露
        pass
    yield
    await db.close_clients()


app = FastAPI(
    title="校园助手 API",
    version="0.3.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(articles.router)
app.include_router(search.router)
app.include_router(sessions.router)
app.include_router(messages.router)
app.include_router(files.router)
app.include_router(knowledge.router)

_rate_hits: dict[str, tuple[int, int]] = {}


@app.middleware("http")
async def _rate_limit(request: Request, call_next):
    """按客户端 IP 的固定窗口限流（默认 20 次/分钟），仅作用于 /api/v1。"""
    if request.url.path.startswith("/api/v1"):
        key = request.client.host if request.client else "unknown"
        window = int(time.time() // 60)
        start, count = _rate_hits.get(key, (window, 0))
        if start != window:
            start, count = window, 0
        count += 1
        _rate_hits[key] = (start, count)
        if count > settings.rate_limit_per_minute:
            return JSONResponse(
                status_code=429,
                content={"detail": "请求过于频繁，请稍后再试"},
                headers={"Retry-After": str(60 - int(time.time() % 60))},
            )
    return await call_next(request)


@app.middleware("http")
async def _count_requests(request: Request, call_next):
    response = await call_next(request)
    route = request.scope.get("route")
    path = getattr(route, "path", request.url.path)
    metrics.inc(
        "campus_http_requests_total",
        method=request.method,
        path=path,
        status=str(response.status_code),
    )
    return response


@app.get("/health")
async def health() -> JSONResponse:
    checks = await asyncio.gather(
        _timed("mongodb", db.ping_mongo),
        _timed("milvus", db.ping_milvus, thread=True),
        _timed("s3", db.ping_s3, thread=True),
    )
    milvus_ok = next(
        (item["status"] == "ok" for item in checks if item["name"] == "milvus"), False
    )
    ok = all(item["status"] == "ok" for item in checks)
    return JSONResponse(
        status_code=200 if ok else 503,
        content={
            "status": "ok" if ok else "degraded",
            "app": settings.app_name,
            "env": settings.app_env,
            "milvus": milvus_ok,
            "embed_model": settings.embedding_model,
            "llm_model": settings.llm_model,
            "llm_model_fallback": settings.llm_model_fallback,
            "checks": checks,
        },
    )


@app.get("/metrics", response_class=PlainTextResponse)
def prometheus_metrics() -> str:
    """Prometheus 文本格式指标。"""
    return metrics.render()


app.add_api_route("/api/v1/health", health, methods=["GET"], include_in_schema=False)
app.add_api_route(
    "/api/v1/metrics",
    prometheus_metrics,
    methods=["GET"],
    response_class=PlainTextResponse,
    include_in_schema=False,
)


def run() -> None:
    import uvicorn

    uvicorn.run(
        "campus_api.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.debug,
    )

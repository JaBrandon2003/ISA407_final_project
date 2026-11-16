"""FastAPI 应用入口。"""

import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from campus_api import db
from campus_api.config import settings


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
    yield
    await db.close_clients()


app = FastAPI(
    title="校园助手 API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> JSONResponse:
    checks = await asyncio.gather(
        _timed("mongodb", db.ping_mongo),
        _timed("milvus", db.ping_milvus, thread=True),
        _timed("s3", db.ping_s3, thread=True),
    )
    ok = all(item["status"] == "ok" for item in checks)
    return JSONResponse(
        status_code=200 if ok else 503,
        content={
            "status": "ok" if ok else "degraded",
            "app": settings.app_name,
            "env": settings.app_env,
            "checks": checks,
        },
    )


def run() -> None:
    import uvicorn

    uvicorn.run(
        "campus_api.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.debug,
    )

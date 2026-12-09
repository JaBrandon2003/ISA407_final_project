"""检索 API：向量召回 top_k → LLM 精排 final_k。"""

from __future__ import annotations

import asyncio
import time

from campus_rag.retrieval import SearchResult
from fastapi import APIRouter, Depends, HTTPException

from campus_api import metrics
from campus_api.security import current_user
from campus_api.schemas import RerankInfo, SearchHit, SearchRequest, SearchResponse
from campus_api.services import get_retriever
from campus_api.utils import parse_publish_after

router = APIRouter(prefix="/v1", tags=["search"])


def _to_hits(result: SearchResult) -> list[SearchHit]:
    return [
        SearchHit(
            chunk_id=chunk.pk,
            doc_id=chunk.doc_id,
            content=chunk.content,
            score=chunk.rerank_score if chunk.rerank_score is not None else chunk.vector_score,
            vector_score=chunk.vector_score,
            account=chunk.account,
            title=chunk.title,
            publish_time=chunk.publish_time,
            url=chunk.url,
            meta={"url": chunk.url},
        )
        for chunk in result.results
    ]


@router.post("/search", response_model=SearchResponse)
async def search(payload: SearchRequest, user_id: str = Depends(current_user)) -> SearchResponse:
    filters: dict = {}
    if payload.filters.account:
        filters["account"] = payload.filters.account[0]
    publish_after = parse_publish_after(payload.filters.publish_after)
    if publish_after is not None:
        filters["publish_after"] = publish_after

    retriever = get_retriever()
    started = time.perf_counter()
    try:
        if payload.use_rerank:
            result = await asyncio.to_thread(
                retriever.search,
                payload.query,
                payload.top_k,
                payload.final_k,
                **filters,
            )
        else:
            chunks = await asyncio.to_thread(
                retriever.retrieve, payload.query, payload.top_k, **filters
            )
            result = SearchResult(
                query=payload.query,
                results=chunks[: payload.final_k],
                degraded=False,
                model="",
                latency_ms=int((time.perf_counter() - started) * 1000),
                candidates_count=len(chunks),
            )
    except Exception as exc:
        metrics.inc("campus_retrieval_errors_total")
        raise HTTPException(status_code=503, detail=f"检索失败: {exc}") from exc

    metrics.inc("campus_retrieval_requests_total", rerank=str(payload.use_rerank).lower())
    metrics.observe("campus_retrieval_latency_ms", result.latency_ms)
    if result.degraded:
        metrics.inc("campus_retrieval_degraded_total")

    return SearchResponse(
        query=result.query,
        candidates_count=result.candidates_count,
        results=_to_hits(result),
        rerank=RerankInfo(
            used=bool(result.model),
            degraded=result.degraded,
            model=result.model,
            latency_ms=result.rerank_latency_ms,
            error=result.error,
        ),
        latency_ms=result.latency_ms,
    )

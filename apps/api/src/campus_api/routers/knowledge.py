"""知识库检索别名：与 RAG 服务的 `/v1/search` 共用实现。"""

from __future__ import annotations

from fastapi import APIRouter

from campus_api.routers.search import search
from campus_api.schemas import SearchRequest, SearchResponse

router = APIRouter(prefix="/api/v1", tags=["knowledge"])


@router.post("/knowledge/search", response_model=SearchResponse)
async def knowledge_search(payload: SearchRequest) -> SearchResponse:
    return await search(payload)

"""知识库检索别名：与 RAG 服务的 `/v1/search` 共用实现。"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from campus_api.routers.search import search
from campus_api.schemas import SearchRequest, SearchResponse
from campus_api.security import current_user

router = APIRouter(prefix="/api/v1", tags=["knowledge"])


@router.post("/knowledge/search", response_model=SearchResponse)
async def knowledge_search(
    payload: SearchRequest, user_id: str = Depends(current_user)
) -> SearchResponse:
    return await search(payload, user_id)

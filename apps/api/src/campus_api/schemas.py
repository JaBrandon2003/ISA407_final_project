"""API 请求 / 响应模型。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ArticleIngestRequest(BaseModel):
    title: str = Field(min_length=1, description="文章标题")
    text: str = Field(min_length=1, description="文章正文（纯文本）")
    url: str = Field(default="", description="原文链接")
    account: str = Field(default="", description="公众号名称，缺省为空")
    publish_time: int = Field(default=0, description="发布时间戳（秒），缺省为 0")


class SearchFilters(BaseModel):
    account: list[str] | None = Field(default=None, description="按公众号过滤")
    publish_after: str | int | None = Field(
        default=None, description="发布时间下限，支持 ISO 日期或 Unix 秒"
    )


class SearchRequest(BaseModel):
    query: str = Field(min_length=1)
    tenant_id: str = "public"
    top_k: int = Field(default=10, ge=1, le=50, description="向量召回数")
    final_k: int = Field(default=3, ge=1, le=20, description="最终返回数")
    filters: SearchFilters = Field(default_factory=SearchFilters)
    use_rerank: bool = Field(default=True, description="是否走 LLM 精排")


class SearchHit(BaseModel):
    chunk_id: str
    doc_id: str
    content: str
    score: float
    vector_score: float
    account: str = ""
    title: str = ""
    publish_time: int = 0
    url: str = ""
    meta: dict[str, Any] = Field(default_factory=dict)


class RerankInfo(BaseModel):
    used: bool
    degraded: bool
    model: str = ""
    latency_ms: int = 0
    error: str = ""


class SearchResponse(BaseModel):
    query: str
    candidates_count: int
    results: list[SearchHit]
    rerank: RerankInfo
    latency_ms: int


class IngestAccepted(BaseModel):
    doc_id: str
    task_id: str
    status: str = "processing"


class BatchAccepted(BaseModel):
    task_id: str
    accepted: int
    skipped: int
    status: str = "processing"


class ArticleStatus(BaseModel):
    doc_id: str
    status: str
    chunk_count: int = 0
    title: str = ""
    account: str = ""
    publish_time: int = 0
    url: str = ""
    error: str | None = None


class ArticleListItem(BaseModel):
    doc_id: str
    title: str = ""
    account: str = ""
    publish_time: int = 0
    num_chunks: int = 0
    status: str = "ready"
    url: str = ""


class ArticleListResponse(BaseModel):
    items: list[ArticleListItem]
    next_cursor: str | None = None

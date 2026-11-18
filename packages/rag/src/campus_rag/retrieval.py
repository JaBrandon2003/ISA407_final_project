"""检索服务：向量召回 top10 → LLM 精排 top3。

设计要点（对应 README「LLM 精排（10 → 3）」）：
- 精排只调用一次 LLM，输入带序号的候选，输出严格 JSON；禁止逐条打分。
- 主模型失败自动切备用模型；仍失败则按向量相似度降级取前 3。
- 精排结果不回写 Milvus。
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass, field

from openai import OpenAI
from pymilvus import MilvusClient

from .config import Settings, get_settings
from .embedding import Embedder

# 每个候选送入精排的正文截断长度（中文字符 ≈ token）
RERANK_CONTENT_CHARS = 300

RERANK_SYSTEM_PROMPT = (
    "你是校园资讯检索的相关性评审。给定一个问题和若干候选文章片段，"
    "请为每个候选打分，判断它能多好地回答该问题。"
    "分数范围 0~1，越高越相关；完全不相关给 0.05 以下。"
    "只输出 JSON，不要任何解释。"
)


@dataclass
class RetrievedChunk:
    pk: str
    doc_id: str
    chunk_index: int
    content: str
    title: str
    account: str
    publish_time: int
    url: str
    vector_score: float
    rerank_score: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SearchResult:
    query: str
    results: list[RetrievedChunk] = field(default_factory=list)
    degraded: bool = False
    model: str = ""
    latency_ms: int = 0
    rerank_latency_ms: int = 0
    candidates_count: int = 0
    error: str = ""


def _extract_json(text: str) -> dict | None:
    """从模型输出中提取 JSON，容忍 markdown 代码块与前后噪声。"""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    return None


class Retriever:
    def __init__(
        self,
        settings: Settings | None = None,
        embedder: Embedder | None = None,
        milvus_client: MilvusClient | None = None,
    ):
        self.settings = settings or get_settings()
        self.embedder = embedder or Embedder(self.settings)
        self.milvus = milvus_client or MilvusClient(uri=self.settings.milvus_uri)
        self._llm = OpenAI(
            api_key=self.settings.llm_api_key,
            base_url=self.settings.llm_base_url,
            timeout=30.0,  # 精排单次调用超时，避免主备切换被拉长
            max_retries=0,  # 由本模块自己做主备切换，SDK 不再重试
        )

    # ------------------------------------------------------------------ 召回
    def retrieve(
        self,
        query: str,
        top_k: int = 10,
        *,
        account: str | None = None,
        publish_after: int | None = None,
    ) -> list[RetrievedChunk]:
        """向量近邻召回。"""
        vector = self.embedder.embed_texts([query])[0]

        filters = []
        if account:
            filters.append(f'account == "{account}"')
        if publish_after:
            filters.append(f"publish_time >= {int(publish_after)}")
        expr = " and ".join(filters) if filters else None

        hits = self.milvus.search(
            collection_name=self.settings.milvus_collection,
            data=[vector],
            limit=top_k,
            filter=expr or "",
            output_fields=[
                "pk",
                "doc_id",
                "chunk_index",
                "content",
                "title",
                "account",
                "publish_time",
                "meta",
            ],
        )

        chunks: list[RetrievedChunk] = []
        for hit in hits[0]:
            entity = hit["entity"]
            meta = entity.get("meta") or {}
            chunks.append(
                RetrievedChunk(
                    pk=entity["pk"],
                    doc_id=entity["doc_id"],
                    chunk_index=entity["chunk_index"],
                    content=entity["content"],
                    title=entity["title"],
                    account=entity.get("account") or "",
                    publish_time=entity.get("publish_time") or 0,
                    url=meta.get("url", ""),
                    vector_score=float(hit["distance"]),
                )
            )
        return chunks

    # ------------------------------------------------------------------ 精排
    def _build_rerank_prompt(self, query: str, candidates: list[RetrievedChunk]) -> str:
        lines = [f"问题：{query}", "", "候选片段："]
        for i, chunk in enumerate(candidates, start=1):
            body = chunk.content[:RERANK_CONTENT_CHARS].replace("\n", " ")
            lines.append(f"[{i}] 标题：{chunk.title}")
            lines.append(f"    内容：{body}")
        lines.append("")
        lines.append(
            '请输出 JSON：{"ranking":[{"id":1,"score":0.9}, ...]}，'
            "必须覆盖全部候选，按 score 降序。"
        )
        return "\n".join(lines)

    def _call_llm(self, prompt: str, model: str) -> str:
        resp = self._llm.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": RERANK_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            temperature=0,
            response_format={"type": "json_object"},
        )
        return resp.choices[0].message.content or ""

    def rerank(
        self,
        query: str,
        candidates: list[RetrievedChunk],
        top_n: int = 3,
    ) -> tuple[list[RetrievedChunk], bool, str, str]:
        """LLM 精排，返回 (结果, 是否降级, 使用的模型, 错误信息)。"""
        if not candidates:
            return [], False, "", ""
        if len(candidates) <= top_n:
            return candidates, False, "", ""

        prompt = self._build_rerank_prompt(query, candidates)
        models = [self.settings.llm_model, self.settings.llm_model_fallback]
        error = ""

        for model in filter(None, models):
            try:
                raw = self._call_llm(prompt, model)
                data = _extract_json(raw)
                ranking = (data or {}).get("ranking") or []
                if not ranking:
                    raise ValueError(f"返回缺少 ranking 字段: {raw[:150]}")

                scored: list[tuple[int, float]] = []
                for item in ranking:
                    idx = int(item["id"]) - 1
                    score = float(item["score"])
                    if 0 <= idx < len(candidates):
                        scored.append((idx, score))
                if not scored:
                    raise ValueError("ranking 中无有效 id")

                scored.sort(key=lambda x: x[1], reverse=True)
                results = []
                for idx, score in scored[:top_n]:
                    chunk = candidates[idx]
                    chunk.rerank_score = score
                    results.append(chunk)
                return results, False, model, ""

            except Exception as exc:  # noqa: BLE001 - 逐级降级
                error = f"{model}: {exc}"

        # 全部模型失败：按向量分数降级
        fallback = sorted(candidates, key=lambda c: c.vector_score, reverse=True)[:top_n]
        return fallback, True, "", error

    # ------------------------------------------------------------------ 对外
    def search(
        self,
        query: str,
        top_k: int = 10,
        top_n: int = 3,
        **filters,
    ) -> SearchResult:
        start = time.perf_counter()
        candidates = self.retrieve(query, top_k=top_k, **filters)
        rerank_start = time.perf_counter()
        results, degraded, model, error = self.rerank(query, candidates, top_n=top_n)
        return SearchResult(
            query=query,
            results=results,
            degraded=degraded,
            model=model,
            latency_ms=int((time.perf_counter() - start) * 1000),
            rerank_latency_ms=int((time.perf_counter() - rerank_start) * 1000),
            candidates_count=len(candidates),
            error=error,
        )

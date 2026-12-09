"""检索服务：召回 top10 → LLM 精排 top3。

设计要点（对应 README「LLM 精排（10 → 3）」）：
- 精排只调用一次 LLM，输入带序号的候选，输出严格 JSON；禁止逐条打分。
- 主模型失败自动切备用模型；仍失败则按召回顺序降级取前 3。
- 精排结果不回写 Milvus。

召回阶段（RETRIEVAL_MODE / QUERY_TRANSLATE，默认与原行为一致）：
- dense：仅向量召回。
- hybrid：向量召回 + 内存 BM25（jieba 分词，基于 Milvus 中已有分片文本构建）→ RRF 融合。
- QUERY_TRANSLATE=1：问题不含中文时先译成中文，向量用原文和译文各检索一次取最高分，BM25 用译文。
  依据见 rag_eval/（dev 集：证据召回 0.82 → 0.93）。
"""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import asdict, dataclass, field

import numpy as np

from openai import OpenAI
from pymilvus import MilvusClient

from .config import Settings, get_settings
from .embedding import Embedder
from .lexical import TRANSLATE_PROMPT, BM25Index, needs_translation, rrf_fuse

# hybrid 模式下每路召回的深度，以及内存 BM25 索引的刷新周期（秒；入库后最迟这么久生效）
HYBRID_DEPTH = 50
LEXICAL_TTL_SECONDS = 600
_OUTPUT_FIELDS = ["pk", "doc_id", "chunk_index", "content", "title", "account", "publish_time", "meta"]

# 每个候选送入精排的正文截断长度（中文字符 ≈ token）
RERANK_CONTENT_CHARS = 300  # default only; the live value is Settings.rerank_content_chars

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
            timeout=self.settings.rerank_timeout,  # 精排单次调用超时，避免主备切换被拉长
            max_retries=0,  # 由本模块自己做主备切换，SDK 不再重试
        )
        self._lexical: BM25Index | None = None
        self._lexical_rows: list[dict] = []
        self._lexical_built_at = 0.0
        self._lexical_lock = threading.Lock()
        self._translations: dict[str, str] = {}

    # ------------------------------------------------------------------ 召回
    @staticmethod
    def _to_chunk(entity: dict, score: float) -> RetrievedChunk:
        meta = entity.get("meta") or {}
        return RetrievedChunk(
            pk=entity["pk"],
            doc_id=entity["doc_id"],
            chunk_index=entity["chunk_index"],
            content=entity["content"],
            title=entity["title"],
            account=entity.get("account") or "",
            publish_time=entity.get("publish_time") or 0,
            url=meta.get("url", ""),
            vector_score=score,
        )

    def _dense(self, queries: list[str], limit: int, expr: str) -> list[RetrievedChunk]:
        """向量近邻召回；多个查询（原文 + 译文）时每个分片取最高分。"""
        vectors = self.embedder.embed_texts(queries)
        hits = self.milvus.search(
            collection_name=self.settings.milvus_collection,
            data=vectors,
            limit=limit,
            filter=expr,
            output_fields=_OUTPUT_FIELDS,
        )
        best: dict[str, RetrievedChunk] = {}
        for per_query in hits:
            for hit in per_query:
                chunk = self._to_chunk(hit["entity"], float(hit["distance"]))
                if chunk.pk not in best or chunk.vector_score > best[chunk.pk].vector_score:
                    best[chunk.pk] = chunk
        return sorted(best.values(), key=lambda c: c.vector_score, reverse=True)[:limit]

    def _lexical_index(self) -> tuple[BM25Index, list[dict]]:
        """从 Milvus 读出全部分片文本，构建内存 BM25（带 TTL，入库后自动刷新）。"""
        with self._lexical_lock:
            if self._lexical is None or time.time() - self._lexical_built_at > LEXICAL_TTL_SECONDS:
                rows = self.milvus.query(
                    collection_name=self.settings.milvus_collection,
                    filter='pk != ""',
                    output_fields=_OUTPUT_FIELDS,
                    limit=16384,
                )
                self._lexical = BM25Index([r["content"] for r in rows])
                self._lexical_rows = rows
                self._lexical_built_at = time.time()
            return self._lexical, self._lexical_rows

    def _translate(self, query: str) -> str | None:
        """把非中文问题译成中文；失败返回 None（不影响主链路）。"""
        if query in self._translations:
            return self._translations[query]
        try:
            resp = self._llm.chat.completions.create(
                # 翻译是轻任务：优先用备用（更快的）模型，与 rag_eval 中评测时使用的模型一致
                model=self.settings.llm_model_fallback or self.settings.llm_model,
                messages=[{"role": "user", "content": TRANSLATE_PROMPT.format(q=query)}],
                temperature=0,
                timeout=15.0,
            )
            text = (resp.choices[0].message.content or "").strip()
        except Exception:  # noqa: BLE001 - 翻译失败时退回原文检索
            return None
        if text:
            self._translations[query] = text
        return text or None

    def retrieve(
        self,
        query: str,
        top_k: int = 10,
        *,
        account: str | None = None,
        publish_after: int | None = None,
    ) -> list[RetrievedChunk]:
        """召回 top_k 个分片（dense 或 hybrid，见模块说明）。"""
        filters = []
        if account:
            filters.append(f'account == "{account}"')
        if publish_after:
            filters.append(f"publish_time >= {int(publish_after)}")
        expr = " and ".join(filters)

        queries, lexical_query = [query], query
        if self.settings.query_translate and needs_translation(query):
            translated = self._translate(query)
            if translated:
                queries.append(translated)
                lexical_query = translated

        if self.settings.retrieval_mode != "hybrid":
            return self._dense(queries, top_k, expr)

        depth = max(top_k * 5, HYBRID_DEPTH)
        dense = self._dense(queries, depth, expr)
        index, rows = self._lexical_index()
        allowed = None
        if account or publish_after:
            allowed = np.array(
                [
                    (not account or (r.get("account") or "") == account)
                    and (not publish_after or (r.get("publish_time") or 0) >= int(publish_after))
                    for r in rows
                ],
                dtype=bool,
            )
        lexical = index.search(lexical_query, depth, allowed)

        by_pk: dict[str, RetrievedChunk] = {c.pk: c for c in dense}
        for i, _score in lexical:
            pk = rows[i]["pk"]
            if pk not in by_pk:  # 仅被 BM25 召回：没有向量分数，记 0
                by_pk[pk] = self._to_chunk(rows[i], 0.0)
        fused = rrf_fuse([[c.pk for c in dense], [rows[i]["pk"] for i, _ in lexical]], top_k)
        return [by_pk[pk] for pk, _ in fused]

    # ------------------------------------------------------------------ 精排
    def _build_rerank_prompt(self, query: str, candidates: list[RetrievedChunk]) -> str:
        lines = [f"问题：{query}", "", "候选片段："]
        for i, chunk in enumerate(candidates, start=1):
            body = chunk.content[: self.settings.rerank_content_chars].replace("\n", " ")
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

        # 全部模型失败：按召回顺序降级（dense 模式下即向量分数降序；hybrid 下为融合顺序）
        fallback = candidates[:top_n]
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

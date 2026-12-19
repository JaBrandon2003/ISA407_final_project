"""Retrievers compared in the ablation: dense, BM25, hybrid (RRF) and optional LLM rerank.

All of them rank the same chunk list, so differences come only from the method.
"""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from .cache import EmbeddingCache, JsonCache
from .chunkers import Chunk
from .corpus import Article

from campus_rag.lexical import TRANSLATE_PROMPT  # noqa: E402  (sys.path set in rag_eval/__init__)


@dataclass
class Hit:
    chunk: Chunk
    score: float


# ---------------------------------------------------------------- dense
class DenseIndex:
    def __init__(self, chunks: list[Chunk], cache: EmbeddingCache, label: str = ""):
        self.chunks = chunks
        self.cache = cache
        self.matrix = cache.embed([c.text for c in chunks], desc=f"chunks {label}")

    def search(self, query: str, k: int) -> list[Hit]:
        q = self.cache.embed([query], desc="query")[0]
        scores = self.matrix @ q
        top = np.argsort(-scores)[:k]
        return [Hit(self.chunks[i], float(scores[i])) for i in top]


# ---------------------------------------------------------------- BM25 / fusion
# Thin wrappers over campus_rag.lexical, so the evaluated code IS the production code.
class BM25Index:
    def __init__(self, chunks: list[Chunk]):
        from campus_rag.lexical import BM25Index as _BM25

        self.chunks = chunks
        self.index = _BM25([c.text for c in chunks])

    def search(self, query: str, k: int) -> list[Hit]:
        return [Hit(self.chunks[i], s) for i, s in self.index.search(query, k)]


def rrf_fuse(rankings: list[list[Hit]], k: int, rrf_k: int = 60, weights: list[float] | None = None) -> list[Hit]:
    from campus_rag.lexical import rrf_fuse as _rrf

    by_id = {h.chunk.cid: h.chunk for ranking in rankings for h in ranking}
    fused = _rrf([[h.chunk.cid for h in r] for r in rankings], k, rrf_k, weights)
    return [Hit(by_id[cid], score) for cid, score in fused]


# ---------------------------------------------------------------- rerank
class ProductionReranker:
    """Calls campus_rag.retrieval.Retriever.rerank (the exact 10->3 LLM rerank used online)."""

    def __init__(self, corpus: dict[str, Article]):
        from campus_rag.config import get_settings
        from campus_rag.retrieval import Retriever

        self.settings = get_settings()
        # embedder / milvus are unused by rerank(); pass placeholders to avoid connecting
        self.retriever = Retriever(self.settings, embedder=object(), milvus_client=object())
        self.corpus = corpus
        self.cache = JsonCache("rerank.sqlite")
        self.models = f"{self.settings.llm_model}|{self.settings.llm_model_fallback}"

    def rerank(self, query: str, hits: list[Hit], top_n: int, chars: int = 300) -> tuple[list[Hit], dict]:
        from dataclasses import replace

        from campus_rag.retrieval import RetrievedChunk

        # production reads the window from Settings.rerank_content_chars (env RERANK_CONTENT_CHARS)
        self.retriever.settings = replace(self.settings, rerank_content_chars=chars)
        cids = [h.chunk.cid for h in hits]
        texts_sig = "|".join(h.chunk.text[:64] for h in hits) + ("" if chars == 300 else f"|chars={chars}")
        cached = self.cache.get(self.models, query, *cids, texts_sig, str(top_n))
        by_id = {h.chunk.cid: h.chunk for h in hits}
        if cached is not None:
            ranked = [Hit(by_id[cid], s) for cid, s in cached["ranked"]]
            return ranked, {**cached["info"], "cached": True}

        cands = []
        for h in hits:
            art = self.corpus[h.chunk.aid]
            cands.append(
                RetrievedChunk(
                    pk=h.chunk.cid, doc_id=h.chunk.aid, chunk_index=h.chunk.index,
                    content=h.chunk.text, title=art.title, account="",
                    publish_time=art.publish_time, url=art.url, vector_score=h.score,
                )
            )
        t0 = time.perf_counter()
        results, degraded, model, error = self.retriever.rerank(query, cands, top_n=top_n)
        info = {
            "degraded": degraded, "model": model, "error": error,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
        }
        ranked = [
            Hit(by_id[r.pk], r.rerank_score if r.rerank_score is not None else r.vector_score)
            for r in results
        ]
        if not degraded:  # do not cache failures, retry them next run
            self.cache.put(
                {"ranked": [[h.chunk.cid, h.score] for h in ranked], "info": info},
                self.models, query, *cids, texts_sig, str(top_n),
            )
        return ranked, {**info, "cached": False}


def cap_per_doc(hits: list[Hit], k: int, max_per_doc: int) -> list[Hit]:
    """Keep ranking order but allow at most max_per_doc chunks from one article."""
    if max_per_doc <= 0:
        return hits[:k]
    seen: dict[str, int] = defaultdict(int)
    out = []
    for h in hits:
        if seen[h.chunk.aid] < max_per_doc:
            out.append(h)
            seen[h.chunk.aid] += 1
            if len(out) == k:
                break
    return out


class QueryTranslator:
    def __init__(self):
        from openai import OpenAI

        from campus_rag.config import get_settings

        self.s = get_settings()
        self.client = OpenAI(api_key=self.s.llm_api_key, base_url=self.s.llm_base_url, timeout=60)
        self.cache = JsonCache("translate.sqlite")

    @staticmethod
    def needs(query: str) -> bool:
        from campus_rag.lexical import needs_translation

        return needs_translation(query)

    def __call__(self, query: str) -> str:
        hit = self.cache.get(self.s.llm_model, query)
        if hit is not None:
            return hit
        resp = self.client.chat.completions.create(
            model=self.s.llm_model, temperature=0,
            messages=[{"role": "user", "content": TRANSLATE_PROMPT.format(q=query)}],
        )
        out = (resp.choices[0].message.content or query).strip()
        self.cache.put(out, self.s.llm_model, query)
        return out

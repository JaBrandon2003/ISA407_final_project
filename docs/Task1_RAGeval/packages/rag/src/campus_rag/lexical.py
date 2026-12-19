"""Lexical retrieval + fusion + query translation (used by Retriever in hybrid mode).

Why (see rag_eval/ results on the dev split):
- Dense retrieval misses exact-term questions that differ only by campus / city / year
  (disambiguation), where BM25 is strong; BM25 fails completely on English questions over
  Chinese articles. Fusing both, and translating non-Chinese queries before retrieval,
  combines their strengths.

Everything here is pure Python (jieba + numpy); no Milvus schema change is needed: the
BM25 index is built in memory from the chunk texts already stored in Milvus.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Sequence

import numpy as np

_WORD_RE = re.compile(r"[\w一-鿿]")
_CJK_RE = re.compile(r"[一-鿿]")

TRANSLATE_PROMPT = (
    "Translate the following question into natural Simplified Chinese, as a student at "
    "Xi'an Jiaotong-Liverpool University (西交利物浦大学, 西浦) would ask it. Keep names, "
    "numbers and dates. Output only the translation.\n\nQuestion: {q}"
)


def tokenize(text: str) -> list[str]:
    """jieba search-mode tokens, lower-cased, punctuation and whitespace dropped."""
    import jieba

    return [t for t in jieba.lcut_for_search(text.lower()) if _WORD_RE.search(t)]


def needs_translation(query: str) -> bool:
    """True when the query contains no Chinese characters (e.g. an English question)."""
    return not _CJK_RE.search(query)


class BM25Index:
    """Okapi BM25 over a fixed list of documents (chunk texts)."""

    def __init__(self, texts: Sequence[str], k1: float = 1.5, b: float = 0.75):
        import jieba

        jieba.setLogLevel(60)
        self.k1, self.b = k1, b
        self.n = len(texts)
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.doc_len = np.zeros(self.n, dtype=np.float32)
        for i, text in enumerate(texts):
            tf = Counter(tokenize(text))
            self.doc_len[i] = sum(tf.values())
            for term, count in tf.items():
                self.postings[term].append((i, count))
        self.avgdl = float(self.doc_len.mean()) if self.n else 0.0
        self.idf = {
            t: math.log(1 + (self.n - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self.postings.items()
        }

    def search(self, query: str, k: int, allowed: np.ndarray | None = None) -> list[tuple[int, float]]:
        """Return up to k (doc_index, score) pairs with score > 0; `allowed` is an optional bool mask."""
        scores = np.zeros(self.n, dtype=np.float32)
        if self.n == 0:
            return []
        norm = self.k1 * (1 - self.b + self.b * self.doc_len / max(self.avgdl, 1e-9))
        for term in set(tokenize(query)):
            for i, tf in self.postings.get(term, ()):
                scores[i] += self.idf[term] * tf * (self.k1 + 1) / (tf + norm[i])
        if allowed is not None:
            scores[~allowed] = 0
        top = np.argsort(-scores)[:k]
        return [(int(i), float(scores[i])) for i in top if scores[i] > 0]


def rrf_fuse(
    rankings: Sequence[Sequence[str]], k: int, rrf_k: int = 60, weights: Sequence[float] | None = None
) -> list[tuple[str, float]]:
    """(Weighted) Reciprocal Rank Fusion (Cormack et al., 2009) over lists of ids."""
    fused: dict[str, float] = defaultdict(float)
    weights = weights or [1.0] * len(rankings)
    for w, ranking in zip(weights, rankings):
        for rank, item in enumerate(ranking, start=1):
            fused[item] += w / (rrf_k + rank)
    order = sorted(fused, key=fused.get, reverse=True)[:k]
    return [(item, fused[item]) for item in order]

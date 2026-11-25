"""Document-level retrieval metrics + bootstrap confidence intervals."""

from __future__ import annotations

import math

import numpy as np


def doc_ranking(aids: list[str]) -> list[str]:
    """Collapse a chunk ranking into a document ranking (first occurrence wins)."""
    seen, out = set(), []
    for a in aids:
        if a not in seen:
            seen.add(a)
            out.append(a)
    return out


def recall_at(ranked: list[str], gold: set[str], k: int) -> float:
    return len(set(ranked[:k]) & gold) / len(gold)


def hit_at(ranked: list[str], gold: set[str], k: int) -> float:
    return float(bool(set(ranked[:k]) & gold))


def all_at(ranked: list[str], gold: set[str], k: int) -> float:
    """1 if *every* gold doc is in the top k (strict, matters for multi_doc)."""
    return float(gold <= set(ranked[:k]))


def mrr(ranked: list[str], gold: set[str]) -> float:
    for i, a in enumerate(ranked, start=1):
        if a in gold:
            return 1.0 / i
    return 0.0


def ndcg_at(ranked: list[str], gold: set[str], k: int) -> float:
    dcg = sum(1.0 / math.log2(i + 1) for i, a in enumerate(ranked[:k], start=1) if a in gold)
    ideal = sum(1.0 / math.log2(i + 1) for i in range(1, min(len(gold), k) + 1))
    return dcg / ideal if ideal else 0.0


def score_question(cand_docs: list[str], final_docs: list[str], gold: set[str], final_k: int) -> dict:
    m = {f"cand_recall@{k}": recall_at(cand_docs, gold, k) for k in (1, 3, 5, 10)}
    m["cand_mrr"] = mrr(cand_docs, gold)
    m[f"final_hit@{final_k}"] = hit_at(final_docs, gold, final_k)
    m[f"final_recall@{final_k}"] = recall_at(final_docs, gold, final_k)
    m[f"final_all@{final_k}"] = all_at(final_docs, gold, final_k)
    m["final_mrr"] = mrr(final_docs, gold)
    m[f"final_ndcg@{final_k}"] = ndcg_at(final_docs, gold, final_k)
    return m


def bootstrap_ci(values: list[float], n: int = 2000, seed: int = 0) -> tuple[float, float, float]:
    """Mean and 95% percentile bootstrap CI."""
    if not values:
        return (float("nan"),) * 3
    arr = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    means = arr[rng.integers(0, len(arr), size=(n, len(arr)))].mean(axis=1)
    return float(arr.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def paired_bootstrap(a: list[float], b: list[float], n: int = 10000, seed: int = 0) -> dict:
    """Paired bootstrap for mean(b) - mean(a); p is the two-sided sign-flip estimate."""
    x = np.asarray(b, float) - np.asarray(a, float)
    rng = np.random.default_rng(seed)
    means = x[rng.integers(0, len(x), size=(n, len(x)))].mean(axis=1)
    p = 2 * min((means <= 0).mean(), (means >= 0).mean())
    return {
        "delta": float(x.mean()),
        "ci_low": float(np.percentile(means, 2.5)),
        "ci_high": float(np.percentile(means, 97.5)),
        "p": float(min(p, 1.0)),
        "n": int(len(x)),
    }

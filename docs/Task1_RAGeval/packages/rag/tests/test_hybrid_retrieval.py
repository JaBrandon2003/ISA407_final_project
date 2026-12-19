"""Offline tests for lexical retrieval, RRF and the hybrid / translation paths of Retriever.

Run:  uv run --package campus-rag pytest packages/rag/tests -q
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from campus_rag.config import Settings
from campus_rag.lexical import BM25Index, needs_translation, rrf_fuse, tokenize
from campus_rag.retrieval import Retriever

ROWS = [
    {"pk": "a0", "doc_id": "A", "chunk_index": 0, "content": "工业园区 入学 8月31日 中心楼G13W",
     "title": "入学指南（工业园区校园）", "account": "西浦", "publish_time": 100, "meta": {"url": "u/a"}},
    {"pk": "b0", "doc_id": "B", "chunk_index": 0, "content": "太仓校园 现场报到 9月1日 多功能厅M栋",
     "title": "入学指南（太仓校园）", "account": "西浦", "publish_time": 200, "meta": {"url": "u/b"}},
    {"pk": "c0", "doc_id": "C", "chunk_index": 0, "content": "奖学金 续得条件 排名前25%",
     "title": "奖学金实施办法", "account": "招生办", "publish_time": 300, "meta": {"url": "u/c"}},
]
# hand-made "embeddings": dense deliberately confuses the two campuses (A and B nearly identical)
VEC = {"a0": [1.0, 0.0, 0.0], "b0": [0.99, 0.14, 0.0], "c0": [0.0, 0.0, 1.0]}


class FakeEmbedder:
    def embed_texts(self, texts):
        out = []
        for t in texts:
            if "奖学金" in t or "scholarship" in t.lower():
                out.append([0.0, 0.0, 1.0])
            else:
                out.append([1.0, 0.0, 0.0])  # every campus question looks like campus A to "dense"
        return out


class FakeMilvus:
    def __init__(self):
        self.query_calls = 0

    def search(self, collection_name, data, limit, filter, output_fields):  # noqa: A002
        res = []
        for q in data:
            scored = [(float(np.dot(q, VEC[r["pk"]])), r) for r in ROWS]
            scored.sort(key=lambda x: -x[0])
            res.append([{"entity": r, "distance": s} for s, r in scored[:limit]])
        return res

    def query(self, collection_name, filter, output_fields, limit):  # noqa: A002
        self.query_calls += 1
        return list(ROWS)


def make(mode="dense", translate=False):
    s = Settings(
        milvus_uri="", milvus_collection="c", llm_base_url="http://localhost", llm_api_key="x",
        llm_model="m", llm_model_fallback="", embedding_model="e", embedding_dim=3,
        mongo_uri="", mongo_db="", chunk_tokens=500, chunk_overlap_ratio=0.2,
    )
    s = replace(s, retrieval_mode=mode, query_translate=translate)
    return Retriever(s, embedder=FakeEmbedder(), milvus_client=FakeMilvus())


def test_tokenize_mixed_language():
    toks = tokenize("太仓校园 Registration 9月1日")
    assert "太仓" in toks and "registration" in toks


def test_needs_translation():
    assert needs_translation("When is registration?")
    assert not needs_translation("太仓校园哪天报到？")


def test_bm25_prefers_exact_campus():
    idx = BM25Index([r["content"] for r in ROWS])
    top = idx.search("太仓哪天现场报到", 3)
    assert top[0][0] == 1


def test_bm25_mask():
    idx = BM25Index([r["content"] for r in ROWS])
    mask = np.array([True, False, True])
    assert all(i != 1 for i, _ in idx.search("太仓校园 报到", 3, mask))


def test_rrf_weights_and_order():
    fused = rrf_fuse([["x", "y"], ["y", "z"]], k=3)
    assert fused[0][0] == "y"  # appears in both lists
    fused_w = rrf_fuse([["x", "y"], ["z"]], k=3, weights=[1.0, 0.0])
    assert [i for i, _ in fused_w][:2] == ["x", "y"]


def test_dense_mode_unchanged_behaviour():
    r = make("dense")
    out = r.retrieve("太仓哪天现场报到", top_k=2)
    assert [c.pk for c in out] == ["a0", "b0"]  # dense alone picks the wrong campus first
    assert r.milvus.query_calls == 0  # no BM25 index is built in dense mode


def test_hybrid_fixes_campus_confusion():
    out = make("hybrid").retrieve("太仓哪天现场报到", top_k=2)
    assert out[0].pk == "b0"


def test_hybrid_respects_filters():
    out = make("hybrid").retrieve("太仓校园 报到", top_k=3, account="招生办")
    assert {c.account for c in out if c.vector_score == 0.0} <= {"招生办"}


def test_translation_used_for_lexical_query(monkeypatch):
    r = make("hybrid", translate=True)
    monkeypatch.setattr(r, "_translate", lambda q: "太仓哪天现场报到")
    out = r.retrieve("When do Taicang campus students register?", top_k=2)
    assert out[0].pk == "b0"


def test_translation_failure_falls_back(monkeypatch):
    r = make("hybrid", translate=True)
    monkeypatch.setattr(r, "_translate", lambda q: None)
    out = r.retrieve("scholarship renewal ranking", top_k=1)
    assert out[0].pk == "c0"


def test_rerank_fallback_keeps_retrieval_order(monkeypatch):
    r = make("hybrid")
    cands = r.retrieve("太仓哪天现场报到", top_k=3)

    def boom(prompt, model):
        raise RuntimeError("quota exhausted")

    monkeypatch.setattr(r, "_call_llm", boom)
    results, degraded, _, err = r.rerank("q", cands, top_n=2)
    assert degraded and "quota" in err
    assert [c.pk for c in results] == [c.pk for c in cands[:2]]


def test_rerank_prompt_window_is_configurable():
    from campus_rag.retrieval import RetrievedChunk

    long_text = "无关" * 200 + "证据：报到地点在M栋"  # evidence at char 400
    chunk = RetrievedChunk(pk="x", doc_id="X", chunk_index=0, content=long_text, title="t",
                           account="a", publish_time=0, url="", vector_score=1.0)
    r = make("dense")
    assert "M栋" not in r._build_rerank_prompt("q", [chunk])  # default window: 300 chars
    r.settings = replace(r.settings, rerank_content_chars=800)
    assert "M栋" in r._build_rerank_prompt("q", [chunk])


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))

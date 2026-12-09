"""Named retrieval configurations. Add new ones here so every run is reproducible by name."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .chunkers import ChunkConfig


@dataclass(frozen=True)
class RetrievalConfig:
    name: str
    chunk: ChunkConfig = ChunkConfig()
    method: str = "dense"  # dense | bm25 | hybrid
    top_k: int = 10  # candidates (chunks) passed to the reranker
    final_k: int = 3  # chunks handed to the answer LLM
    rerank: bool = False
    rrf_k: int = 60
    w_dense: float = 1.0  # weighted RRF (hybrid only)
    w_bm25: float = 1.0
    max_per_doc: int = 0  # cap chunks per article in the final list (0 = no cap)
    translate: bool = False  # translate non-Chinese queries to Chinese before retrieval
    rerank_chars: int = 300  # chars of each chunk shown to the LLM reranker (production: 300)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["chunk"] = self.chunk.key
        return d


_C = ChunkConfig
CONFIGS: dict[str, RetrievalConfig] = {
    c.name: c
    for c in [
        # what is deployed today: 500-token chunks, title prefix, dense top10 -> LLM rerank top3
        RetrievalConfig("system", method="dense", rerank=True),
        # retriever ablation (same chunks)
        RetrievalConfig("dense", method="dense"),
        RetrievalConfig("bm25", method="bm25"),
        RetrievalConfig("hybrid", method="hybrid"),
        RetrievalConfig("hybrid+rerank", method="hybrid", rerank=True),
        RetrievalConfig("bm25+rerank", method="bm25", rerank=True),
        # chunking ablation (dense, no rerank, to isolate the chunker)
        RetrievalConfig("dense_c250", _C(250, 0.2, True)),
        RetrievalConfig("dense_c1000", _C(1000, 0.2, True)),
        RetrievalConfig("dense_o0", _C(500, 0.0, True)),
        RetrievalConfig("dense_noprefix", _C(500, 0.2, False)),
        RetrievalConfig("bm25_noprefix", _C(500, 0.2, False), method="bm25"),
        # targeted improvements (motivated by error analysis on dev)
        RetrievalConfig("dense_div1", method="dense", max_per_doc=1),
        RetrievalConfig("system_div1", method="dense", rerank=True, max_per_doc=1),
        RetrievalConfig("hybrid_w", method="hybrid", w_dense=1.0, w_bm25=0.5),
        RetrievalConfig("dense_tr", method="dense", translate=True),
        RetrievalConfig("hybrid_tr", method="hybrid", translate=True),
        RetrievalConfig("hybrid_tr+rerank", method="hybrid", translate=True, rerank=True),
        RetrievalConfig("dense_tr+rerank", method="dense", translate=True, rerank=True),
        RetrievalConfig("system_rc800", method="dense", rerank=True, rerank_chars=800),
        RetrievalConfig("hybrid_tr+rerank_rc800", method="hybrid", translate=True, rerank=True, rerank_chars=800),
        RetrievalConfig("hybrid_tr_div1", method="hybrid", translate=True, max_per_doc=1),
        RetrievalConfig("hybrid_tr_div1+rerank", method="hybrid", translate=True, max_per_doc=1, rerank=True),
    ]
}

GROUPS: dict[str, list[str]] = {
    "free": ["bm25", "bm25_noprefix"],  # no API calls at all
    "retriever": ["dense", "bm25", "hybrid", "system", "bm25+rerank", "hybrid+rerank"],
    "chunking": ["dense", "dense_c250", "dense_c1000", "dense_o0", "dense_noprefix"],
    "improve": ["dense", "system", "hybrid", "dense_div1", "system_div1", "hybrid_w",
                "dense_tr", "hybrid_tr", "hybrid_tr_div1", "hybrid_tr_div1+rerank",
                "hybrid_tr+rerank", "dense_tr+rerank", "system_rc800", "hybrid_tr+rerank_rc800"],
}
GROUPS["all"] = list(dict.fromkeys(GROUPS["retriever"] + GROUPS["chunking"] + GROUPS["free"] + GROUPS["improve"]))


def resolve(spec: str) -> list[RetrievalConfig]:
    names: list[str] = []
    for part in spec.split(","):
        part = part.strip()
        names.extend(GROUPS.get(part, [part]))
    unknown = [n for n in names if n not in CONFIGS]
    if unknown:
        raise SystemExit(f"unknown config(s): {unknown}. Known: {sorted(CONFIGS)}; groups: {sorted(GROUPS)}")
    return [CONFIGS[n] for n in dict.fromkeys(names)]

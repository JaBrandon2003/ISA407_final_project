"""Run retrieval ablations on a benchmark split.

    rag_eval/run.sh rag_eval.run_retrieval --split dev --configs free
    rag_eval/run.sh rag_eval.run_retrieval --split dev --configs retriever
    rag_eval/run.sh rag_eval.run_retrieval --split test --configs all --final   # run ONCE at the end

Writes rag_eval/results/<timestamp>_<split>/:
    config.json, per_question.jsonl, summary.csv (config x question-type, mean + 95% CI)
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict
from datetime import datetime

from . import RESULTS_DIR
from .benchmark import QUESTION_TYPES, load_split
from .chunkers import build_chunks
from .corpus import load_corpus
from .experiments import RetrievalConfig, resolve
from .metrics import bootstrap_ci, doc_ranking, score_question
from .retrievers import BM25Index, DenseIndex, Hit, ProductionReranker, QueryTranslator, cap_per_doc, rrf_fuse


class Runner:
    def __init__(self):
        self.corpus = load_corpus()
        self._chunks, self._dense, self._bm25 = {}, {}, {}
        self._emb = None
        self._reranker = None
        self._translator = None

    def chunks(self, cfg: RetrievalConfig):
        key = cfg.chunk.key
        if key not in self._chunks:
            self._chunks[key] = build_chunks(self.corpus, cfg.chunk)
            print(f"[chunks] {key}: {len(self._chunks[key])} chunks", file=sys.stderr)
        return self._chunks[key]

    def dense(self, cfg):
        key = cfg.chunk.key
        if key not in self._dense:
            if self._emb is None:
                from .cache import EmbeddingCache

                self._emb = EmbeddingCache()
            self._dense[key] = DenseIndex(self.chunks(cfg), self._emb, label=key)
        return self._dense[key]

    def bm25(self, cfg):
        key = cfg.chunk.key
        if key not in self._bm25:
            self._bm25[key] = BM25Index(self.chunks(cfg))
        return self._bm25[key]

    def reranker(self):
        if self._reranker is None:
            self._reranker = ProductionReranker(self.corpus)
        return self._reranker

    def translate(self, query: str) -> str:
        if self._translator is None:
            self._translator = QueryTranslator()
        return self._translator(query)

    def _dense_search(self, cfg, queries: list[str], k: int) -> list[Hit]:
        """Dense search; with several query variants keep each chunk's best score."""
        best: dict[str, Hit] = {}
        for q in queries:
            for h in self.dense(cfg).search(q, k):
                if h.chunk.cid not in best or h.score > best[h.chunk.cid].score:
                    best[h.chunk.cid] = h
        return sorted(best.values(), key=lambda h: -h.score)[:k]

    def candidates(self, cfg: RetrievalConfig, query: str) -> tuple[list[Hit], float | None, str]:
        """Return candidate hits, the top dense cosine (for abstention analysis) and the lexical query."""
        queries, lexical = [query], query
        if cfg.translate and QueryTranslator.needs(query):
            lexical = self.translate(query)
            queries.append(lexical)
        k = cfg.top_k if cfg.max_per_doc <= 0 else cfg.top_k * 3  # extra depth so the cap can fill
        if cfg.method == "dense":
            hits = self._dense_search(cfg, queries, k)
            return hits, hits[0].score if hits else None, lexical
        if cfg.method == "bm25":
            return self.bm25(cfg).search(lexical, k), None, lexical
        if cfg.method == "hybrid":
            depth = max(k * 5, 50)
            d = self._dense_search(cfg, queries, depth)
            b = self.bm25(cfg).search(lexical, depth)
            fused = rrf_fuse([d, b], k, cfg.rrf_k, [cfg.w_dense, cfg.w_bm25])
            return fused, d[0].score if d else None, lexical
        raise ValueError(cfg.method)

    def run_one(self, cfg: RetrievalConfig, q) -> dict:
        t0 = time.perf_counter()
        hits, top_dense, lexical = self.candidates(cfg, q.question)
        retrieve_ms = (time.perf_counter() - t0) * 1000
        rerank_info = None
        if cfg.max_per_doc > 0:
            # candidates stay top_k chunks, but spread over more articles
            hits = cap_per_doc(hits, cfg.top_k, max(cfg.max_per_doc, 2)) if cfg.rerank else hits
        if cfg.rerank:
            # Production rerank() skips the LLM when len(candidates) <= top_n, so never ask for all.
            # Without a cap: top_n = final_k (identical to production). With a cap we need a longer
            # ordering to fill from: keep all but the lowest-scored candidate.
            cands = hits[: cfg.top_k]
            top_n = cfg.final_k if cfg.max_per_doc <= 0 else max(cfg.final_k, len(cands) - 1)
            ranked, rerank_info = self.reranker().rerank(q.question, cands, top_n, cfg.rerank_chars)
            final = cap_per_doc(ranked, cfg.final_k, cfg.max_per_doc)
        else:
            final = cap_per_doc(hits, cfg.final_k, cfg.max_per_doc)
        hits = hits[: cfg.top_k]

        cand_docs = doc_ranking([h.chunk.aid for h in hits])
        final_docs = doc_ranking([h.chunk.aid for h in final])
        rec = {
            "qid": q.qid, "type": q.type, "question": q.question, "gold": q.gold_docs,
            "distractor": (q.distractor or {}).get("doc"),
            "cand_chunks": [[h.chunk.cid, round(h.score, 4)] for h in hits],
            "final_chunks": [[h.chunk.cid, round(h.score, 4)] for h in final],
            "cand_docs": cand_docs, "final_docs": final_docs,
            "top_dense_score": top_dense,
            "lexical_query": lexical if lexical != q.question else None,
            "retrieve_ms": round(retrieve_ms, 1), "rerank": rerank_info,
        }
        if q.answerable:
            rec["metrics"] = score_question(cand_docs, final_docs, set(q.gold_docs), cfg.final_k)
            rec["metrics"][f"cand_evidence@{cfg.top_k}"] = evidence_recall(q, hits)
            rec["metrics"][f"final_evidence@{cfg.final_k}"] = evidence_recall(q, final)
        return rec


def _n(text: str) -> str:
    return re.sub(r"\s+", "", text)


def evidence_recall(q, hits: list[Hit]) -> float:
    """Share of gold evidence quotes that appear verbatim inside one of the given chunks
    (stricter than doc-level hit: the right article but the wrong chunk scores 0)."""
    quotes = [(e["doc"], _n(e["quote"])) for e in q.evidence if e.get("quote")]
    if not quotes:
        return float("nan")
    texts = [(h.chunk.aid, _n(h.chunk.text)) for h in hits]
    found = sum(any(aid == doc and quote in t for aid, t in texts) for doc, quote in quotes)
    return found / len(quotes)


def summarise(records: list[dict]) -> list[dict]:
    rows = []
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        if "metrics" in r:
            groups["ALL"].append(r)
            groups[r["type"]].append(r)
    for qtype in ["ALL", *QUESTION_TYPES]:
        recs = groups.get(qtype)
        if not recs:
            continue
        row = {"type": qtype, "n": len(recs)}
        for metric in recs[0]["metrics"]:
            vals = [r["metrics"][metric] for r in recs if r["metrics"][metric] == r["metrics"][metric]]
            mean, lo, hi = bootstrap_ci(vals)
            row[metric] = round(mean, 4)
            row[f"{metric}_ci"] = f"[{lo:.3f},{hi:.3f}]"
        rows.append(row)
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", choices=["dev", "test"], default="dev")
    ap.add_argument("--configs", default="free", help="comma list of config names or groups")
    ap.add_argument("--verified-only", action="store_true", help="skip questions not yet verified")
    ap.add_argument("--final", action="store_true", help="required to touch the held-out test split")
    ap.add_argument("--out", default="", help="output dir (default: results/<ts>_<split>)")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args(argv)

    if args.split == "test" and not args.final:
        print("Refusing to run on the test split without --final. Tune on dev; run test once.", file=sys.stderr)
        return 2

    questions = load_split(args.split, verified_only=args.verified_only)
    if not questions:
        print(f"no questions in {args.split}", file=sys.stderr)
        return 1
    configs = resolve(args.configs)

    out = RESULTS_DIR / (args.out or f"{datetime.now():%Y%m%d-%H%M%S}_{args.split}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "config.json").write_text(
        json.dumps(
            {"split": args.split, "n_questions": len(questions), "verified_only": args.verified_only,
             "configs": [c.to_dict() for c in configs]},
            ensure_ascii=False, indent=2,
        ),
        encoding="utf-8",
    )

    runner = Runner()
    summary_rows = []
    with (out / "per_question.jsonl").open("w", encoding="utf-8") as fq:
        for cfg in configs:
            print(f"[run] {cfg.name}", file=sys.stderr)
            # build indexes once before fanning out (they are lazily created)
            if cfg.method in ("dense", "hybrid"):
                runner.dense(cfg)
            if cfg.method in ("bm25", "hybrid"):
                runner.bm25(cfg)
            if cfg.rerank:
                runner.reranker()
            with ThreadPoolExecutor(args.workers) as ex:
                records = list(ex.map(lambda q: runner.run_one(cfg, q), questions))
            for rec in records:
                rec["config"] = cfg.name
                fq.write(json.dumps(rec, ensure_ascii=False) + "\n")
            for row in summarise(records):
                summary_rows.append({"config": cfg.name, **row})

    fields = list(dict.fromkeys(k for row in summary_rows for k in row))
    with (out / "summary.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(summary_rows)

    show = ["cand_recall@10", "final_hit@3", "final_all@3", "final_mrr", "final_evidence@3"]
    print(f"\n{'config':<24}{'type':<15}{'n':>4}" + "".join(f"{m:>16}" for m in show))
    for row in summary_rows:
        print(f"{row['config']:<24}{row['type']:<15}{row['n']:>4}" + "".join(f"{row.get(m, float('nan')):>16.3f}" for m in show))
    print(f"\nresults -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

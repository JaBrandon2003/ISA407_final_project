"""Second, automatic check of the benchmark (complements the human review).

Answerable items: an LLM compares the reference answer with the full gold article(s) and with the
non-gold passages that hybrid search returns (to catch ambiguous questions).
Unanswerable items: an LLM checks the top-10 hybrid (dense + BM25, translated) passages of the whole
collection, a stricter test than the top-5 dense check used while drafting.

    rag_eval/run.sh rag_eval.verify_benchmark dev        # -> data/verify_dev.csv
"""

from __future__ import annotations

import argparse
import csv
import sys
from concurrent.futures import ThreadPoolExecutor

from . import DATA_DIR
from .benchmark import load_split
from .build_benchmark import LLM, MAX_CHARS, _tpl
from .experiments import CONFIGS
from .run_retrieval import Runner

CFG = CONFIGS["hybrid_tr"]


def check(item, runner: Runner, llm: LLM) -> dict:
    hits, _, _ = runner.candidates(CFG, item.question)
    hits = hits[:10]
    row = {"qid": item.qid, "type": item.type, "question": item.question, "answer": item.answer,
           "gold": " ".join(item.gold_docs)}
    if item.answerable:
        gold = "\n\n".join(
            f"### Article {d}: {runner.corpus[d].title}\n{runner.corpus[d].text[:MAX_CHARS]}" for d in item.gold_docs
        )
        others = [h for h in hits if h.chunk.aid not in item.gold_docs][:5]
        oth = "\n\n".join(f"[article {h.chunk.aid}] {h.chunk.text[:600]}" for h in others) or "(none)"
        out = llm.json(_tpl("verify_answerable").format(question=item.question, answer=item.answer,
                                                         gold=gold, others=oth), temperature=0)
        ok = out.get("answer_correct") == "yes" and not out.get("ambiguous")
        row.update(verdict=out.get("answer_correct"), ambiguous=out.get("ambiguous"),
                   problem=out.get("problem", ""), flag="" if ok else "CHECK")
    else:
        ctx = "\n\n".join(f"[{i + 1}] (article {h.chunk.aid}) {h.chunk.text[:600]}" for i, h in enumerate(hits))
        out = llm.json(_tpl("verify_unanswerable").format(question=item.question, context=ctx), temperature=0)
        p = out.get("evidence_passage")
        src = hits[p - 1].chunk.aid if isinstance(p, int) and 0 < p <= len(hits) else ""
        row.update(verdict=out.get("verdict"), ambiguous="", problem=f"{out.get('reason', '')} {f'(article {src})' if src else ''}".strip(),
                   flag="" if out.get("verdict") == "no" else "CHECK")
    return row


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("split", choices=["dev", "test"])
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args(argv)
    items = load_split(args.split)
    runner, llm = Runner(), LLM()
    runner.dense(CFG), runner.bm25(CFG)  # build indexes before threading
    with ThreadPoolExecutor(args.workers) as ex:
        rows = list(ex.map(lambda it: check(it, runner, llm), items))
    out = DATA_DIR / f"verify_{args.split}.csv"
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    flagged = [r for r in rows if r["flag"]]
    print(f"{len(rows)} checked, {len(flagged)} flagged -> {out}")
    for r in flagged:
        print(f"  {r['qid']} [{r['type']}] verdict={r['verdict']} ambiguous={r['ambiguous']}: {r['problem']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Error analysis for a retrieval run.

    rag_eval/run.sh rag_eval.analyze rag_eval/results/<run> [--config system] [--examples 5]

Failure categories (answerable questions, judged on the final_k chunks given to the LLM):
  ok          every gold article is in the final list AND every evidence quote is in a final chunk
  wrong_chunk right article(s) in the final list, but the chunk holding the evidence is not
  partial     multi_doc: some but not all gold articles in the final list
  confused    disambiguation: the distractor article is in the final list, the gold is not
  rank_loss   gold was among the top_k candidates but was dropped before the final list
  miss        gold never reached the candidate list (embedding / lexical mismatch)
Also reports redundancy (distinct articles among the final chunks) and, for
unanswerable questions, how well the top dense score separates them (AUROC).

Writes <run>/analysis_<config>.md
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from .corpus import load_corpus

CATS = ["ok", "wrong_chunk", "partial", "confused", "rank_loss", "miss"]


def categorise(r: dict) -> str:
    gold = set(r["gold"])
    final, cand = set(r["final_docs"]), set(r["cand_docs"])
    if gold <= final:
        ev = next((v for k, v in (r.get("metrics") or {}).items() if k.startswith("final_evidence@")), 1.0)
        return "ok" if ev != ev or ev >= 1.0 else "wrong_chunk"  # ev != ev: NaN (no quotes)
    if gold & final:
        return "partial"
    if r.get("distractor") and r["distractor"] in final:
        return "confused"
    if gold & cand:
        return "rank_loss"
    return "miss"


def auroc(pos: list[float], neg: list[float]) -> float:
    """P(score_pos > score_neg): positives = answerable (should score higher)."""
    if not pos or not neg:
        return float("nan")
    p, n = np.asarray(pos)[:, None], np.asarray(neg)[None, :]
    return float((p > n).mean() + 0.5 * (p == n).mean())


def best_threshold(pos, neg):
    best = (0.0, None)
    for t in sorted(set(pos) | set(neg)):
        acc = (sum(x >= t for x in pos) + sum(x < t for x in neg)) / (len(pos) + len(neg))
        if acc > best[0]:
            best = (acc, t)
    return best


def analyse(records: list[dict], corpus, n_examples: int) -> str:
    title = lambda a: corpus[a].title[:28] if a in corpus else a  # noqa: E731
    ans = [r for r in records if r["type"] != "unanswerable"]
    unans = [r for r in records if r["type"] == "unanswerable"]
    cats = defaultdict(Counter)
    examples = defaultdict(list)
    for r in ans:
        c = categorise(r)
        cats[r["type"]][c] += 1
        cats["ALL"][c] += 1
        if c != "ok":
            examples[c].append(r)

    out = ["| type | n | " + " | ".join(CATS) + " |", "|---|---|" + "---|" * len(CATS)]
    for t in ["ALL"] + sorted(k for k in cats if k != "ALL"):
        n = sum(cats[t].values())
        out.append(f"| {t} | {n} | " + " | ".join(f"{cats[t][c]} ({cats[t][c] / n:.0%})" for c in CATS) + " |")

    distinct = [len(set(cid.split('#')[0] for cid, _ in r["final_chunks"])) for r in records]
    out += ["", f"**Redundancy**: mean distinct articles among final chunks = {np.mean(distinct):.2f} "
            f"(final lists with only 1 article: {sum(d == 1 for d in distinct)}/{len(distinct)})"]

    pos = [r["top_dense_score"] for r in ans if r.get("top_dense_score") is not None]
    neg = [r["top_dense_score"] for r in unans if r.get("top_dense_score") is not None]
    if pos and neg:
        acc, t = best_threshold(pos, neg)
        out += ["", f"**Abstention signal** (top dense cosine): answerable mean {np.mean(pos):.3f}, "
                f"unanswerable mean {np.mean(neg):.3f}, AUROC {auroc(pos, neg):.3f}, "
                f"best single threshold {t:.3f} -> accuracy {acc:.1%} (optimistic: tuned on the same data)"]

    for c in CATS[1:]:
        if not examples[c]:
            continue
        out += ["", f"### {c} ({len(examples[c])})"]
        for r in examples[c][:n_examples]:
            out.append(f"- **{r['qid']}** [{r['type']}] {r['question']}")
            out.append("  - gold: " + "; ".join(f"{a} {title(a)}" for a in r["gold"]))
            if r.get("distractor"):
                out.append(f"  - distractor: {r['distractor']} {title(r['distractor'])}")
            out.append("  - final: " + "; ".join(f"{a} {title(a)}" for a in r["final_docs"]))
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--config", default="", help="default: every config in the run")
    ap.add_argument("--examples", type=int, default=5)
    args = ap.parse_args(argv)

    by_cfg = defaultdict(list)
    for line in (args.run_dir / "per_question.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        by_cfg[r["config"]].append(r)
    corpus = load_corpus()
    for cfg in [args.config] if args.config else list(by_cfg):
        md = f"# Error analysis: {cfg}\n\n" + analyse(by_cfg[cfg], corpus, args.examples)
        path = args.run_dir / f"analysis_{cfg.replace('+', '_')}.md"
        path.write_text(md, encoding="utf-8")
        print(md + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

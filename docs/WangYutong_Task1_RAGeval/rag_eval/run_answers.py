"""End-to-end evaluation: retrieval pipeline -> answer LLM -> LLM judge.

    rag_eval/run.sh rag_eval.run_answers --split dev --configs system,hybrid_tr_div1
    rag_eval/run.sh rag_eval.run_answers --split test --configs system,<best> --final
    rag_eval/run.sh rag_eval.run_answers --human-sample rag_eval/results/<run> --n 30   # export for manual grading
    rag_eval/run.sh rag_eval.run_answers --agreement rag_eval/results/<run>/human_sample.csv

The answer and judge prompts are in rag_eval/prompts/{answer,judge}.md. One fixed model
(LLM_MODEL) is used for answering and judging; record this as a limitation (self-preference).
Every pipeline gets the same answer prompt, so differences come from retrieval only.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from . import EVAL_ROOT, RESULTS_DIR
from .benchmark import QUESTION_TYPES, load_split
from .cache import JsonCache
from .experiments import resolve
from .metrics import bootstrap_ci
from .run_retrieval import Runner

SUPPORT_SCORE = {"all": 1.0, "some": 0.5, "none": 0.0}


class Chat:
    def __init__(self):
        from openai import OpenAI

        from campus_rag.config import get_settings

        self.s = get_settings()
        self.client = OpenAI(api_key=self.s.llm_api_key, base_url=self.s.llm_base_url, timeout=120)
        self.cache = JsonCache("answers.sqlite")

    def __call__(self, prompt: str, *, json_mode: bool = False) -> dict:
        key = (self.s.llm_model, str(json_mode), prompt)
        hit = self.cache.get(*key)
        if hit is not None:
            return {**hit, "cached": True}
        t0 = time.perf_counter()
        kw = {"response_format": {"type": "json_object"}} if json_mode else {}
        resp = self.client.chat.completions.create(
            model=self.s.llm_model, temperature=0, messages=[{"role": "user", "content": prompt}], **kw
        )
        usage = resp.usage
        out = {
            "text": resp.choices[0].message.content or "",
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "prompt_tokens": getattr(usage, "prompt_tokens", 0),
            "completion_tokens": getattr(usage, "completion_tokens", 0),
        }
        self.cache.put(out, *key)
        return {**out, "cached": False}


def _passages(runner: Runner, cids: list[str], chunks_by_id) -> str:
    out = []
    for i, cid in enumerate(cids, 1):
        c = chunks_by_id[cid]
        art = runner.corpus[c.aid]
        out.append(f"[{i}] (title: {art.title}; url: {art.url})\n{c.body}")
    return "\n\n".join(out)


def evaluate(args) -> int:
    if args.split == "test" and not args.final:
        print("Refusing to run on the test split without --final.", file=sys.stderr)
        return 2
    questions = load_split(args.split, verified_only=args.verified_only)
    configs = resolve(args.configs)
    runner, chat = Runner(), Chat()
    ans_tpl = (EVAL_ROOT / "prompts" / "answer.md").read_text(encoding="utf-8")
    judge_tpl = (EVAL_ROOT / "prompts" / "judge.md").read_text(encoding="utf-8")

    out = RESULTS_DIR / (args.out or f"{datetime.now():%Y%m%d-%H%M%S}_answers_{args.split}")
    out.mkdir(parents=True, exist_ok=True)
    records = []
    for cfg in configs:
        print(f"[run] {cfg.name}", file=sys.stderr)
        chunks_by_id = {c.cid: c for c in runner.chunks(cfg)}
        retrieved = []
        for q in questions:  # retrieval sequentially (shares caches / indexes)
            r = runner.run_one(cfg, q)
            retrieved.append((q, r))

        def one(item):
            q, r = item
            cids = [cid for cid, _ in r["final_chunks"]]
            passages = _passages(runner, cids, chunks_by_id)
            ans = chat(ans_tpl.format(question=q.question, passages=passages))
            jd = chat(judge_tpl.format(question=q.question, qtype=q.type, reference=q.answer,
                                       passages=passages, answer=ans["text"]), json_mode=True)
            try:
                judge = json.loads(jd["text"])
            except json.JSONDecodeError:
                judge = {"correctness": None, "abstained": None, "citation_support": None, "reason": jd["text"][:200]}
            rerank_ms = (r.get("rerank") or {}).get("latency_ms", 0) if r.get("rerank") else 0
            return {
                "config": cfg.name, "qid": q.qid, "type": q.type, "question": q.question,
                "reference": q.answer, "final_chunks": cids, "answer": ans["text"], "judge": judge,
                "retrieve_ms": r["retrieve_ms"], "rerank_ms": rerank_ms, "answer_ms": ans["latency_ms"],
                "answer_tokens": ans["prompt_tokens"] + ans["completion_tokens"],
                "retrieval_hit": (r.get("metrics") or {}).get("final_hit@3"),
            }

        with ThreadPoolExecutor(args.workers) as ex:
            records.extend(ex.map(one, retrieved))

    with (out / "answers.jsonl").open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    rows = []
    for cfg in configs:
        recs = [r for r in records if r["config"] == cfg.name]
        groups = defaultdict(list)
        for r in recs:
            groups["ALL"].append(r)
            groups[r["type"]].append(r)
            if r["type"] != "unanswerable":
                groups["ANSWERABLE"].append(r)
        for t in ["ALL", "ANSWERABLE", *QUESTION_TYPES]:
            g = groups.get(t)
            if not g:
                continue
            corr = [r["judge"].get("correctness") for r in g if r["judge"].get("correctness") is not None]
            abst = [float(bool(r["judge"].get("abstained"))) for r in g]
            sup = [SUPPORT_SCORE[r["judge"]["citation_support"]] for r in g
                   if r["judge"].get("citation_support") in SUPPORT_SCORE]
            m, lo, hi = bootstrap_ci([float(x) for x in corr])
            rows.append({
                "config": cfg.name, "type": t, "n": len(g),
                "correctness": round(m, 4), "correctness_ci": f"[{lo:.3f},{hi:.3f}]",
                "abstain_rate": round(sum(abst) / len(abst), 4),
                "citation_support": round(sum(sup) / len(sup), 4) if sup else None,
                "no_citation_rate": round(sum(r["judge"].get("citation_support") == "no_citation" for r in g) / len(g), 4),
                "mean_total_ms": round(sum(r["retrieve_ms"] + r["rerank_ms"] + r["answer_ms"] for r in g) / len(g)),
                "mean_answer_tokens": round(sum(r["answer_tokens"] for r in g) / len(g)),
            })
    with (out / "answer_summary.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"\n{'config':<24}{'type':<15}{'n':>4}{'correct':>9}{'abstain':>9}{'cite_sup':>9}{'ms':>8}")
    for r in rows:
        cs = "" if r["citation_support"] is None else f"{r['citation_support']:.3f}"
        print(f"{r['config']:<24}{r['type']:<15}{r['n']:>4}{r['correctness']:>9.3f}{r['abstain_rate']:>9.3f}{cs:>9}{r['mean_total_ms']:>8}")
    print(f"\nresults -> {out}")
    return 0


def human_sample(run_dir: Path, n: int, seed: int) -> int:
    recs = [json.loads(x) for x in (run_dir / "answers.jsonl").read_text(encoding="utf-8").splitlines()]
    random.Random(seed).shuffle(recs)
    sample = recs[:n]
    path = run_dir / "human_sample.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["config", "qid", "type", "question", "reference", "answer",
                    "human_correctness(0/0.5/1)", "human_abstained(1/0)", "judge_correctness", "judge_abstained"])
        for r in sample:
            w.writerow([r["config"], r["qid"], r["type"], r["question"], r["reference"], r["answer"],
                        "", "", r["judge"].get("correctness"), int(bool(r["judge"].get("abstained")))])
    print(f"{len(sample)} rows -> {path}\nFill the human_* columns WITHOUT looking at the judge_* columns (hide them first).")
    return 0


def cohen_kappa(a: list, b: list) -> float:
    labels = sorted(set(a) | set(b))
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(l) / n) * (b.count(l) / n) for l in labels)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def agreement(path: Path) -> int:
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    rows = [r for r in rows if r["human_correctness(0/0.5/1)"].strip()]
    h = [float(r["human_correctness(0/0.5/1)"]) for r in rows]
    j = [float(r["judge_correctness"]) for r in rows]
    acc = sum(x == y for x, y in zip(h, j)) / len(rows)
    print(f"n={len(rows)}  exact agreement={acc:.1%}  Cohen's kappa={cohen_kappa(h, j):.3f}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", choices=["dev", "test"], default="dev")
    ap.add_argument("--configs", default="system")
    ap.add_argument("--verified-only", action="store_true")
    ap.add_argument("--final", action="store_true")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", default="")
    ap.add_argument("--human-sample", type=Path)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--agreement", type=Path)
    args = ap.parse_args(argv)
    if args.human_sample:
        return human_sample(args.human_sample, args.n, args.seed)
    if args.agreement:
        return agreement(args.agreement)
    return evaluate(args)


if __name__ == "__main__":
    sys.exit(main())

"""Paired significance test between two configs of the same run.

    rag_eval/run.sh rag_eval.compare rag_eval/results/<run> dense hybrid --metric final_hit@3
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .metrics import paired_bootstrap


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--metric", default="final_hit@3")
    ap.add_argument("--type", default="", help="restrict to one question type")
    args = ap.parse_args(argv)

    vals: dict[str, dict[str, float]] = {args.a: {}, args.b: {}}
    for line in (args.run_dir / "per_question.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r["config"] in vals and "metrics" in r and (not args.type or r["type"] == args.type):
            vals[r["config"]][r["qid"]] = r["metrics"][args.metric]
    qids = sorted(set(vals[args.a]) & set(vals[args.b]))
    if not qids:
        print("no overlapping questions", file=sys.stderr)
        return 1
    res = paired_bootstrap([vals[args.a][q] for q in qids], [vals[args.b][q] for q in qids])
    print(f"{args.metric}: {args.b} - {args.a} = {res['delta']:+.3f} "
          f"95% CI [{res['ci_low']:+.3f}, {res['ci_high']:+.3f}], p={res['p']:.3f}, n={res['n']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

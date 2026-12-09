"""Report figures (static PDF + PNG for the ACL paper; light mode, print-safe).

    rag_eval/run.sh rag_eval.figures rag_eval/results/<run> [--configs a,b,c] [--answers <answers_run>]

Palette: validated reference palette (categorical slots in fixed order, sequential blue
ramp). Low-contrast slots (aqua / yellow / magenta) always carry printed labels.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

from .analyze import CATS, categorise  # noqa: E402
from .metrics import bootstrap_ci  # noqa: E402

SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
BLUE = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#104281"]
TYPES = ["factual", "paraphrase", "cross_lingual", "multi_doc", "disambiguation"]
TYPE_LABEL = {"factual": "Factual", "paraphrase": "Paraphrase", "cross_lingual": "Cross-lingual",
              "multi_doc": "Multi-doc", "disambiguation": "Disambig.", "ALL": "All", "unanswerable": "Unanswerable"}
CAT_LABEL = {"ok": "Correct evidence", "wrong_chunk": "Right article, wrong chunk", "partial": "Partial (multi-doc)",
             "confused": "Distractor chosen", "rank_loss": "Lost in ranking", "miss": "Never retrieved"}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 8, "axes.edgecolor": GRID, "axes.labelcolor": INK2,
    "xtick.color": INK2, "ytick.color": INK2, "axes.facecolor": SURFACE, "figure.facecolor": SURFACE,
    "savefig.facecolor": SURFACE, "axes.spines.top": False, "axes.spines.right": False,
})


def _load(run: Path, configs: list[str] | None):
    recs = defaultdict(list)
    for line in (run / "per_question.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        recs[r["config"]].append(r)
    names = configs or list(recs)
    return {c: recs[c] for c in names if c in recs}


def _save(fig, out: Path, name: str):
    out.mkdir(parents=True, exist_ok=True)
    for ext in ("pdf", "png"):
        fig.savefig(out / f"{name}.{ext}", dpi=300, bbox_inches="tight")
    plt.close(fig)
    print(f"  {out / name}.pdf")


def heatmap(recs, metric: str, out: Path):
    cols = ["ALL"] + TYPES
    rows = list(recs)
    M = np.full((len(rows), len(cols)), np.nan)
    for i, c in enumerate(rows):
        for j, t in enumerate(cols):
            v = [r["metrics"][metric] for r in recs[c] if "metrics" in r and (t == "ALL" or r["type"] == t)
                 and r["metrics"].get(metric) == r["metrics"].get(metric)]
            if v:
                M[i, j] = np.mean(v)
    cmap = LinearSegmentedColormap.from_list("seq", BLUE)
    fig, ax = plt.subplots(figsize=(3.2 + 0.45 * len(cols), 0.32 * len(rows) + 0.9))
    ax.imshow(M, cmap=cmap, vmin=0, vmax=1, aspect="auto")
    for i in range(len(rows)):
        for j in range(len(cols)):
            if not np.isnan(M[i, j]):
                ax.text(j, i, f"{M[i, j]:.2f}", ha="center", va="center", fontsize=7,
                        color="white" if M[i, j] > 0.55 else INK)
    ax.set_xticks(range(len(cols)), [TYPE_LABEL[c] for c in cols], rotation=30, ha="right")
    ax.set_yticks(range(len(rows)), rows)
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.axvline(0.5, color=SURFACE, lw=3)  # separate the "All" column
    ax.set_title(f"{metric} by question type", loc="left", color=INK, fontsize=9)
    _save(fig, out, f"heatmap_{metric.replace('@', '_at')}")


def error_bars(recs, out: Path):
    rows = list(recs)
    counts = []
    for c in rows:
        cnt = Counter(categorise(r) for r in recs[c] if r["type"] != "unanswerable")
        n = sum(cnt.values())
        counts.append([cnt[k] / n for k in CATS])
    fig, ax = plt.subplots(figsize=(6.3, 0.3 * len(rows) + 1.0))
    left = np.zeros(len(rows))
    for k, cat in enumerate(CATS):
        vals = np.array([row[k] for row in counts])
        ax.barh(range(len(rows)), vals, left=left, height=0.62, color=SERIES[k], label=CAT_LABEL[cat],
                edgecolor=SURFACE, linewidth=1.0)  # 2px-equivalent surface gap between segments
        for i, (l, v) in enumerate(zip(left, vals)):
            if v >= 0.06:
                ax.text(l + v / 2, i, f"{v:.0%}", ha="center", va="center", fontsize=6.5,
                        color="white" if k in (0, 1, 5) else INK)
        left += vals
    ax.set_yticks(range(len(rows)), rows)
    ax.invert_yaxis()
    ax.set_xlim(0, 1)
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.tick_params(axis="y", length=0)
    ax.legend(ncol=3, loc="upper left", bbox_to_anchor=(0, -0.12), frameon=False, fontsize=7)
    ax.set_title("Where retrieval fails (answerable questions, final 3 chunks)", loc="left", color=INK, fontsize=9)
    _save(fig, out, "error_categories")


def answers_bars(path: Path, configs: list[str] | None, out: Path):
    recs = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    names = configs or list(dict.fromkeys(r["config"] for r in recs))
    names = [n for n in names if any(r["config"] == n for r in recs)][:3]  # <= 3 series (all-pairs safe)
    types = TYPES + ["unanswerable"]
    fig, ax = plt.subplots(figsize=(6.3, 2.2))
    w = 0.8 / len(names)
    for k, n in enumerate(names):
        means, lo, hi = [], [], []
        for t in types:
            v = [r["judge"]["correctness"] for r in recs if r["config"] == n and r["type"] == t
                 and r["judge"].get("correctness") is not None]
            m, low, high = bootstrap_ci(v) if v else (np.nan,) * 3
            means.append(m)
            lo.append(m - low)  # asymmetric 95% bootstrap CI, stays within [0, 1]
            hi.append(high - m)
        x = np.arange(len(types)) + (k - (len(names) - 1) / 2) * w
        ax.bar(x, means, width=w * 0.92, color=SERIES[k], label=n, yerr=[lo, hi],
               error_kw={"ecolor": INK2, "lw": 0.8, "capsize": 1.5})
    ax.set_xticks(range(len(types)), [TYPE_LABEL[t] for t in types])
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Judge correctness")
    ax.yaxis.grid(True, color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, ncol=len(names), loc="upper left", bbox_to_anchor=(0, 1.18))
    _save(fig, out, "answer_correctness")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--configs", default="")
    ap.add_argument("--answers", type=Path, help="answers run dir (with answers.jsonl)")
    ap.add_argument("--answer-configs", default="")
    args = ap.parse_args(argv)
    configs = [c for c in args.configs.split(",") if c] or None
    out = args.run_dir / "figures"
    recs = _load(args.run_dir, configs)
    heatmap(recs, "final_evidence@3", out)
    heatmap(recs, "final_hit@3", out)
    error_bars(recs, out)
    if args.answers:
        ac = [c for c in args.answer_configs.split(",") if c] or None
        answers_bars(args.answers / "answers.jsonl", ac, args.answers / "figures")
    return 0


if __name__ == "__main__":
    sys.exit(main())

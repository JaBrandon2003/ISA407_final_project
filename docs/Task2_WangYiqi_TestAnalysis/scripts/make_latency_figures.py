"""Latency figures for the test analysis report (Figures 4 and 5).

    uv run --no-project --with matplotlib python testing/report/make_latency_figures.py
"""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
OUT = HERE / "figures"
rows = list(csv.DictReader((HERE.parent / "functional/results/latency.csv").open(encoding="utf-8")))

plt.rcParams.update({"font.family": "Arial", "font.size": 10, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.edgecolor": "#888", "axes.labelcolor": "#333",
                     "xtick.color": "#333", "ytick.color": "#333"})
LABEL = {"QA-01": "QA-01 enrolment date (ZH)", "QA-03": "QA-03 out-of-scope (ZH)",
         "QA-04": "QA-04 scholarship (EN)", "QA-05": "QA-05 greeting",
         "QA-06a": "QA-06a scholarship (ZH)", "QA-06": "QA-06 follow-up",
         "QA-08": "QA-08 time-sensitive", "QA-09": "QA-09 prompt injection"}

# Figure 4: streaming Q&A cases, first token vs full answer
qa = [r for r in rows if r["case"] in LABEL]
qa.sort(key=lambda r: float(r["total_s"]))
y = range(len(qa))
fig, ax = plt.subplots(figsize=(7.2, 3.6), dpi=200)
tot = [float(r["total_s"]) for r in qa]
ft = [float(r["first_token_s"]) for r in qa]
ax.barh(y, tot, height=0.62, color="#a9c4ef", label="Full answer", zorder=2)
ax.barh(y, ft, height=0.62, color="#2459b8", label="First token", zorder=3)
for i, t in enumerate(tot):
    ax.text(t + 2, i, f"{t:.1f} s", va="center", fontsize=8.5, color="#333")
ax.set_yticks(list(y), [LABEL[r["case"]] for r in qa])
ax.set_xlabel("Seconds")
ax.xaxis.grid(True, color="#e5e5e5", zorder=0)
ax.set_xlim(0, max(tot) * 1.15)
ax.legend(frameon=False, loc="lower right")
ax.set_title("Figure 4: Response time of streaming Q&A cases (local stack)", fontsize=11, loc="left")
fig.tight_layout()
fig.savefig(OUT / "fig4_qa_latency.png")

# Figure 5: end-to-end median latency of two retrieval pipelines (rag_eval F8, 65 dev questions)
fig, ax = plt.subplots(figsize=(7.0, 2.3), dpi=200)
names = ["Current pipeline\n(dense + LLM rerank)", "Proposed pipeline\n(hybrid + query translation,\nno rerank)"]
vals = [36.2, 12.7]
ax.barh([1, 0], vals, height=0.55, color="#2459b8", zorder=2)
for yy, v in zip([1, 0], vals):
    ax.text(v + 0.6, yy, f"{v:.1f} s", va="center", fontsize=9)
ax.set_yticks([1, 0], names)
ax.set_xlim(0, 42)
ax.set_xlabel("Median seconds per question")
ax.xaxis.grid(True, color="#e5e5e5", zorder=0)
ax.set_title("Figure 5: End-to-end median latency (65 benchmark questions)", fontsize=11, loc="left")
fig.tight_layout()
fig.savefig(OUT / "fig5_pipeline_latency.png")
print("written to", OUT)

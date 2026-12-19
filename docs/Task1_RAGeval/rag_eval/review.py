"""Human verification of benchmark candidates via a spreadsheet.

    rag_eval/run.sh rag_eval.review export dev      # -> rag_eval/data/review_dev.csv (open in Excel / Numbers)
    rag_eval/run.sh rag_eval.review import dev      # apply your decisions back to dev.jsonl

In the CSV fill `keep` with y (correct as is), e (keep after the edits in fix_* columns)
or n (discard). Leave it empty to decide later. Checklist per question:
  1. Would a real student ask this?  2. Is the answer correct and complete according to the
  context?  3. Is the question unambiguous (only one right answer in the whole collection)?
  4. Is the type right?  5. unanswerable: is it really absent? (search the articles folder)
Import marks kept items verified=true, annotator=<--annotator>, and writes the discard
rate to review_log.json (report it: it shows the drafts were filtered, not taken blindly).
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime

from . import DATA_DIR
from .corpus import load_corpus

COLS = ["qid", "type", "keep", "question", "answer", "fix_question", "fix_answer", "fix_type",
        "comment", "question_en", "gold", "evidence_in_context", "distractor", "auto_notes"]


def _context(text: str, quote: str, width: int = 80) -> str:
    flat = re.sub(r"\s+", " ", text)
    q = re.sub(r"\s+", " ", quote).strip()
    i = flat.find(q)
    if i < 0:  # whitespace differences: fall back to a space-free search
        return f"[quote not located verbatim] {quote}"
    return f"…{flat[max(0, i - width):i]}【{q}】{flat[i + len(q):i + len(q) + width]}…"


def export(split: str) -> int:
    corpus = load_corpus()
    rows = [json.loads(x) for x in (DATA_DIR / f"{split}.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    path = DATA_DIR / f"review_{split}.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        for r in rows:
            ev = []
            for e in r.get("evidence", []):
                a = corpus[e["doc"]]
                ev.append(f"[{e['doc']} {a.title[:30]}] {_context(a.title + ' ' + a.text, e['quote'])}")
            dis = r.get("distractor") or {}
            dtxt = ""
            if dis.get("doc") in corpus:
                a = corpus[dis["doc"]]
                dtxt = f"[{dis['doc']} {a.title[:30]}] {_context(a.title + ' ' + a.text, dis.get('quote', ''))}"
            w.writerow({
                "qid": r["qid"], "type": r["type"], "keep": "y" if r.get("verified") else "",
                "question": r["question"], "answer": r["answer"], "question_en": r.get("question_en", ""),
                "gold": ", ".join(f"{d} {corpus[d].title[:30]}" for d in r.get("gold_docs", [])),
                "evidence_in_context": "\n".join(ev), "distractor": dtxt, "auto_notes": r.get("notes", ""),
            })
    print(f"{len(rows)} rows -> {path}")
    return 0


def do_import(split: str, annotator: str) -> int:
    src = DATA_DIR / f"{split}.jsonl"
    rows = [json.loads(x) for x in src.read_text(encoding="utf-8").splitlines() if x.strip()]
    decisions = {d["qid"]: d for d in csv.DictReader((DATA_DIR / f"review_{split}.csv").open(encoding="utf-8-sig"))}
    out, stats = [], {"kept": 0, "edited": 0, "discarded": 0, "undecided": 0}
    discarded = []
    for r in rows:
        d = decisions.get(r["qid"], {})
        keep = (d.get("keep") or "").strip().lower()
        if keep == "n":
            stats["discarded"] += 1
            discarded.append({"qid": r["qid"], "type": r["type"], "question": r["question"], "comment": d.get("comment", "")})
            continue
        if keep in ("y", "e"):
            if keep == "e":
                stats["edited"] += 1
                r["question"] = d.get("fix_question") or r["question"]
                r["answer"] = d.get("fix_answer") or r["answer"]
                r["type"] = d.get("fix_type") or r["type"]
            else:
                stats["kept"] += 1
            r["verified"] = True
            if not r.get("annotator", "").startswith(annotator):
                r["annotator"] = f"{annotator} (from {r.get('annotator', '')})"
            if d.get("comment"):
                r["notes"] = (r.get("notes", "") + " | review: " + d["comment"]).strip(" |")
        else:
            stats["undecided"] += 1
        out.append(r)
    src.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    log_path = DATA_DIR / "review_log.json"
    log = json.loads(log_path.read_text(encoding="utf-8")) if log_path.exists() else {}
    log[split] = {"date": f"{datetime.now():%Y-%m-%d %H:%M}", "annotator": annotator, **stats, "discarded_items": discarded}
    log_path.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{split}: {stats} -> {src}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["export", "import"])
    ap.add_argument("split", choices=["dev", "test"])
    ap.add_argument("--annotator", default="wyt")
    args = ap.parse_args(argv)
    return export(args.split) if args.command == "export" else do_import(args.split, args.annotator)


if __name__ == "__main__":
    sys.exit(main())

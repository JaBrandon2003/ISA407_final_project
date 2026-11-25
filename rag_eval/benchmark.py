"""Benchmark schema, loading and validation.

One JSON object per line in ``rag_eval/data/{dev,test}.jsonl``::

    {"qid": "dev-001", "type": "factual", "lang": "zh",
     "question": "...", "question_en": "...",
     "answer": "...", "gold_docs": ["132"],
     "evidence": [{"doc": "132", "quote": "<exact substring of the article>"}],
     "annotator": "wyt", "verified": true, "notes": ""}

CLI::

    rag_eval/run.sh rag_eval.benchmark validate      # check every label
    rag_eval/run.sh rag_eval.benchmark stats         # counts per split / type
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field

from . import DATA_DIR
from .corpus import load_corpus

QUESTION_TYPES = {
    "factual": "single-article fact, wording close to the source",
    "paraphrase": "single-article fact, deliberately reworded (synonyms, colloquial)",
    "cross_lingual": "English question whose answer is in a Chinese article (or vice versa)",
    "multi_doc": "answer needs evidence from >= 2 articles",
    "disambiguation": "several similar articles exist (campus / year / date); only one is correct",
    "unanswerable": "the collection does not contain the answer; system should abstain",
}
SPLITS = ("dev", "test")


@dataclass
class Question:
    qid: str
    type: str
    question: str
    answer: str = ""
    lang: str = "zh"
    question_en: str = ""
    gold_docs: list[str] = field(default_factory=list)
    evidence: list[dict] = field(default_factory=list)
    annotator: str = ""
    verified: bool = False
    notes: str = ""
    distractor: dict | None = None  # disambiguation: the confusable article {"doc", "quote"}
    split: str = ""

    @property
    def answerable(self) -> bool:
        return self.type != "unanswerable"


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text)


def load_split(split: str, *, verified_only: bool = False) -> list[Question]:
    path = DATA_DIR / f"{split}.jsonl"
    if not path.exists():
        return []
    items = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path.name}:{lineno}: invalid JSON ({exc})") from exc
        known = Question.__dataclass_fields__
        q = Question(**{k: v for k, v in obj.items() if k in known})
        q.split = split
        if verified_only and not q.verified:
            continue
        items.append(q)
    return items


def validate(splits: tuple[str, ...] = SPLITS) -> list[str]:
    """Return a list of problems; empty list means the benchmark is consistent."""
    corpus = load_corpus()
    norm_text = {aid: _norm(a.title + a.text) for aid, a in corpus.items()}
    problems: list[str] = []
    seen_qid: dict[str, str] = {}
    seen_question: dict[str, str] = {}

    for split in splits:
        for q in load_split(split):
            where = f"[{split}:{q.qid}]"
            if q.qid in seen_qid:
                problems.append(f"{where} duplicate qid (also in {seen_qid[q.qid]})")
            seen_qid[q.qid] = split
            key = _norm(q.question)
            if key in seen_question:
                problems.append(f"{where} same question text as {seen_question[key]} (leakage)")
            seen_question[key] = f"{split}:{q.qid}"

            if q.type not in QUESTION_TYPES:
                problems.append(f"{where} unknown type {q.type!r}")
            if not q.question.strip():
                problems.append(f"{where} empty question")
            if q.lang != "en" and not q.question_en.strip():
                problems.append(f"{where} missing question_en (needed for English prompts.md)")

            if q.type == "unanswerable":
                if q.gold_docs:
                    problems.append(f"{where} unanswerable question must have no gold_docs")
                continue
            if not q.gold_docs:
                problems.append(f"{where} answerable question without gold_docs")
            if q.type == "multi_doc" and len(set(q.gold_docs)) < 2:
                problems.append(f"{where} multi_doc needs >= 2 gold_docs")
            if not q.answer.strip():
                problems.append(f"{where} empty reference answer")
            for doc in q.gold_docs:
                if doc not in corpus:
                    problems.append(f"{where} gold doc {doc!r} not in corpus")
            ev_docs = {e.get("doc") for e in q.evidence}
            for doc in set(q.gold_docs) - ev_docs:
                problems.append(f"{where} gold doc {doc} has no evidence quote")
            for ev in q.evidence:
                doc, quote = ev.get("doc"), ev.get("quote", "")
                if doc not in corpus:
                    problems.append(f"{where} evidence doc {doc!r} not in corpus")
                elif not quote or _norm(quote) not in norm_text[doc]:
                    problems.append(f"{where} evidence quote not found in {doc}: {quote[:40]!r}")
    return problems


def stats(splits: tuple[str, ...] = SPLITS) -> str:
    lines = []
    for split in splits:
        qs = load_split(split)
        by_type = Counter(q.type for q in qs)
        verified = sum(q.verified for q in qs)
        lines.append(f"{split}: {len(qs)} questions ({verified} verified)")
        for t in QUESTION_TYPES:
            lines.append(f"  {t:<15} {by_type.get(t, 0):>4}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["validate", "stats"])
    args = parser.parse_args(argv)
    if args.command == "stats":
        print(stats())
        return 0
    problems = validate()
    for p in problems:
        print(p)
    print(stats())
    print(f"\n{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

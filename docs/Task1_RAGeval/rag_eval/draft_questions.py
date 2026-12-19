"""Draft CANDIDATE questions with the LLM. Every draft must be checked by a human
before it is copied into dev.jsonl / test.jsonl (set verified=true only after checking).

    rag_eval/run.sh rag_eval.draft_questions --n-articles 10 --per-article 3 --seed 1
    rag_eval/run.sh rag_eval.draft_questions --articles 132,133,276

Output: rag_eval/data/drafts/drafts_<ts>.jsonl. The prompt template lives in
rag_eval/prompts/draft_questions.md -- copy it into the group prompts.md (AI-usage log).
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from datetime import datetime

from . import DATA_DIR, EVAL_ROOT
from .benchmark import load_split
from .corpus import load_corpus

MAX_ARTICLE_CHARS = 6000


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--articles", default="", help="comma list of article ids; default = random sample")
    ap.add_argument("--n-articles", type=int, default=5)
    ap.add_argument("--per-article", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--min-chars", type=int, default=600, help="skip very short articles when sampling")
    args = ap.parse_args(argv)

    from openai import OpenAI

    from campus_rag.config import get_settings

    settings = get_settings()
    client = OpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url)
    template = (EVAL_ROOT / "prompts" / "draft_questions.md").read_text(encoding="utf-8")
    corpus = load_corpus()

    if args.articles:
        aids = [a.strip() for a in args.articles.split(",")]
    else:
        used = {d for s in ("dev", "test") for q in load_split(s) for d in q.gold_docs}
        pool = sorted(a for a, art in corpus.items() if a not in used and len(art.text) >= args.min_chars)
        aids = random.Random(args.seed).sample(pool, min(args.n_articles, len(pool)))

    out_dir = DATA_DIR / "drafts"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"drafts_{datetime.now():%Y%m%d-%H%M%S}.jsonl"
    n_ok = n_bad = 0
    with out.open("w", encoding="utf-8") as f:
        for aid in aids:
            art = corpus[aid]
            prompt = template.format(n=args.per_article, title=art.title, text=art.text[:MAX_ARTICLE_CHARS])
            try:
                resp = client.chat.completions.create(
                    model=settings.llm_model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.7,
                    response_format={"type": "json_object"},
                )
                items = json.loads(resp.choices[0].message.content or "{}").get("questions", [])
            except Exception as exc:  # noqa: BLE001
                print(f"[{aid}] failed: {exc}", file=sys.stderr)
                continue
            body = _norm(art.title + art.text)
            for it in items:
                quote = it.get("quote", "")
                quote_ok = bool(quote) and _norm(quote) in body
                n_ok += quote_ok
                n_bad += not quote_ok
                rec = {
                    "qid": "", "type": it.get("type", "factual"), "lang": it.get("lang", "zh"),
                    "question": it.get("question", ""), "question_en": it.get("question_en", ""),
                    "answer": it.get("answer", ""), "gold_docs": [aid],
                    "evidence": [{"doc": aid, "quote": quote}],
                    "annotator": f"llm-draft:{settings.llm_model}", "verified": False,
                    "notes": "" if quote_ok else "QUOTE NOT FOUND IN ARTICLE - fix or discard",
                    "_article_title": art.title,
                }
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(f"[{aid}] {len(items)} drafts  {art.title[:40]}", file=sys.stderr)
    print(f"\n{n_ok} drafts with valid quotes, {n_bad} with bad quotes -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

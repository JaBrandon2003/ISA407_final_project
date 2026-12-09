"""Semi-automatic benchmark construction. Produces CANDIDATES only (verified=false);
every item must be checked by a human before it counts.

Pipeline
  1. Document vectors = mean of chunk vectors (production chunking + text-embedding-v4).
  2. Article split: articles linked by near-duplicate similarity (cos >= DUP_COS) form a
     cluster; whole clusters go to dev or test, so similar articles never straddle the
     split (prevents tuning on near-copies of test documents).
  3. Drafting with one fixed LLM (prompts in rag_eval/prompts/*.md):
       single  -> factual / paraphrase / cross_lingual   (one article)
       disamb  -> disambiguation (target article + its near-duplicate as distractor)
       multi   -> multi_doc (two related articles, question needs both)
       unans   -> unanswerable (LLM proposes questions; kept only if the top-5 dense
                  chunks are judged NOT to answer them)
  4. Every evidence quote is checked to be an exact substring of its article.

    rag_eval/run.sh rag_eval.build_benchmark --dry-run     # show split + pair counts only
    rag_eval/run.sh rag_eval.build_benchmark               # draft everything

Output: rag_eval/data/drafts/candidates_{dev,test}.jsonl and split.json
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import DATA_DIR, EVAL_ROOT
from .benchmark import load_split
from .cache import EmbeddingCache, JsonCache
from .chunkers import ChunkConfig, build_chunks
from .corpus import load_corpus

DUP_COS = 0.86  # near-duplicate threshold (top ~0.1% of article pairs)
MULTI_LO, MULTI_HI = 0.78, 0.90  # "related but different" articles for multi-doc questions
DEV_SHARE = 0.3
MAX_CHARS = 5000

# questions to draft per split, before human filtering (~1.5x the target)
TARGET = {
    "dev": {"single": 10, "disamb": 9, "multi": 9, "unans": 14},
    "test": {"single": 25, "disamb": 22, "multi": 22, "unans": 34},
}


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s)


# ------------------------------------------------------------------ similarity / split
def doc_vectors(corpus):
    chunks = build_chunks(corpus, ChunkConfig())
    mat = EmbeddingCache().embed([c.text for c in chunks], desc="chunks")
    aids = sorted(corpus)
    pos = {a: i for i, a in enumerate(aids)}
    vec = np.zeros((len(aids), mat.shape[1]), np.float32)
    for c, v in zip(chunks, mat):
        vec[pos[c.aid]] += v
    vec /= np.linalg.norm(vec, axis=1, keepdims=True)
    return aids, vec, chunks, mat


def make_split(aids, sim, seed_docs: set[str], seed: int):
    parent = list(range(len(aids)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    ii, jj = np.where(np.triu(sim, 1) >= DUP_COS)
    for i, j in zip(ii, jj):
        parent[find(i)] = find(j)
    comps: dict[int, list[str]] = {}
    for i, a in enumerate(aids):
        comps.setdefault(find(i), []).append(a)
    groups = list(comps.values())
    random.Random(seed).shuffle(groups)
    groups.sort(key=lambda g: not (set(g) & seed_docs))  # seed clusters first -> dev
    dev, n_dev = set(), int(DEV_SHARE * len(aids))
    for g in groups:
        biggest = max(len(x) for x in groups)
        if (set(g) & seed_docs) or (len(dev) + len(g) <= n_dev and len(g) < biggest):
            dev |= set(g)
    return {a: ("dev" if a in dev else "test") for a in aids}


# ------------------------------------------------------------------ LLM
class LLM:
    def __init__(self):
        from openai import OpenAI

        from campus_rag.config import get_settings

        self.s = get_settings()
        self.client = OpenAI(api_key=self.s.llm_api_key, base_url=self.s.llm_base_url, timeout=120)
        self.cache = JsonCache("drafting.sqlite")

    def json(self, prompt: str, temperature: float = 0.7) -> dict:
        hit = self.cache.get(self.s.llm_model, str(temperature), prompt)
        if hit is not None:
            return hit
        resp = self.client.chat.completions.create(
            model=self.s.llm_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=temperature,
            response_format={"type": "json_object"},
        )
        data = json.loads(resp.choices[0].message.content or "{}")
        self.cache.put(data, self.s.llm_model, str(temperature), prompt)
        return data


def _tpl(name: str) -> str:
    return (EVAL_ROOT / "prompts" / f"{name}.md").read_text(encoding="utf-8")


def _art(corpus, aid):
    a = corpus[aid]
    return a.title, a.text[:MAX_CHARS]


def _quote_ok(corpus, aid, quote) -> bool:
    a = corpus[aid]
    return bool(quote) and _norm(quote) in _norm(a.title + a.text)


def draft_single(llm, corpus, aid):
    title, text = _art(corpus, aid)
    out = llm.json(_tpl("draft_questions").format(n=3, title=title, text=text))
    items = []
    for it in out.get("questions", []):
        items.append({
            "type": it.get("type", "factual"), "lang": it.get("lang", "zh"),
            "question": it.get("question", ""), "question_en": it.get("question_en", ""),
            "answer": it.get("answer", ""), "gold_docs": [aid],
            "evidence": [{"doc": aid, "quote": it.get("quote", "")}],
        })
    return items


def draft_disamb(llm, corpus, a, b):
    ta, xa = _art(corpus, a)
    tb, xb = _art(corpus, b)
    out = llm.json(_tpl("draft_disambiguation").format(title_a=ta, text_a=xa, title_b=tb, text_b=xb))
    if not out.get("question"):
        return []
    return [{
        "type": "disambiguation", "lang": "zh",
        "question": out["question"], "question_en": out.get("question_en", ""),
        "answer": out.get("answer", ""), "gold_docs": [a],
        "evidence": [{"doc": a, "quote": out.get("quote_a", "")}],
        "distractor": {"doc": b, "quote": out.get("quote_b", "")},
        "notes": f"distractor {b}: {out.get('why', '')}",
    }]


def draft_multi(llm, corpus, a, b):
    ta, xa = _art(corpus, a)
    tb, xb = _art(corpus, b)
    out = llm.json(_tpl("draft_multidoc").format(title_a=ta, text_a=xa, title_b=tb, text_b=xb))
    if not out.get("question"):
        return []
    return [{
        "type": "multi_doc", "lang": "zh",
        "question": out["question"], "question_en": out.get("question_en", ""),
        "answer": out.get("answer", ""), "gold_docs": [a, b],
        "evidence": [{"doc": a, "quote": out.get("quote_a", "")}, {"doc": b, "quote": out.get("quote_b", "")}],
    }]


def draft_unans(llm, n, seed):
    out = llm.json(_tpl("draft_unanswerable").format(n=n, seed=seed))
    return [
        {"type": "unanswerable", "lang": "zh", "question": q.get("question", ""),
         "question_en": q.get("question_en", ""), "answer": "知识库未收录，应拒答或说明无相关信息。",
         "gold_docs": [], "evidence": []}
        for q in out.get("questions", [])
    ]


def check_unans(llm, corpus, item, chunks, mat, emb):
    q = emb.embed([item["question"]], desc="query")[0]
    top = np.argsort(-(mat @ q))[:5]
    ctx = "\n\n".join(f"[{i + 1}] {chunks[k].text[:600]}" for i, k in enumerate(top))
    out = llm.json(_tpl("check_unanswerable").format(question=item["question"], context=ctx), temperature=0)
    item["notes"] = f"auto-check top5={[chunks[k].cid for k in top]} verdict={out.get('verdict')}: {out.get('reason', '')}"
    return out.get("verdict") == "no"


# ------------------------------------------------------------------ main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    corpus = load_corpus()
    aids, vec, chunks, mat = doc_vectors(corpus)
    sim = vec @ vec.T
    seed_docs = {d for q in load_split("dev") for d in q.gold_docs}
    split = make_split(aids, sim, seed_docs, args.seed)
    rng = random.Random(args.seed)

    pairs_dup, pairs_rel = {"dev": [], "test": []}, {"dev": [], "test": []}
    for i in range(len(aids)):
        for j in range(i + 1, len(aids)):
            a, b, s = aids[i], aids[j], float(sim[i, j])
            if split[a] != split[b]:
                continue
            if s >= DUP_COS:
                pairs_dup[split[a]].append((a, b, s))
            elif MULTI_LO <= s < MULTI_HI:
                pairs_rel[split[a]].append((a, b, s))

    summary = {
        sp: {"articles": sum(v == sp for v in split.values()),
             "dup_pairs": len(pairs_dup[sp]), "related_pairs": len(pairs_rel[sp])}
        for sp in ("dev", "test")
    }
    print(json.dumps(summary, indent=2), file=sys.stderr)
    out_dir = DATA_DIR / "drafts"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "split.json").write_text(json.dumps(
        {"seed": args.seed, "dup_cos": DUP_COS, "summary": summary, "split": split}, indent=1), encoding="utf-8")
    if args.dry_run:
        return 0

    llm = LLM()
    emb = EmbeddingCache()
    used_by_seeds = seed_docs
    for sp in ("dev", "test"):
        tgt = TARGET[sp]
        pool = [a for a in aids if split[a] == sp and a not in used_by_seeds and len(corpus[a].text) >= 600]
        rng.shuffle(pool)
        dup = sorted(pairs_dup[sp], key=lambda x: -x[2])
        rel = pairs_rel[sp][:]
        rng.shuffle(rel)

        # each article is the *target* of at most one pair question, to spread coverage
        def pick(pairs, k, used):
            chosen = []
            for a, b, _ in pairs:
                if len(chosen) >= k:
                    break
                a, b = (a, b) if rng.random() < 0.5 else (b, a)
                if a in used or b in used:
                    continue
                used |= {a, b}
                chosen.append((a, b))
            return chosen

        used: set[str] = set(used_by_seeds)
        dis_pairs = pick(dup, tgt["disamb"], used)
        mul_pairs = pick(rel, tgt["multi"], used)
        singles = [a for a in pool if a not in used][: tgt["single"]]

        jobs = (
            [(draft_single, (llm, corpus, a)) for a in singles]
            + [(draft_disamb, (llm, corpus, a, b)) for a, b in dis_pairs]
            + [(draft_multi, (llm, corpus, a, b)) for a, b in mul_pairs]
            + [(draft_unans, (llm, 12, f"{sp}-{k}")) for k in range(-(-tgt["unans"] // 12))]
        )
        items: list[dict] = []
        with ThreadPoolExecutor(args.workers) as ex:
            futs = [ex.submit(fn, *a) for fn, a in jobs]
            for f in futs:
                try:
                    items.extend(f.result())
                except Exception as exc:  # noqa: BLE001
                    print(f"[{sp}] draft failed: {exc}", file=sys.stderr)

        # unanswerable: keep only those the retrieval context does not answer
        unans = [it for it in items if it["type"] == "unanswerable"]
        seen = set()
        unans = [u for u in unans if not (_norm(u["question"]) in seen or seen.add(_norm(u["question"])))]
        with ThreadPoolExecutor(args.workers) as ex:
            keep = list(ex.map(lambda u: check_unans(llm, corpus, u, chunks, mat, emb), unans))
        unans_kept = [u for u, k in zip(unans, keep) if k][: tgt["unans"]]

        final = []
        stats = {"drafted": len(items), "bad_quote": 0, "unans_rejected": len(unans) - sum(keep)}
        for it in items:
            if it["type"] == "unanswerable":
                continue
            ok = all(_quote_ok(corpus, e["doc"], e["quote"]) for e in it["evidence"])
            if not ok or not it["question"] or not it["answer"]:
                stats["bad_quote"] += 1
                continue
            final.append(it)
        final += unans_kept

        path = out_dir / f"candidates_{sp}.jsonl"
        with path.open("w", encoding="utf-8") as f:
            for n, it in enumerate(final, 1):
                rec = {"qid": f"{sp}-c{n:03d}", **it, "annotator": f"llm-draft:{llm.s.llm_model}",
                       "verified": False, "notes": it.get("notes", "")}
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        by_type: dict[str, int] = {}
        for it in final:
            by_type[it["type"]] = by_type.get(it["type"], 0) + 1
        print(f"[{sp}] {stats} -> kept {len(final)} {by_type} -> {path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

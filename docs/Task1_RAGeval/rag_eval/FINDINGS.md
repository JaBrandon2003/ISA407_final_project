# Findings log (RAG evaluation)

Every number here points to a run directory under `rag_eval/results/`. Status tags:
**[prelim]** = dev split, questions not yet human-verified; **[final]** = verified test split, run once.

Setup shared by all runs: 312 WeChat articles (`data_collection/articles_txt`), production chunker
(500 tokens, 20% overlap, 【title】 prefix unless stated), `text-embedding-v4` (1024-d),
`qwen3.7-plus` for rerank / translation / answering / judging, final_k = 3 chunks, top_k = 10 candidates.

## F0. Re-run on the human-verified dev set (supersedes the [prelim] numbers below) (`dev_verified`)

After review (see `data/review_log.json`): dev 64 questions (1 discarded: dev-046 open-ended; 1 corrected: dev-018,
whose gold article announced a date that was later changed, 11月11日 → 11月7日). An automatic second check
(`verify_benchmark.py`, `data/verify_{dev,test}.csv`) flagged 3/65 dev and 6/144 test items; all were inspected against the source
articles and fixed or removed. All 47 unanswerable items passed a top-10 hybrid-search check.

evidence@3, 49 answerable dev questions:

| config | evidence@3 | vs system (paired bootstrap) |
|---|---|---|
| dense | 0.82 | |
| bm25 | 0.68 | |
| hybrid | 0.73 | |
| system (production) | 0.87 | – |
| hybrid_tr | 0.92 | +0.05 [0.00, +0.11], p = 0.088 |
| hybrid_tr + rerank | 0.93 | |
| hybrid_tr + rerank, 800 chars | **0.94** | **+0.07 [+0.01, +0.14], p = 0.031** |
| system, 800 chars | 0.90 | +0.03, p = 0.41 |

What changes after verification:
- The direction of every finding holds, but the effects are smaller. hybrid_tr alone is no longer significant
  (p = 0.088); only the combined pipeline (hybrid + translation + rerank with an 800-char window) is.
- F7 now rests on one clear case, not two: dev-041 (evidence at char 541) is lost by the 300-char rerank and recovered at 800 chars;
  dev-017 is recovered at 800 chars in both pipelines. The 800-char gain on its own is not significant (p ≥ 0.4).
- F3 still holds (one chunk per article: dense 0.82 → 0.67).
- The test split (144 verified questions) is untouched and will be run once with `--final`.

## F1. BM25 and dense retrieval fail on different question types [prelim] (`dev_v2`)

evidence@3 (share of gold evidence quotes inside the 3 chunks given to the LLM), 50 answerable dev questions:

| config | all | factual | paraphrase | cross-lingual | multi-doc | disambiguation |
|---|---|---|---|---|---|---|
| dense | 0.82 | 1.00 | 0.91 | 0.82 | 0.56 | 0.71 |
| bm25 | 0.70 | 0.92 | 1.00 | **0.00** | 0.67 | **1.00** |
| hybrid (RRF) | 0.75 | 0.92 | 1.00 | 0.18 | 0.72 | 1.00 |
| system (dense + LLM rerank, production) | 0.86 | 0.92 | 1.00 | 0.91 | 0.56 | 0.86 |
| **hybrid_tr** (hybrid + translate non-Chinese queries) | **0.93** | 0.92 | 1.00 | **1.00** | 0.72 | **1.00** |

- BM25 resolves near-duplicate announcements (campus / city / year differ by a word) but cannot match English questions to Chinese text.
- Naive RRF fusion *hurts* cross-lingual (0.82 → 0.18): BM25 returns confident noise for English tokens (e.g. "XJTLU") that outvotes the dense hit.
- Translating the query first makes the two retrievers complementary.
- Paired bootstrap, hybrid_tr − system: **+0.070, 95% CI [+0.02, +0.14], p = 0.012** (n = 50).

## F2. Doc-level metrics overstate retrieval quality [prelim] (`seed_ev`, `dev_v2`)

The right article is often retrieved, but not the chunk that holds the answer (e.g. dev-004: hit@3 = 1, evidence@3 = 0; the
answer model then correctly abstains). For `system`, all-hit@3 = 0.92 but evidence@3 = 0.86. Hence evidence@3 is our main retrieval metric.

## F3. Capping one chunk per article is a negative result [prelim] (`dev_v2`)

Hypothesis: three chunks from the same article waste context (25/65 final lists for `system` contain only one article).
Capping at one chunk per article lowers evidence@3 (dense 0.82 → 0.68; hybrid_tr 0.93 → 0.87), because the
answer is frequently in the *second* chunk of the top article. Same-article redundancy is mostly useful context.

## F4. The LLM rerank is the latency bottleneck [prelim] (`dev_v2`)

Rerank latency per query: median 22.9 s, p90 30 s (= the production timeout). 26/325 rerank calls (8%) timed out and
fell back to retrieval order. The rerank adds +0.04 evidence@3 over dense (CI [−0.04, +0.12], not significant), while
hybrid_tr adds +0.07 with no LLM call except a translation for non-Chinese questions.

## F5. Multi-doc questions remain the hardest [prelim] (`dev_v2`, analysis_system.md)

`system`: 4/9 multi-doc questions get all evidence; failures are "right articles, wrong chunks" (2), "only one of two
articles" (2) and one open-ended question whose gold set is probably incomplete (dev-046, to review).

## F6. The top retrieval score predicts unanswerable questions [prelim] (`dev_v2`)

Top dense cosine: answerable mean 0.739 vs unanswerable 0.540, **AUROC 0.948**; one threshold (0.56) separates them with
89% accuracy (optimistic: tuned on the same data; must be re-checked on test with the dev-chosen threshold).

## F7. The LLM rerank cannot see evidence beyond 300 characters [prelim] (`dev_v2`, `dev_v2_extra`)

2×2, evidence@3 (50 answerable dev questions):

| | no translation | + translation |
|---|---|---|
| dense | 0.82 | 0.86 |
| dense + rerank | 0.86 | 0.86 |
| hybrid | 0.75 | **0.93** |
| hybrid + rerank | 0.82 | 0.90 |

On top of hybrid_tr the rerank loses 2 questions and gains 1. In **both** lost questions (dev-018, dev-041) the gold
evidence sits beyond character 300 of its chunk (chars 357 and 541), and production truncates every candidate to
`RERANK_CONTENT_CHARS = 300` before the rerank prompt, so the reranker never saw the evidence.

**Follow-up test of the mechanism** (`dev_v2_rc800`, rerank window 300 → 800 chars, nothing else changed):

| config | 300 chars | 800 chars | dev-018 / dev-041 at 800 |
|---|---|---|---|
| system (dense + rerank) | 0.86 | 0.90 | 1 / 0 (041 is not in dense top-10) |
| hybrid_tr + rerank | 0.90 | **0.95** | 1 / 1 (both recovered) |

- The prediction holds: both questions come back once the reranker can see the evidence. With 800 chars the rerank
  now *adds* to hybrid_tr (0.93 → 0.95; +1 question, dev-017) instead of hurting it.
- hybrid_tr+rerank_rc800 − system: **+0.09, 95% CI [+0.03, +0.17], p = 0.003** (best retrieval config so far).
- Individually the 800-char gains are not significant (system +0.04, p = 0.26; hybrid_tr+rerank +0.05, p = 0.19; n = 50).
- Cost: longer prompts time out more often: degraded rerank calls 5/65 → 11/65 (system) and 4/65 → 9/65 (hybrid_tr).
  Median rerank latency is unchanged (≈ 23 s). So the window fix only pays off if the timeout problem (F4) is also addressed.

## F8. End-to-end: hybrid_tr answers as well or better, about 3× faster [prelim] (`dev_answers_v1`)

Same answer prompt for both pipelines; `qwen3.7-plus` as judge (correctness 0 / 0.5 / 1), 65 dev questions (50 answerable + 15 unanswerable).

| pipeline | correctness (answerable) | correctness (all 65) | abstain on unanswerable | wrong abstain on answerable | median latency |
|---|---|---|---|---|---|
| system (production) | 0.91 [0.82, 0.98] | 0.93 | 15/15 | 3/50 | 36.2 s |
| hybrid_tr | 0.95 [0.89, 1.00] | 0.96 | 15/15 | 2/50 | **12.7 s** |

- Difference in correctness: +0.04 (CI [−0.04, +0.13], p = 0.40): **not significant** on 50 questions; the clear
  win is latency (no LLM rerank call, which is ~23 s of the 36 s).
- The 6 questions that differ: hybrid_tr fixes dev-018, dev-041 (rerank-truncation cases of F7), dev-045, dev-046
  (multi-doc); it is worse on dev-038 (disambiguation) and half-worse on dev-048 (multi-doc).
- Both abstain on all 15 unanswerable questions, so the answer prompt's refusal rule already works; F6's score
  threshold would only matter as a cheap pre-filter.
- Caveat: the judge is the same model family as the answerer; human agreement (κ) still to be measured.

## F9. The production chunking defaults are already a good choice [prelim] (`dev_chunking`)

Dense retrieval only, final_k = 3, one factor changed at a time from the default (500 tokens, 20% overlap, 【title】 prefix):

| variant | chunks | evidence@3 | Δ vs default (95% CI, p) | cross-lingual |
|---|---|---|---|---|
| default 500 / 20% / prefix | 1,919 | **0.82** | – | 0.82 |
| 250 tokens | 4,326 | 0.81 | −0.01 [−0.10, +0.08], p = 0.92 | 0.91 |
| 1000 tokens | 945 | 0.75 | −0.07 [−0.19, +0.04], p = 0.27 | **0.55** |
| no overlap | 1,476 | 0.78 | −0.04 [−0.14, +0.06], p = 0.49 | 0.73 |
| no title prefix | 1,919 | 0.77 | −0.05 [−0.13, +0.02], p = 0.27 | 0.82 |

- No variant beats the default; none of the differences is significant on 50 questions, so the honest claim is
  "the defaults are not worse than the alternatives", not "the defaults are optimal".
- 1000-token chunks hurt most despite giving the answer model twice the text: one long chunk mixes several topics,
  which dilutes its embedding (worst on English questions, 0.82 → 0.55).
- Removing the 【title】 prefix or the overlap costs 4–5 points in the same direction, consistent with their purpose
  (title adds topic context to every chunk; overlap keeps answers that straddle a boundary).
- Conclusion for the report: retrieval gains come from the retriever (F1, F7), not from chunking.

## Bugs found in my own evaluation code (keep for honesty / oral exam)

- Rerank never ran in the first ablation (`dev_v1`): I passed top_n = number of candidates, and production `rerank()`
  returns early when `len(candidates) <= top_n`. Fixed in `dev_v2`; no API cost was incurred.
- Naming clash (`_dense` attribute vs method) and a thread-unsafe SQLite cache: caught by smoke tests before results.

## Open items

- End-to-end run with the best retrieval config (hybrid_tr+rerank_rc800) once the timeout question is settled.
- Human verification of dev / test, then re-run dev, then a single `--final` test run.
- Judge–human agreement (Cohen's κ on 30 sampled answers).

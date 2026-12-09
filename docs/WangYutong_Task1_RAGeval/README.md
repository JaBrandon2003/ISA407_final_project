# Wang Yutong: Task 1 functional testing + RAG evaluation

The same content is in GitHub PR #1 (branch `wangyutong/rag-eval-and-testing`):
https://github.com/JaBrandon2003/ISA407_final_project/pull/1
This zip is a snapshot of that branch, so it can go straight into the group package.

## 1. Task 1: functional testing (`testing/functional/`)

| File | Content |
|---|---|
| `test_cases.csv` | 52 test cases: steps, expected and actual result, pass/fail, evidence |
| `defects.csv` | 11 fixable defects with severity, steps to reproduce and suggested fixes |
| `limitations.md` | L-01..L-07: problems we cannot fix (model, static knowledge base, external services); used in the report's Limitations section |
| `HANDOVER.md` | Handover note for Task 2: environment, statistics, open items |
| `results/` | Raw results, statistics (`summary.json`), response times (`latency.csv`), exported files |
| `evidence/` | 8 screenshots |
| `run_api_checks.py`, `rerun_cases.py`, `merge_results.py` | Test harness and statistics script |

Results: 51 cases executed, 46 passed (90.2 %). 11 defects: Critical 3, Major 7, Suggestion 1.

**Critical defects, please fix first:**
- D-01: `/api/v1/articles` and `/api/v1/search` need no login. Anyone can delete articles.
- D-02: Attu is published on 0.0.0.0:8002.
- D-08: Image upload returns 500 (`repositories.py:539` is missing an `await`).

`testing/local/` has the scripts to run the full stack locally for testing. Passwords are not included; the scripts create the accounts.

## 2. RAG evaluation (`rag_eval/`)

- Benchmark: dev 64 questions and a held-out test set of 144. Question types: factual, paraphrase, cross-lingual, disambiguation, multi-document, unanswerable. Every question was cross-checked by an LLM and reviewed by hand (`data/`).
- Experiments: retrieval ablations, end-to-end answer evaluation, chunking study, error analysis. Conclusions are in `FINDINGS.md`; raw results are in `results/`.
- Main conclusions (dev):

  | Pipeline | Retrieval evidence@3 | End-to-end median latency |
  |---|---|---|
  | Current production pipeline | 0.87 | 36.2 s |
  | Hybrid retrieval + query translation + rerank (800-char window) | 0.94 (p = 0.031) | not measured |
  | Hybrid retrieval + query translation, no rerank | not reported here | 12.7 s, with similar answer accuracy |

- `prompts/`: all prompt templates used in the evaluation.
- To reproduce: see `rag_eval/README.md`. Copy `.env.eval.example` to `.env.eval` and fill in your own key. The embedding cache is not included; the scripts rebuild it.

## 3. System code (`packages/rag/`)

- New optional settings. **The defaults keep the current behaviour, so merging changes nothing at runtime.**
  - `RETRIEVAL_MODE=hybrid`: BM25 + dense retrieval. New file: `lexical.py`.
  - `QUERY_TRANSLATE=1`: translate English queries before retrieval.
  - `RERANK_CONTENT_CHARS`, `RERANK_TIMEOUT`: rerank window and timeout. Before this change they were hard-coded at 300 characters and 30 s.
- 12 unit tests (`packages/rag/tests`), all passing.

## 4. AI usage log (`docs/ai_usage/prompts_wangyutong.md`)

English. Please merge it into the group `prompts.md`.

## Not included

- API keys
- Test account passwords
- Embedding cache (46 MB, can be rebuilt)

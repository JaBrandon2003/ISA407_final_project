# Limitations list (局限性清单) — for Task 2's "Limitations" section

These are problems caused by model capability, knowledge-base freshness or external dependencies.
Per the meeting outline they are **not** in `defects.csv`. Each item has evidence that Task 2 can cite.
Please confirm the wording with Wang Yutong (Task 1) before it goes into the report.

| ID | Limitation | Type | Evidence | Effect on users |
|---|---|---|---|---|
| L-01 | The knowledge base is a fixed snapshot of 312 WeChat articles. When an article is later corrected, both versions stay in the base, and the system cannot tell which one is current. | knowledge freshness | Benchmark review: the candidate-list article (published 2026-08) says the educator forum is on 11 Nov; later articles (2026-10/11) say 7 Nov. Similar conflicts: Career Carnival 130 vs 150 employers; optical-chip stage "pilot production" (Jul) vs "still R&D" (Sep). See `rag_eval/data/review_log.json`, `rag_eval/data/verify_*.csv`. | Answers can be outdated even when retrieval is correct. |
| L-02 | Only public WeChat articles are covered; no connection to campus systems (timetables, library, clinic hours, etc.). | scope | QA-03 (clinic weekend hours) → the system says the knowledge base has no such information. | Many practical questions cannot be answered. |
| L-03 | Answers are slow: median about 36 s end-to-end, of which about 23 s is the LLM rerank call. | external model latency | `rag_eval/FINDINGS.md` F4, F8; `testing/functional/results/latency.csv`. | Users wait; a slow model call can also cause a failed answer (fixable part logged as D-04 / D-07). |
| L-04 | The system depends on a paid external LLM / embedding API (Alibaba Bailian). When the quota of the key runs out, every question fails. | external dependency | 2026-11-24: the shared key returned 403 for `qwen4-max` and `text-embedding-v4` (free quota used up). | Whole service unavailable until the key is topped up. |
| L-05 | Questions that need information from two or more articles are answered less reliably. | model / retrieval capability | `rag_eval/FINDINGS.md` F5: multi-document questions have the lowest evidence recall (0.56 for the production pipeline on dev). | Incomplete answers to comparison / summary questions. |
| L-06 | LLM output is not fully deterministic: even at temperature 0, upstream model calls (rerank, judge) vary slightly between runs. | model capability | rag_eval reruns of the reranker give ±1 question differences. (The opposite problem, regenerate giving an identical answer, is fixable and logged as D-10.) | Inconsistent experience; repeated tests can differ slightly. |
| L-07 | Registration needs a real XJTLU student mailbox and a working SMTP account. Visitors, staff or students whose mail is delayed cannot register. | external dependency | REG-01 depends on mail delivery; the outline already provides a shared test account as a fallback. | Some users cannot sign up by themselves. |

Not a limitation (kept in `defects.csv` because they are fixable): D-01 … D-11.

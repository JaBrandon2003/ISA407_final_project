# Task 1 → Task 2 handover (functional testing)

From: Wang Yutong (Task 1) · To: Wang Yiqi (Task 2) · Date: 2026-11-24

Task 1 is finished on the local stack: all 52 cases are written and run, results are recorded with evidence, defects are graded and classified, and the limitations list is ready. Everything you need for the statistics and the English test report is in this folder. Section 5 lists what is still open.

## 1. Files

| File | Content | Use in the report |
|---|---|---|
| `test_cases.csv` | 52 cases: id, module, priority, steps, test data, expected, **actual, result, defect_id, evidence**, tester, date | Test case table / appendix |
| `defects.csv` | 11 defects, D-01..D-11: severity, class (fixable/limitation), steps, expected, actual, evidence; empty columns for `reported_to_leader_on`, `fixed_on`, `retest_result`, `retest_date` | Defect table, severity distribution, fix/retest cycle |
| `limitations.md` | L-01..L-07: problems that are **not** bugs (model, knowledge freshness, external services) | "Limitations" section |
| `results/summary.json` | Counts by result and module, pass rate, defects by severity (generated) | Statistics |
| `results/latency.csv` | Per-question timings: first token, retrieval done, total (seconds) | Response-time analysis |
| `results/api_results.json` | Raw output of the automated run (one entry per case) | Evidence for API cases |
| `results/manual_results.json` | Results of browser / manual cases | Evidence for UI cases |
| `results/EXP-01_export.md`, `EXP-02_export.json` | Real export files from EXP-01/02 | Evidence |
| `evidence/*.jpg` | Screenshots (D-06, D-07, QA-01/02, MOB-01) | Figures |
| `run_api_checks.py`, `rerun_cases.py`, `merge_results.py` | Test harness; `merge_results.py` rebuilds the table and `summary.json` | Reproducibility |
| `README.md` | Test environment, severity definitions, how to re-run | Method section |

Re-generate the statistics after any retest with:

```bash
python3 testing/functional/merge_results.py
```

## 2. Test environment (for the method section)

- Local full stack on one MacBook, bound to 127.0.0.1: FastAPI backend, Vue frontend (Vite dev server), MongoDB, Milvus, Redis, SeaweedFS (Docker). Same code as the `main` branch, plus two config settings for the reranker (`RERANK_CONTENT_CHARS`, `RERANK_TIMEOUT`, defaults unchanged).
- Knowledge base: 312 WeChat articles, 1,919 chunks. LLM qwen3.7-plus and embeddings text-embedding-v4 (Alibaba Bailian).
- Why local: destructive and security cases (deletion, cross-account access, unauthenticated endpoints) must not be run on the shared public server.
- Two dedicated local test accounts (A and B) for the isolation cases. E-mail verification was simulated by writing the code hash into the local database (REG-05/06/07/09). No real mail was sent.
- Automated: 44 cases via the API harness `run_api_checks.py` / `rerun_cases.py` (throttled to stay under the 20 req/min rate limit). Manual: 10 browser cases, two of which (CIT-01, GEN-03) were also checked by API. The browser cases cover login state, mobile 375×812, tablet 768×1024, citations and the stop button.
- Agent search timeout raised to 70 s for the run (workaround for D-07); otherwise almost every question failed.

## 3. Results (from `results/summary.json`)

- 52 cases: **46 pass, 5 fail, 1 blocked** → pass rate of executed cases **90.2 % (46/51)**.

| Module | Pass | Fail | Blocked |
|---|---|---|---|
| Registration | 8 | 0 | 1 (REG-01) |
| Login | 5 | 0 | 0 |
| Sessions | 6 | 0 | 0 |
| Q&A | 10 | 1 (QA-10) | 0 |
| Generation control | 4 | 1 (GEN-02) | 0 |
| Citations | 2 | 0 | 0 |
| Files | 4 | 1 (FIL-01) | 0 |
| Isolation | 2 | 0 | 0 |
| Security | 1 | 2 (SEC-03, SEC-04) | 0 |
| Export | 2 | 0 | 0 |
| Mobile layout | 2 | 0 | 0 |

Note: a case can pass and still have a defect. D-06 (QA area) was found during exploratory use, D-09 is a minor issue on cases that pass, and D-03/D-04/D-05 come from the RAG evaluation (`rag_eval/FINDINGS.md`), not from a failed case. So "failed cases" (5) ≠ "defects" (11).

### Defects: 11 in total, all fixable

Blocker 0 · critical 3 · major 7 · suggestion 1.

| ID | Sev. | Module | Summary |
|---|---|---|---|
| D-01 | critical | Security | `/api/v1/articles` and `/api/v1/search` need no login. Anyone can list, ingest or **delete** articles (SEC-03: DELETE returned 204). |
| D-02 | critical | Security | Attu (Milvus admin UI) is published on 0.0.0.0:8002. |
| D-08 | critical | Files | Image upload inside a session always returns 500 (missing `await` in `session_upload_bytes`). |
| D-03 | major | RAG | The reranker only sees 300 characters of each chunk. |
| D-04 | major | RAG | The LLM rerank call is slow (about 23 s) and sometimes times out. |
| D-05 | major | RAG | Dense retrieval confuses near-duplicate announcements. |
| D-06 | major | Chat UI | Before a session is selected, the send button shows 停止 and Enter does nothing. |
| D-07 | major | Agent | Agent search timeout (30 s) = rerank timeout (30 s), so answers often become "检索服务暂时不可用". |
| D-09 | major | Mobile | Header buttons 退出/导出 wrap onto two lines; drawer stays open after a new session. |
| D-10 | major | Generation | Regenerate returns exactly the same answer (temperature 0). |
| D-11 | suggestion | Login | Logout does not revoke the JWT. The old token works for 7 days. |

Module defect density (defects / cases in module): Security 2/3, Files 1/5, Generation control 1/5, Login 1/5, Mobile 1/2. The RAG and agent defects D-03, D-04, D-05 and D-07 belong to the Q&A module (5/11). D-06 belongs to Q&A UI.

### Response times (`results/latency.csv`, seconds, local stack)

| Kind | Cases | First token | Total |
|---|---|---|---|
| Retrieval questions (agent searches) | QA-01, QA-06a, QA-08 | 38.9 / 47.3 / 46.0 | 42.3 / 52.3 / 49.9 |
| Slow retrieval questions (retries) | QA-03, QA-04 | 152.6 / 78.1 | 154.5 / 84.7 |
| No retrieval (greeting, follow-up, injection) | QA-05, QA-06, QA-09 | 5.2–7.1 | 5.9–10.7 |
| Non-streaming | QA-11 | – | 183.4 |
| Long answer, stopped by the user | GEN-01 | 353.9 | 355.0 (stop itself took effect immediately) |

Median total over the eight streaming Q&A rows is about 46 s. Most of the time is spent before the first token, in retrieval plus rerank. The RAG evaluation's end-to-end median (36.2 s, `rag_eval/FINDINGS.md` F8) is consistent with this. These numbers come from one machine and one network, at most 1–2 runs per question; please say so in the report.

## 4. Classification rule I used

- **Fixable** → `defects.csv`. The cause is in our code or config, and a team member can change it.
- **Limitation** → `limitations.md`. The cause is model capability, a stale or limited knowledge base, or an external service (LLM quota, SMTP). These go into the report's "Limitations" section. L-03 (latency) and D-04/D-07 overlap on purpose: the slowness of the external model is a limitation, while our timeout settings that turn slowness into errors are a defect.

## 5. Still open: what you need from me or the leader

1. **Fix/retest cycle.** `reported_to_leader_on`, `fixed_on`, `retest_result` and `retest_date` in `defects.csv` are empty until the leader is notified and fixes land. I will fill in the date I report. When a fix is merged, I re-run the case and fill in the retest columns. Then run `merge_results.py` again.
2. **REG-01 (blocked).** Real e-mail delivery needs the SMTP account; it failed locally (TLS timeout). I will check it on the public site with my own student mailbox and update the row.
3. **Public-site spot checks** (read-only, using the shared test account; no security tests on the public server): QA-01 and QA-10 behaviour on the server, plus the mobile layout on a real phone. These are optional and do not change the counts above unless something differs.
4. Please check the wording of `limitations.md` with me before it goes into the report.

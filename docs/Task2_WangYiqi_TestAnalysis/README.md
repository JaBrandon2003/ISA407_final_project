# Task 2: test data analysis and report (Wang Yiqi)

Deliverables in the meeting outline: an English test report with charts, plus the raw statistics tables.

| File | Content |
|---|---|
| `Test_Analysis_Report.docx` | English test report (9 pages). It has the 7 sections suggested in the outline: Introduction, System Overview, Test Methodology, Test Cases & Results, Defect Analysis, Limitations, Conclusion & Recommendations. 6 tables, 5 figures. |
| `figures/` | Figures 1–5 of the report. Figures 1–3 are from the notebook; figures 4–5 are made by `make_latency_figures.py`. |
| `data/test_cases.csv` | 52 test cases with results (Task 1 output) |
| `data/defects.csv` | 11 defects (D-01..D-11): severity, classification, how to reproduce, suggested fix |
| `data/summary.json` | Statistics: pass / fail / blocked, by module, by severity |
| `data/latency.csv` | Per-question response time: first token, retrieval finished, total (seconds) |
| `scripts/Test_Analysis.ipynb` | Statistics and figures 1–3. Paths are relative (`data/`); pass rate = passed / executed. |
| `scripts/make_latency_figures.py`, `scripts/build_report.py` | Figures 4–5 and the Word file. Run them inside the project repository; they read `testing/functional/`. |

Key numbers:
- 51 of 52 cases executed; pass rate 90.2 % (46/51). REG-01 is blocked: it needs a real mailbox.
- 11 defects: Critical 3, Major 7, Suggestion 1.
- The fix cycle and retest cycle will be added after the leader's fix round.
- The Limitations section (6.1) uses Task 1's L-01..L-07.

The report was written by Wang Yiqi; Wang Yutong (Task 1) checked it against the test data.

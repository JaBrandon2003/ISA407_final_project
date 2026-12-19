"""Merge automated (results/api_results.json) and manual (results/manual_results.json) results
into test_cases.csv, and write results/summary.json with the counts Task 2 needs.

    python3 testing/functional/merge_results.py
"""

import csv
import json
from collections import Counter
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
RES = HERE / "results"

results = {}
for name in ("api_results.json", "manual_results.json"):
    p = RES / name
    if p.exists():
        for case, r in json.loads(p.read_text(encoding="utf-8")).items():
            results.setdefault(case, {}).update(r, source=name.split("_")[0])

defect_by_case = {}
for d in csv.DictReader((HERE / "defects.csv").open(encoding="utf-8-sig")):
    for c in d["case_id"].split(";"):
        defect_by_case.setdefault(c.strip(), []).append(d["defect_id"])

path = HERE / "test_cases.csv"
rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
cols = list(rows[0])
for r in rows:
    res = results.get(r["case_id"])
    if not res:
        continue
    r["actual"] = res["actual"]
    r["result"] = res["result"]
    r["evidence"] = res.get("evidence") or (
        "results/api_results.json" if res["source"] == "api" else "results/manual_results.json")
    r["tester"] = "Wang Yutong"
    r["date"] = res.get("date") or str(date.today())
    if r["result"] == "fail" and not r["defect_id"]:
        r["defect_id"] = ";".join(defect_by_case.get(r["case_id"], []))
w = csv.DictWriter(path.open("w", newline="", encoding="utf-8-sig"), fieldnames=cols)
w.writeheader()
w.writerows(rows)

by_result = Counter(r["result"] or "not run" for r in rows)
by_module = {}
for r in rows:
    m = by_module.setdefault(r["module"], Counter())
    m[r["result"] or "not run"] += 1
defects = list(csv.DictReader((HERE / "defects.csv").open(encoding="utf-8-sig")))
sev_key = next(k for k in defects[0] if k.startswith("severity"))
summary = {
    "cases": len(rows),
    "by_result": dict(by_result),
    "pass_rate_of_executed": round(by_result["pass"] / max(1, sum(v for k, v in by_result.items() if k in ("pass", "fail"))), 3),
    "by_module": {k: dict(v) for k, v in by_module.items()},
    "defects": len(defects),
    "defects_by_severity": dict(Counter(d[sev_key] for d in defects)),
}
(RES / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False, indent=1))

"""Re-run the cases that failed only because the LLM account was temporarily out of credit
(2026-11-24 ~20:50) or because of the API rate limit. Updates results/api_results.json in place.

    uv run --package campus-api python testing/functional/rerun_cases.py
"""

import json
import time
import urllib.request

import run_api_checks as h

res_path = h.OUT / "api_results.json"
h.RESULTS.update(json.loads(res_path.read_text(encoding="utf-8")))
(a_mail, a_pw) = h.ACCOUNTS.read_text().splitlines()[0].split()[:2]
tok = h.call("POST", "/api/v1/auth/login", {"email": a_mail, "password": a_pw})[1]["token"]

s, b, _ = h.call("POST", "/api/v1/auth/send-code", {"email": "someone@gmail.com"})
h.record("REG-02", s == 400, f"{s} {b}")

sid = h.call("POST", "/api/v1/sessions", {}, tok)[1]["id"]
t0 = time.time()
s, b, _ = h.call("POST", f"/api/v1/sessions/{sid}/messages", {"content": "西浦有哪些图书馆？", "stream": False}, tok)
dt = time.time() - t0
h.LATENCY.append({"case": "QA-11", "question": "西浦有哪些图书馆？ (non-stream)", "first_token_s": "", "retrieval_done_s": "", "total_s": round(dt, 1)})
ok = s == 200 and isinstance(b, dict) and b.get("role") == "assistant" and len(b.get("content", "")) > 0
h.record("QA-11", ok, f"{s} non-streaming; {dt:.1f}s; status={b.get('status') if isinstance(b, dict) else None}; content {len(b.get('content', '')) if isinstance(b, dict) else 0} chars")

# GEN-02 / GEN-05 on the answer just produced
msgs = h.call("GET", f"/api/v1/sessions/{sid}/messages?limit=30", token=tok)[1]["items"]
asst = [m for m in msgs if m["role"] == "assistant"][-1]
old = asst["content"]
h.throttle("/api/v1")
req = urllib.request.Request(f"{h.BASE}/api/v1/messages/{asst['id']}:regenerate", data=b"",
                             headers={"Authorization": f"Bearer {tok}", "Accept": "text/event-stream"}, method="POST")
t0 = time.time()
with urllib.request.urlopen(req, timeout=300) as r:
    for line in r:
        if line.startswith(b"event: done"):
            break
msgs2 = h.call("GET", f"/api/v1/sessions/{sid}/messages?limit=30", token=tok)[1]["items"]
new = [m for m in msgs2 if m["role"] == "assistant"]
h.record("GEN-02", bool(new) and new[-1]["content"] and new[-1]["content"] != old and new[-1]["status"] == "done",
         f"{time.time() - t0:.1f}s; assistant messages visible {len(new)}; latest status {new[-1]['status']!r}, {len(new[-1]['content'])} chars, differs from old: {new[-1]['content'] != old}")
s, txt, _ = h.call("GET", f"/api/v1/messages/{new[-1]['id']}/plain", token=tok)
h.record("GEN-05", s == 200 and isinstance(txt, str) and len(txt) > 0 and "<" not in txt,
         f"{s}; plain text {len(txt) if isinstance(txt, str) else 0} chars; HTML tags present: {'<' in str(txt)}")

# GEN-01 stop
sid2 = h.call("POST", "/api/v1/sessions", {}, tok)[1]["id"]
events, ans, t = h.ask(tok, sid2, "请详细介绍西交利物浦大学20周年校庆期间举办的各项活动。", "GEN-01", stop_after=1.0)
lag = (t["total"] - t["stopped_at"]) if t["stopped_at"] else None
msgs = h.call("GET", f"/api/v1/sessions/{sid2}/messages?limit=30", token=tok)[1]["items"]
st = [m for m in msgs if m["role"] == "assistant"][-1]["status"]
h.record("GEN-01", t["stopped_at"] is not None and lag is not None and lag <= 3 and st in ("cancelled", "stopped"),
         f"stop sent at {t['stopped_at'] and round(t['stopped_at'], 1)}s; stream ended {lag and round(lag, 1)}s later; stored status {st!r}; partial answer {len(ans)} chars; done={h.ev_of(events, 'done')}")

res_path.write_text(json.dumps(h.RESULTS, ensure_ascii=False, indent=1), encoding="utf-8")
with (h.OUT / "latency.csv").open("a", encoding="utf-8") as fh:
    for r in h.LATENCY:
        fh.write(f"{r['case']},{r['question']},{r['first_token_s']},{r['retrieval_done_s']},{r['total_s']}\n")

"""FINAL-07C supplementary recheck after the course-vs-rule boundary fix.

Runs only the mixed official-fact/advice turn (F6) plus the S2-T4 follow-up
(F2) in fresh sessions. First-run results are never overwritten.
"""
import hashlib
import http.client
import json
import os
import sys
import time
import urllib.request

HOST, PORT = "127.0.0.1", 3800
PLAN = "/tmp/pp_final07c_plan.json"
OUT = "/tmp/pp_final07c_recheck.json"
if os.path.exists(OUT):
    print("REFUSE: recheck exists", file=sys.stderr)
    raise SystemExit(2)
plan = json.load(open(PLAN, encoding="utf-8"))
turns = {t["id"]: t for t in plan["turns"]}
out = dict(plan_sha256=hashlib.sha256(open(PLAN, "rb").read()).hexdigest(), results=[])


def req(method, path, ws, body=None, version=None):
    h = {"Content-Type": "application/json", "Accept": "application/json", "x-local-workspace": ws}
    if version is not None:
        h["X-State-Version"] = str(version)
    d = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    r = urllib.request.Request(f"http://{HOST}:{PORT}/api" + path, data=d, headers=h, method=method)
    with urllib.request.urlopen(r, timeout=300) as x:
        return x.status, x.read().decode()


def stream(sid, version, message, ws):
    body = json.dumps({"session_id": sid, "message": message}, ensure_ascii=False).encode()
    h = {"Content-Type": "application/json", "Accept": "application/x-ndjson",
         "X-State-Version": str(version), "x-local-workspace": ws}
    c = http.client.HTTPConnection(HOST, PORT, timeout=300)
    t0 = time.time()
    c.request("POST", "/api/chat/turn", body=body, headers=h)
    r = c.getresponse()
    events = [json.loads(line.decode()) for line in r if line.strip()]
    elapsed = round(time.time() - t0, 2)
    c.close()
    return r.status, events, elapsed


for tid in ("F6", "F2"):
    t = turns[tid]
    ws = t["workspace"]
    code, raw = req("POST", "/sessions", ws, {})
    sid = json.loads(raw)["session_id"]
    w = json.loads(req("GET", "/personal-workspace", ws)[1])
    status, events, elapsed = stream(sid, w["state_version"], t["message"], ws)
    fin = next((e for e in reversed(events) if "result" in e), {})
    res, cards = fin.get("result") or {}, fin.get("cards") or {}
    metrics = cards.get("metrics") or {}
    rec = dict(id=tid, session_id=sid, http=status, elapsed=elapsed,
               tokens=metrics.get("tokens", 0),
               model_calls=next((e["model_calls"] for e in events if "model_calls" in e), 0),
               answer=res.get("message") or "", tools=cards.get("tools"),
               sources=cards.get("sources"),
               trace={k: (cards.get("recommendationTrace") or {}).get(k)
                      for k in ("task", "deliverable", "decisionBasis", "execution")},
               failures=[e.get("failure") for e in events if "failure" in e])
    out["results"].append(rec)
    print(tid, "http", status, "tokens", rec["tokens"], "tools", rec["tools"])
    print("  answer:", rec["answer"][:900].replace("\n", " | "))
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
print(json.dumps(dict(out=OUT, tokens=sum(r["tokens"] for r in out["results"]),
                      calls=sum(r["model_calls"] for r in out["results"])), ensure_ascii=False))

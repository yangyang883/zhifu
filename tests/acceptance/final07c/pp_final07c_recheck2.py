"""FINAL-07C second recheck: verify the syllabus-claim gate on the mixed turn.

Only F6, fresh session, separate output. Earlier result files are untouched.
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
OUT = "/tmp/pp_final07c_recheck2.json"
if os.path.exists(OUT):
    print("REFUSE: recheck2 exists", file=sys.stderr)
    raise SystemExit(2)
plan = json.load(open(PLAN, encoding="utf-8"))
turn = next(t for t in plan["turns"] if t["id"] == "F6")
ws = turn["workspace"]


def req(method, path, body=None, version=None):
    h = {"Content-Type": "application/json", "Accept": "application/json", "x-local-workspace": ws}
    if version is not None:
        h["X-State-Version"] = str(version)
    d = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    r = urllib.request.Request(f"http://{HOST}:{PORT}/api" + path, data=d, headers=h, method=method)
    with urllib.request.urlopen(r, timeout=300) as x:
        return x.status, x.read().decode()


code, raw = req("POST", "/sessions", {})
sid = json.loads(raw)["session_id"]
w = json.loads(req("GET", "/personal-workspace")[1])
body = json.dumps({"session_id": sid, "message": turn["message"]}, ensure_ascii=False).encode()
h = {"Content-Type": "application/json", "Accept": "application/x-ndjson",
     "X-State-Version": str(w["state_version"]), "x-local-workspace": ws}
c = http.client.HTTPConnection(HOST, PORT, timeout=300)
t0 = time.time()
c.request("POST", "/api/chat/turn", body=body, headers=h)
r = c.getresponse()
events = [json.loads(line.decode()) for line in r if line.strip()]
elapsed = round(time.time() - t0, 2)
c.close()
fin = next((e for e in reversed(events) if "result" in e), {})
res, cards = fin.get("result") or {}, fin.get("cards") or {}
metrics = cards.get("metrics") or {}
out = dict(plan_sha256=hashlib.sha256(open(PLAN, "rb").read()).hexdigest(),
           id="F6", session_id=sid, http=r.status, elapsed=elapsed,
           tokens=metrics.get("tokens", 0),
           model_calls=next((e["model_calls"] for e in events if "model_calls" in e), 0),
           answer=res.get("message") or "", tools=cards.get("tools"),
           sources=cards.get("sources"),
           failures=[e.get("failure") for e in events if "failure" in e])
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
print("http", r.status, "tokens", out["tokens"], "tools", out["tools"])
print("answer:", out["answer"][:1000].replace("\n", " | "))
print(json.dumps({"out": OUT, "tokens": out["tokens"], "calls": out["model_calls"]}))

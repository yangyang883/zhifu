"""FINAL-08A: <=6-turn real qwen-plus/native targeted re-verification via PUBLIC URL.

Reproduces the two production failures in a session WITH a prior recommendation,
plus one new career-background scenario. No mock. Never overwrites an existing result.
"""
import http.client
import json
import os
import sys
import time

HOST = "a3b1c9ed9abe7d052.app.workbuddy.host"
WS = "73bc9c89cd30bc7a"  # 2025 cohort data-science, clean memory
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "final08a_result.json")
LOG = os.path.join(HERE, "final08a_log.txt")
if os.path.exists(OUT):
    print("REFUSE: result exists, no rerun/overwrite", file=sys.stderr)
    raise SystemExit(2)

# (session_key, message)
TURNS = [
    ("A", "想做数据库系统开发，Python写得还可以，但概率统计比较吃力。从专业课程里选3门最值得先学的，不要通识和通修，分别说说理由。"),
    ("A", "我只想比较数据库系统开发和算法研究这两个职业方向，结合我刚才说的基础，哪个更适合我先尝试？暂时不要推荐课程。"),
    ("B", "想做数据分析，统计基础还行，编程一般。从专业课里挑3门最值得先学的，说下理由。"),
    ("B", "我的培养方案里有《数据库系统与前沿技术》吗？如果有，请告诉我学分、类别、先修要求和出处，再解释为什么它没进刚才的前三。"),
    ("C", "我其实更想往精算与风险建模方向发展，数学还行但没怎么编程。想请你只比较两个方向——精算风控和数据工程——哪个更适合我先试，暂时不用推荐课程。"),
    ("C", "回到数据库系统开发，刚才推荐的第一门主要学什么？"),
]
fp = open(LOG, "w", encoding="utf-8", buffering=1)
def say(*a): print(*a, file=fp, flush=True)

def api(path, body=None, method="GET", accept="application/json", version=None, timeout=300):
    h = {"Content-Type": "application/json", "Accept": accept, "x-local-workspace": WS, "Host": HOST}
    if version is not None: h["X-State-Version"] = str(version)
    b = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    c = http.client.HTTPSConnection(HOST, timeout=timeout)
    c.request(method, path, body=b, headers=h)
    r = c.getresponse(); lines = [ln for ln in r]; status = r.status; c.close()
    return status, lines

def version():
    s, l = api("/api/personal-workspace?sharecode=6GG6BTBUXS")
    return json.loads(b"".join(l).decode())["state_version"]

def new_session():
    s, l = api("/api/sessions?sharecode=6GG6BTBUXS", {}, method="POST")
    return json.loads(b"".join(l).decode())["session_id"]

def turn(sid, ver, msg):
    body = json.dumps({"session_id": sid, "message": msg}, ensure_ascii=False).encode()
    h = {"Content-Type": "application/json", "Accept": "application/x-ndjson",
         "x-local-workspace": WS, "Host": HOST, "X-State-Version": str(ver)}
    t0 = time.time()
    c = http.client.HTTPSConnection(HOST, timeout=300)
    c.request("POST", "/api/chat/turn?sharecode=6GG6BTBUXS", body=body, headers=h)
    r = c.getresponse(); events = []
    for ln in r:
        if not ln.strip(): continue
        try: events.append(json.loads(ln.decode()))
        except Exception as e: events.append({"__parse_error": str(e)})
    status = r.status; elapsed = round(time.time() - t0, 2); c.close()
    fin = next((e for e in reversed(events) if "result" in e), {})
    res = fin.get("result") or {}; cards = fin.get("cards") or {}
    tr = cards.get("recommendationTrace") or {}; m = cards.get("metrics") or {}
    calls = next((e["model_calls"] for e in events if "model_calls" in e), 0)
    fails = [e.get("failure") for e in events if "failure" in e]
    return {"http": status, "elapsed": elapsed, "model_calls": calls, "tokens": m.get("tokens", 0),
            "build": tr.get("build"),
            "task": tr.get("task"), "deliverable": tr.get("deliverable"),
            "operation": tr.get("operation"), "decision": tr.get("decision"),
            "decisionBasis": tr.get("decisionBasis"), "targetScope": tr.get("targetScope"),
            "tools": cards.get("tools"),
            "answer": res.get("message") or "", "error": (res.get("error") or {}),
            "failures": fails}

sessions = {"A": new_session(), "B": new_session(), "C": new_session()}
say("sessions", sessions)
out = {"host": HOST, "ws": WS, "sessions": sessions, "turns": []}
for i, (sk, msg) in enumerate(TURNS, 1):
    sid = sessions[sk]; ver = version()
    rec = turn(sid, ver, msg); rec.update(id=f"R{i}", session=sk, message=msg)
    out["turns"].append(rec)
    say("\n=====", f"R{i}", sk, "http", rec["http"], "elapsed", rec["elapsed"],
        "calls", rec["model_calls"], "tokens", rec["tokens"], "build", rec["build"], "=====")
    say("USER:", msg)
    say("ROUTE:", json.dumps({k: rec[k] for k in ("task","deliverable","operation","decision","decisionBasis","targetScope")}, ensure_ascii=False))
    say("TOOLS:", json.dumps(rec["tools"], ensure_ascii=False))
    say("ANSWER:", rec["answer"][:1500].replace("\n", " | "))
    if rec["failures"]: say("FAIL:", json.dumps(rec["failures"], ensure_ascii=False)[:600])

with open(OUT, "w", encoding="utf-8") as f: json.dump(out, f, ensure_ascii=False, indent=1)
say("\nDONE tokens", sum(t["tokens"] for t in out["turns"]), "calls", sum(t["model_calls"] for t in out["turns"]))
print(json.dumps({"out": OUT, "tokens": sum(t["tokens"] for t in out["turns"]),
                  "calls": sum(t["model_calls"] for t in out["turns"]),
                  "builds": list(set(t["build"] for t in out["turns"]))}, ensure_ascii=False))

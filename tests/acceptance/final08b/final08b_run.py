"""FINAL-08B: <=6-turn real qwen-plus/native targeted acceptance via PUBLIC URL.

Group 1: 2024 cohort data-science (DEFAULT local archive, no workspace header).
         R1 confirm BDT214 exists, R2 数据库系统开发 recommendation, R3 category scope.
Group 2: 2025 cohort information-management (different cohort/major/career).
         R4 Java后端开发, R5 hypothetical isolation, R6 数据分析.
No mock. Never overwrites an existing result.
"""
import http.client
import json
import os
import sys
import time

HOST = "a3b1c9ed9abe7d052.app.workbuddy.host"
SHARE = "/api/chat/turn?sharecode=6GG6BTBUXS"
WS_DEFAULT = None  # 2024 cohort data-science, default archive
WS_B = "6416b6a1cb23ea39"  # 2025 cohort information management
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "final08b_result.json")
LOG = os.path.join(HERE, "final08b_log.txt")
if os.path.exists(OUT):
    print("REFUSE: result exists, no rerun/overwrite", file=sys.stderr)
    raise SystemExit(2)

# (session_key, workspace, message)
TURNS = [
    ("A", WS_DEFAULT, "我的培养方案里有《数据库系统与前沿技术》吗？请告诉我它的课程代码、学分和类别，以及出处。"),
    ("A", WS_DEFAULT, "我想往数据库系统开发方向发展，Python写得还可以，但概率统计比较吃力。从专业课程里推荐3门最值得先学的，说明每门跟这个方向的关联。"),
    ("A", WS_DEFAULT, "还是数据库系统开发方向，重新推荐3门，只看专业课程，不要通识和通修，也不要数学类课程。"),
    ("B", WS_B, "我想做Java后端开发，有一定编程基础。从我的专业课程里推荐3门最值得先学的，说说理由。"),
    ("B", WS_B, "假设我改成数据分析方向，只在这个假设里重新推荐3门课程，不要动我原来的目标。"),
    ("B", WS_B, "回到我的真实目标Java后端开发，刚才推荐的第一门主要学什么？"),
]
fp = open(LOG, "w", encoding="utf-8", buffering=1)
def say(*a): print(*a, file=fp, flush=True)

def headers(version=None, accept="application/json", ws=None):
    h = {"Content-Type": "application/json", "Accept": accept, "Host": HOST}
    if ws: h["x-local-workspace"] = ws
    if version is not None: h["X-State-Version"] = str(version)
    return h

def api(path, body=None, method="GET", version=None, ws=None, timeout=300):
    b = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    c = http.client.HTTPSConnection(HOST, timeout=timeout)
    c.request(method, path, body=b, headers=headers(version, ws=ws))
    r = c.getresponse(); lines = [ln for ln in r]; status = r.status; c.close()
    return status, lines

def version(ws):
    s, l = api("/api/personal-workspace?sharecode=6GG6BTBUXS", ws=ws)
    return json.loads(b"".join(l).decode())["state_version"]

def new_session(ws):
    s, l = api("/api/sessions?sharecode=6GG6BTBUXS", {}, method="POST", ws=ws)
    return json.loads(b"".join(l).decode())["session_id"]

def turn(sid, ver, msg, ws):
    body = json.dumps({"session_id": sid, "message": msg}, ensure_ascii=False).encode()
    h = headers(ver, accept="application/x-ndjson", ws=ws)
    t0 = time.time()
    c = http.client.HTTPSConnection(HOST, timeout=300)
    c.request("POST", SHARE, body=body, headers=h)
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
    rc = cards.get("recommend_courses") or {}
    recs = [{"code": r.get("course", {}).get("code"), "name": r.get("course", {}).get("name"),
             "category": r.get("course", {}).get("category"), "score": r.get("score"),
             "skill": r.get("skill"), "reason": (r.get("reason") or "")[:160]} for r in rc.get("recommendations", [])]
    return {"http": status, "elapsed": elapsed, "model_calls": calls, "tokens": m.get("tokens", 0),
            "build": tr.get("build"), "task": tr.get("task"), "deliverable": tr.get("deliverable"),
            "operation": tr.get("operation"), "decision": tr.get("decision"),
            "decisionBasis": tr.get("decisionBasis"), "targetScope": tr.get("targetScope"),
            "tools": cards.get("tools"), "recommendations": recs,
            "answer": res.get("message") or "", "error": (res.get("error") or {}),
            "failures": fails}

sessions = {"A": new_session(WS_DEFAULT), "B": new_session(WS_B)}
say("sessions", sessions)
out = {"host": HOST, "sessions": sessions, "turns": []}
for i, (sk, ws, msg) in enumerate(TURNS, 1):
    sid = sessions[sk]; ver = version(ws)
    rec = turn(sid, ver, msg, ws); rec.update(id=f"R{i}", session=sk, workspace=ws or "DEFAULT-2024", message=msg)
    out["turns"].append(rec)
    say("\n=====", f"R{i}", sk, rec["workspace"], "http", rec["http"], "elapsed", rec["elapsed"],
        "calls", rec["model_calls"], "tokens", rec["tokens"], "build", rec["build"], "=====")
    say("USER:", msg)
    say("ROUTE:", json.dumps({k: rec[k] for k in ("task","deliverable","operation","decision","decisionBasis","targetScope")}, ensure_ascii=False))
    say("TOOLS:", json.dumps(rec["tools"], ensure_ascii=False))
    say("RECS:", json.dumps(rec["recommendations"], ensure_ascii=False))
    say("ANSWER:", rec["answer"][:1200].replace("\n", " | "))
    if rec["failures"]: say("FAIL:", json.dumps(rec["failures"], ensure_ascii=False)[:600])

with open(OUT, "w", encoding="utf-8") as f: json.dump(out, f, ensure_ascii=False, indent=1)
say("\nDONE tokens", sum(t["tokens"] for t in out["turns"]), "calls", sum(t["model_calls"] for t in out["turns"]))
print(json.dumps({"out": OUT, "tokens": sum(t["tokens"] for t in out["turns"]),
                  "calls": sum(t["model_calls"] for t in out["turns"]),
                  "builds": list(set(t["build"] for t in out["turns"]))}, ensure_ascii=False))

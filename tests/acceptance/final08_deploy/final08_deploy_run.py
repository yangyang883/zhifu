"""FINAL-08-DEPLOY: 4-turn real qwen-plus/native acceptance via the PUBLIC share URL.

Every request goes through the external WorkBuddy share domain (sharecode), so each
turn's trace.build is direct evidence of the ACTUAL publicly-served version.
Fresh synthetic student session, real qwen-plus, native protocol, no mock.
Never overwrites an existing result file.
"""
import http.client
import json
import os
import sys
import time

HOST = "a3b1c9ed9abe7d052.app.workbuddy.host"
BASE = "/?sharecode=6GG6BTBUXS"
WS = "73bc9c89cd30bc7a"  # legal 2025 cohort data-science workspace (clean memory)
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "final08_deploy_result.json")
LOG = os.path.join(HERE, "final08_deploy_log.txt")
if os.path.exists(OUT):
    print("REFUSE: result exists, no rerun/overwrite", file=sys.stderr)
    raise SystemExit(2)

TURNS = [
    ("T1", "想做数据库系统开发，Python写得还可以，但概率统计比较吃力。从专业课程里选3门最值得先学的，不要通识和通修，分别说说理由。"),
    ("T2", "我的培养方案里有《数据库系统与前沿技术》吗？如果有，请告诉我学分、类别、先修要求和出处，再解释为什么它没进刚才的前三。"),
    ("T3", "只查BDT214的中文课名、课程类别、学分和官方页码。"),
    ("T4", "我只想比较数据库系统开发和算法研究这两个职业方向，结合我刚才说的基础，哪个更适合我先尝试？暂时不要推荐课程。"),
]

fp = open(LOG, "w", encoding="utf-8", buffering=1)
def say(*a):
    print(*a, file=fp, flush=True)

def hdr(accept="application/json"):
    return {"Content-Type": "application/json", "Accept": accept,
            "x-local-workspace": WS, "Host": HOST}

def req(path, body, method="POST", accept="application/json", timeout=300):
    b = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    h = hdr(accept)
    c = http.client.HTTPSConnection(HOST, timeout=timeout)
    c.request(method, path, body=b, headers=h)
    r = c.getresponse()
    raw = r.read().decode()
    status = r.status
    c.close()
    return status, raw

def stream_turn(sid, version, message):
    body = json.dumps({"session_id": sid, "message": message}, ensure_ascii=False).encode()
    h = hdr("application/x-ndjson")
    h["X-State-Version"] = str(version)
    c = http.client.HTTPSConnection(HOST, timeout=300)
    t0 = time.time()
    c.request("POST", "/api/chat/turn?sharecode=6GG6BTBUXS", body=body, headers=h)
    r = c.getresponse()
    events, t_first, t_text = [], None, None
    for line in r:
        if not line.strip():
            continue
        now = time.time()
        try:
            ev = json.loads(line.decode())
        except Exception as e:
            ev = {"__parse_error": str(e)}
        if t_first is None:
            t_first = now
        if "text" in ev and t_text is None:
            t_text = now
        events.append(ev)
    full = round(time.time() - t0, 3)
    status = r.status
    c.close()
    return status, events, {"first_event_ms": round((t_first - t0) * 1000) if t_first else None,
                            "first_text_ms": round((t_text - t0) * 1000) if t_text else None,
                            "full_ms": round(full * 1000), "elapsed": full}

# new session + workspace version via public URL
code, raw = req("/api/sessions?sharecode=6GG6BTBUXS", {})
sess = json.loads(raw)
sid = sess["session_id"]
code_w, raw_w = req("/api/personal-workspace?sharecode=6GG6BTBUXS", None, method="GET")
ws = json.loads(raw_w)
version = ws["state_version"]
say("PUBLIC HOST:", HOST, "SID:", sid, "version:", version, "curriculum:", ws.get("curriculum"))

out = {"host": HOST, "sharecode": "6GG6BTBUXS", "workspace": WS, "session_id": sid,
       "curriculum": ws.get("curriculum"), "protocol": "native", "model": "qwen-plus",
       "via_public_url": True, "turns": []}

for tid, msg in TURNS:
    # state_version is owned by the server; re-read it each turn before posting
    cw, rw = req("/api/personal-workspace?sharecode=6GG6BTBUXS", None, method="GET")
    version = json.loads(rw)["state_version"]
    say("turn", tid, "state_version:", version)
    status, events, timing = stream_turn(sid, version, msg)
    fin = next((e for e in reversed(events) if "result" in e), {})
    res = fin.get("result") or {}
    cards = fin.get("cards") or {}
    tr = cards.get("recommendationTrace") or {}
    metrics = cards.get("metrics") or {}
    calls = next((e["model_calls"] for e in events if "model_calls" in e), 0)
    failures = [e.get("failure") for e in events if "failure" in e]
    answer = res.get("message") or ""
    rec = {
        "id": tid, "message": msg, "http": status, **timing,
        "model_calls": calls, "tokens": metrics.get("tokens", 0),
        "model_ms": metrics.get("model_ms", 0), "stages": metrics.get("stages"),
        "build": tr.get("build"), "protocol": tr.get("protocol"), "pid": tr.get("pid"),
        "result": {k: res.get(k) for k in ("status", "source", "coverage", "error")},
        "intent": {k: (res.get("intent") or {}).get(k) for k in ("intent_type", "business_action", "state_delta")},
        "trace": {k: tr.get(k) for k in ("task", "deliverable", "decision", "decisionBasis",
                  "targetScope", "goalSource", "operation", "execution", "extraction", "matching")},
        "tools": cards.get("tools"), "sources": cards.get("sources"), "basis": cards.get("basis"),
        "cards": {k: cards.get(k) for k in ("recommend_courses", "planning", "audit", "search_courses")
                  if cards.get(k) is not None},
        "failures": failures, "parse_errors": [e for e in events if "__parse_error" in e],
        "answer": answer,
    }
    out["turns"].append(rec)
    say("\n=====", tid, "http", status, "elapsed", timing["elapsed"],
        "calls", calls, "tokens", rec["tokens"], "build", rec["build"], "=====")
    say("USER:", msg)
    say("ANSWER:", answer)
    say("INTENT:", json.dumps(rec["intent"], ensure_ascii=False))
    say("TRACE:", json.dumps(rec["trace"], ensure_ascii=False))
    say("TOOLS:", json.dumps(rec["tools"], ensure_ascii=False)[:4000])
    say("CARDS:", json.dumps(rec["cards"], ensure_ascii=False)[:4000])
    if failures:
        say("FAILURE:", json.dumps(failures, ensure_ascii=False)[:800])

with open(OUT, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
say("\n=== DONE ===", "builds:", [t["build"] for t in out["turns"]],
    "tokens:", sum(t["tokens"] for t in out["turns"]),
    "calls:", sum(t["model_calls"] for t in out["turns"]))
print(json.dumps({"out": OUT, "builds": [t["build"] for t in out["turns"]],
                  "tokens": sum(t["tokens"] for t in out["turns"]),
                  "calls": sum(t["model_calls"] for t in out["turns"])}, ensure_ascii=False))

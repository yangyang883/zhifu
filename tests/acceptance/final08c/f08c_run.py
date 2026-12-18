"""FINAL-08C: <=8-turn real qwen-plus/native acceptance on a fresh isolated DB.

Covers: open consultation, single-course code fact, multi-course combination,
course detail + personal advice, official rule compound, missing-policy text,
off-list follow-up, and course->career switch. No mock. Never overwrites result.
"""
import http.client
import json
import os
import sys
import time

HOST, PORT = "127.0.0.1", 3900
TOKEN = "pathpilot-dev-0123456789abcdef0123456789abcdef"
DB = "/tmp/pp_final08c.sqlite"
WS_A = "c2540cfad96fe513"   # 2024 information management
WS_B = "d1857669502edf43"   # 2025 digital-trade experimental class
HERE = os.path.dirname(os.path.abspath(__file__))
SUFFIX = os.environ.get("F08C_SUFFIX", "")
OUT = os.path.join(HERE, f"f08c_result{SUFFIX}.json")
LOG = os.path.join(HERE, f"f08c_log{SUFFIX}.txt")
if os.path.exists(OUT):
    print("REFUSE: result exists, no rerun/overwrite", file=sys.stderr)
    raise SystemExit(2)

# (id, workspace, message)
TURNS = [
    ("R1", WS_A, "我在学数据管理方向，概率统计基础一般。结合我的情况说说选课思路就好，不用列具体课程。"),
    ("R2", WS_A, "《数据库系统与前沿技术》在培养方案里吗？它的课程代码、学分、类别和页码分别是多少，照官方目录给。"),
    ("R3", WS_A, "把数据结构与算法分析、数据库系统与前沿技术、应用工程数学这几门课，各自的代码、学分和类别列一下。"),
    ("R4", WS_B, "《计算与数据科学导论》（BDT106）是多少学分、属于哪类？另外按我现在的情况给一句选课顺序建议，别把能力推断说成官方教学大纲。"),
    ("R5", WS_A, "我们这届通识、通修、专业三类分别要修够多少学分，毕业最低总学分是多少？能标出处的就标。"),
    ("R6", WS_B, "学校本科生学籍管理办法里，休学与复学的资格条件是怎么规定的？只按能查到的原文说，查不到的部分单独标出来。"),
    ("R7", WS_A, "我的培养方案里有《数据库系统与前沿技术》吗？如果有，告诉我学分、类别、先修要求和出处，再解释为什么它没进刚才的前三。"),
    ("R8", WS_A, "不推荐课程了。我只想比较数据库系统开发和算法研究这两个职业方向，结合我刚才说的基础，哪个更适合我先尝试？"),
]

fp = open(LOG, "w", encoding="utf-8", buffering=1)


def say(*a):
    print(*a, file=fp, flush=True)


def req(method, path, ws, body=None, version=None, accept="application/json"):
    h = {"Content-Type": "application/json", "Accept": accept,
         "Authorization": "Bearer " + TOKEN}
    if ws:
        h["x-local-workspace"] = ws
    if version is not None:
        h["X-State-Version"] = str(version)
    d = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    c = http.client.HTTPConnection(HOST, PORT, timeout=300)
    c.request(method, "/api" + path, body=d, headers=h)
    r = c.getresponse()
    lines = [ln for ln in r]
    status = r.status
    c.close()
    return status, lines


def ws_state(ws):
    s, l = req("GET", "/personal-workspace", ws)
    return json.loads(b"".join(l).decode())


def new_session(ws):
    s, l = req("POST", "/sessions", ws, {})
    return json.loads(b"".join(l).decode())["session_id"]


def turn(sid, version, message, ws):
    body = json.dumps({"session_id": sid, "message": message}, ensure_ascii=False).encode()
    h = {"Content-Type": "application/json", "Accept": "application/x-ndjson",
         "Authorization": "Bearer " + TOKEN, "x-local-workspace": ws,
         "X-State-Version": str(version)}
    c = http.client.HTTPConnection(HOST, PORT, timeout=300)
    t0 = time.time()
    c.request("POST", "/api/chat/turn", body=body, headers=h)
    r = c.getresponse()
    events = [json.loads(ln.decode()) for ln in r if ln.strip()]
    status = r.status
    full = round(time.time() - t0, 3)
    c.close()
    return status, events, round(full, 2)


say("=== FINAL-08C 8 轮真实验收 ===", "db", DB, "turns", len(TURNS))
sessions = {}
for ws in (WS_A, WS_B):
    sessions[ws] = new_session(ws)
    say("session", ws, sessions[ws], "version", ws_state(ws)["state_version"])

out = dict(db=DB, workspaces={WS_A: "uibe-2024-120102-none", WS_B: "uibe-2025-080910T-数字贸易实验班"},
           sessions=sessions, turns=[], results=[])
for tid, ws, msg in TURNS:
    sid = sessions[ws]
    ver = ws_state(ws)["state_version"]
    status, events, elapsed = turn(sid, ver, msg, ws)
    fin = next((e for e in reversed(events) if "result" in e), {})
    res, cards = fin.get("result") or {}, fin.get("cards") or {}
    tr = cards.get("recommendationTrace") or {}
    metrics = cards.get("metrics") or {}
    calls = next((e["model_calls"] for e in events if "model_calls" in e), 0)
    failures = [e.get("failure") for e in events if "failure" in e]
    answer = res.get("message") or ""
    sources = cards.get("sources") or []
    rec = dict(id=tid, workspace=ws, message=msg, session_id=sid, http=status,
               elapsed=elapsed, model_calls=calls, tokens=metrics.get("tokens", 0),
               model_ms=metrics.get("model_ms", 0), stages=metrics.get("stages"),
               request_id=res.get("request_id"),
               result={k: res.get(k) for k in ("status", "source", "coverage", "error")},
               trace={k: tr.get(k) for k in ("task", "deliverable", "decision", "decisionBasis",
                                             "executed", "required", "reason", "publication",
                                             "status", "build", "protocol", "targetScope")},
               tools=cards.get("tools"), sources=sources, failures=failures, answer=answer)
    out["results"].append(rec)
    say("\n=====", tid, "http", status, "elapsed", elapsed, "calls", calls,
        "tokens", rec["tokens"], "build", tr.get("build"), "=====")
    say("USER:", msg)
    say("ANSWER:", answer[:2000].replace("\n", " | "))
    say("TRACE:", json.dumps(rec["trace"], ensure_ascii=False))
    say("TOOLS:", json.dumps(rec["tools"], ensure_ascii=False))
    say("SOURCES:", json.dumps(sources, ensure_ascii=False)[:800])
    if failures:
        say("FAILURE:", json.dumps(failures, ensure_ascii=False)[:500])

with open(OUT, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
say("\n=== DONE ===", "tokens", sum(r["tokens"] for r in out["results"]),
    "calls", sum(r["model_calls"] for r in out["results"]))
fp.close()
print(json.dumps(dict(out=OUT, tokens=sum(r["tokens"] for r in out["results"]),
                      calls=sum(r["model_calls"] for r in out["results"])), ensure_ascii=False))

"""FINAL-10A: <=6-turn real qwen-plus/native acceptance on a fresh isolated DB.

Chain: recommendation -> detail -> generate plan from the saved list -> tighten
hard cap -> compare candidates -> ordinary consultation. No mock, no preset
memory, no assertion changes. Records real tool receipts, plan candidates,
credit totals, candidate scope, state versions and answers. Never overwrites.
"""
import http.client
import json
import os
import sys
import time

HOST, PORT = "127.0.0.1", 3900
TOKEN = "pathpilot-dev-0123456789abcdef0123456789abcdef"
HERE = os.path.dirname(os.path.abspath(__file__))
SUFFIX = os.environ.get("F10A_SUFFIX", "")
DB = f"/tmp/pp_final10a{SUFFIX}.sqlite"
# No x-local-workspace header: the default workflow-demo identity is the 2024
# 数据科学与大数据技术 普通班 (uibe-2024-080910T-none) synthetic student.
OUT = os.path.join(HERE, f"f10a_result{SUFFIX}.json")
LOG = os.path.join(HERE, f"f10a_log{SUFFIX}.txt")
if os.path.exists(OUT):
    print("REFUSE: result exists, no rerun/overwrite", file=sys.stderr)
    raise SystemExit(2)

# R1 must state a direction so the recommendation actually publishes; otherwise
# "objective_goal_missing" leaves no saved list and the chain cannot be tested.
# R3 is the compound production failure (total credits + scope + cap + keep +
# generate + reason); R4 changes a hard bound; R6 returns to consultation.
TURNS = [
    ("R1", "我想往AI工程方向发展，按这个方向推荐几门下学期能选的课，列个清单就好"),
    ("R2", "第二门课具体讲什么？它的学分、类别和先修要求是什么"),
    ("R3", "帮我算一下刚才推荐的那几门课总共多少学分，范围就限定这几门，最多7学分，"
           "保留第一门，再给我生成下学期选课方案，并说明为什么这么排"),
    ("R4", "把学分上限收紧到6学分，范围还是刚才那几门，重新生成方案"),
    ("R5", "对比一下刚才生成的候选方案，哪套更适合我"),
    ("R6", "不排课了，聊聊我这个方向接下来该补哪些能力"),
]

fp = open(LOG, "w", encoding="utf-8", buffering=1)


def say(*a):
    print(*a, file=fp, flush=True)


def req(method, path, body=None, version=None, accept="application/json"):
    h = {"Content-Type": "application/json", "Accept": accept,
         "Authorization": "Bearer " + TOKEN}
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


def ws_state():
    s, l = req("GET", "/personal-workspace")
    return json.loads(b"".join(l).decode())


def new_session():
    s, l = req("POST", "/sessions", {})
    return json.loads(b"".join(l).decode())["session_id"]


def turn(sid, version, message):
    body = json.dumps({"session_id": sid, "message": message}, ensure_ascii=False).encode()
    h = {"Content-Type": "application/json", "Accept": "application/x-ndjson",
         "Authorization": "Bearer " + TOKEN, "X-State-Version": str(version)}
    c = http.client.HTTPConnection(HOST, PORT, timeout=300)
    t0 = time.time()
    c.request("POST", "/api/chat/turn", body=body, headers=h)
    r = c.getresponse()
    events = [json.loads(ln.decode()) for ln in r if ln.strip()]
    status = r.status
    c.close()
    return status, events, round(time.time() - t0, 2)


say("=== FINAL-10A 6 轮真实验收 ===", "db", DB, "turns", len(TURNS))
sid = new_session()
ver0 = ws_state()["state_version"]
say("session", sid, "version", ver0)

out = dict(db=DB, identity="uibe-2024-080910T-none / workflow-demo",
           session=sid, turns=TURNS, results=[])
for tid, msg in TURNS:
    ver = ws_state()["state_version"]
    status, events, elapsed = turn(sid, ver, msg)
    fin = next((e for e in reversed(events) if "result" in e), {})
    res, cards = fin.get("result") or {}, fin.get("cards") or {}
    tr = cards.get("recommendationTrace") or {}
    metrics = cards.get("metrics") or {}
    calls = next((e["model_calls"] for e in events if "model_calls" in e), 0)
    failures = [e.get("failure") for e in events if "failure" in e]
    answer = res.get("message") or ""
    plan = cards.get("plan_semester") or {}
    rec = dict(
        id=tid, message=msg, http=status, elapsed=elapsed, model_calls=calls,
        tokens=metrics.get("tokens", 0), model_ms=metrics.get("model_ms", 0),
        state_version_before=ver, state_version_after=ws_state()["state_version"],
        request_id=res.get("request_id"),
        result={k: res.get(k) for k in ("status", "source", "coverage", "error")},
        trace={k: tr.get(k) for k in ("task", "deliverable", "decision", "decisionBasis",
                                      "executed", "required", "reason", "publication",
                                      "status", "build", "protocol", "targetScope")},
        tools=cards.get("tools"), sources=cards.get("sources"),
        goal_courses=cards.get("goal_courses"), planCourses=cards.get("planCourses"),
        basis=cards.get("basis"),
        plan_semester={k: plan.get(k) for k in ("is_simulated", "planning_status", "truncated",
                                                "scenario_diff", "infeasibility", "goal_courses",
                                                "warnings", "errors", "plan_candidates")},
        recommend_courses=cards.get("recommend_courses"),
        card_keys=sorted(cards.keys()), failures=failures, answer=answer,
    )
    out["results"].append(rec)
    say("\n=====", tid, "http", status, "elapsed", elapsed, "calls", calls,
        "tokens", rec["tokens"], "ver", ver, "->", rec["state_version_after"],
        "build", tr.get("build"), "=====")
    say("USER:", msg)
    say("ANSWER:", answer[:2500].replace("\n", " | "))
    say("TRACE:", json.dumps(rec["trace"], ensure_ascii=False))
    say("TOOLS:", json.dumps(rec["tools"], ensure_ascii=False))
    say("PLAN_CANDIDATES:", json.dumps(plan.get("plan_candidates"), ensure_ascii=False)[:2500])
    say("GOAL_COURSES:", json.dumps(cards.get("goal_courses"), ensure_ascii=False))
    say("CARD_KEYS:", json.dumps(sorted(cards.keys()), ensure_ascii=False))
    if failures:
        say("FAILURE:", json.dumps(failures, ensure_ascii=False)[:500])

with open(OUT, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
say("\n=== DONE ===", "tokens", sum(r["tokens"] for r in out["results"]),
    "calls", sum(r["model_calls"] for r in out["results"]))
fp.close()
print(json.dumps(dict(out=OUT, tokens=sum(r["tokens"] for r in out["results"]),
                      calls=sum(r["model_calls"] for r in out["results"])), ensure_ascii=False))

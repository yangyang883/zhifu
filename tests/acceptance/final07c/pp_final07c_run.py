"""FINAL-07C: 6-turn real qwen-plus acceptance runner (serial, read-only capture).

Fresh isolated SQLite, two cohorts / two bound curricula, no preset memory or
records. Captures real tool receipts, cards, sources, trace, token metrics and
SQLite snapshot rows. Never overwrites an existing result file.
"""
import hashlib
import http.client
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request

HOST, PORT = "127.0.0.1", 3800
DB = "/tmp/pp_final07c.sqlite"
PLAN = "/tmp/pp_final07c_plan.json"
OUT = "/tmp/pp_final07c_result.json"
LOG = "/tmp/pp_final07c_log.txt"
if os.path.exists(OUT):
    print("REFUSE: result exists, no rerun/overwrite", file=sys.stderr)
    raise SystemExit(2)
plan = json.load(open(PLAN, encoding="utf-8"))
PLAN_SHA = hashlib.sha256(open(PLAN, "rb").read()).hexdigest()
TURNS = plan["turns"]
fp = open(LOG, "w", encoding="utf-8", buffering=1)


def say(*a):
    print(*a, file=fp, flush=True)


def req(method, path, ws, body=None, version=None):
    h = {"Content-Type": "application/json", "Accept": "application/json", "x-local-workspace": ws}
    if version is not None:
        h["X-State-Version"] = str(version)
    d = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    r = urllib.request.Request(f"http://{HOST}:{PORT}/api" + path, data=d, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=300) as x:
            return x.status, x.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
    except Exception as e:
        return -1, json.dumps({"transport_error": type(e).__name__, "detail": str(e)[:200]})


def workspace(ws):
    return json.loads(req("GET", "/personal-workspace", ws)[1])


def board(sid, ws):
    code, raw = req("GET", f"/sessions/{sid}", ws)
    try:
        return code, json.loads(raw)
    except Exception:
        return code, {"raw": raw[:400]}


TABLES = ["student_memory", "academic_hints", "hint_settings", "session_board",
          "planner_candidates", "plan_versions", "personal_profiles", "chat_turn_state",
          "chat_sessions", "personal_course_records", "formal_action_receipts"]


def snapshot(ws):
    stu = "local-" + ws
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    out = {}
    for t in TABLES:
        try:
            col = "student" if t in {"academic_hints", "hint_settings"} else "student_id"
            out[t] = [dict(r) for r in db.execute(f'SELECT * FROM "{t}" WHERE {col}=?', (stu,))]
        except sqlite3.OperationalError as e:
            out[t] = {"error": str(e)[:120]}
    db.close()
    return out


def brief(s):
    return {t: len(v) if isinstance(v, list) else v for t, v in s.items()}


def stream_turn(sid, version, message, ws):
    body = json.dumps({"session_id": sid, "message": message}, ensure_ascii=False).encode()
    h = {"Content-Type": "application/json", "Accept": "application/x-ndjson",
         "X-State-Version": str(version), "x-local-workspace": ws}
    c = http.client.HTTPConnection(HOST, PORT, timeout=300)
    t0 = time.time()
    c.request("POST", "/api/chat/turn", body=body, headers=h)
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
    c.close()
    return r.status, events, {"first_event_ms": round((t_first - t0) * 1000) if t_first else None,
                             "first_text_ms": round((t_text - t0) * 1000) if t_text else None,
                             "full_ms": round(full * 1000), "elapsed": round(full, 2)}


def err_class(status, events, res):
    fail = [e.get("failure") for e in events if "failure" in e]
    text = " ".join(str((f or {}).get("code") or (f or {}).get("message") or "") for f in fail)
    text += " " + str((res.get("error") or {}).get("code") or "")
    if status == 504 or "GATEWAY_TIMEOUT" in text:
        return "http_504_gateway_timeout"
    if status == 502 or "UPSTREAM_SCHEMA_INVALID" in text:
        return "http_502_upstream"
    if status != 200:
        return f"http_{status}"
    if fail:
        return "model_or_other_failure"
    return "none"


say("=== FINAL-07C 6 轮真实验收 ===", "plan_sha", PLAN_SHA, "db", DB, "turns", len(TURNS))
out = dict(plan_sha256=PLAN_SHA, db=DB, workspaces=plan["workspaces"], turns=[], results=[])
sessions = {}
for ws in plan["workspaces"]:
    code, raw = req("POST", "/sessions", ws, {})
    sessions[ws] = json.loads(raw).get("session_id")
    say("session", ws, code, sessions[ws], "state_version", workspace(ws)["state_version"])
out["sessions"] = sessions

for turn in TURNS:
    tid, ws = turn["id"], turn["workspace"]
    sid = sessions[ws]
    w = workspace(ws)
    pre = snapshot(ws)
    cb, pre_board = board(sid, ws)
    status, events, timing = stream_turn(sid, w["state_version"], turn["message"], ws)
    fin = next((e for e in reversed(events) if "result" in e), {})
    res, cards = fin.get("result") or {}, fin.get("cards") or {}
    tr, metrics = cards.get("recommendationTrace") or {}, cards.get("metrics") or {}
    calls = next((e["model_calls"] for e in events if "model_calls" in e), 0)
    failures = [e.get("failure") for e in events if "failure" in e]
    post = snapshot(ws)
    ca, post_board = board(sid, ws)
    answer = res.get("message") or ""
    rec = dict(id=tid, kind=turn["kind"], message=turn["message"], expect=turn["expect"],
               workspace=ws, curriculum=plan["workspaces"][ws], session_id=sid,
               http=status, **timing, model_calls=calls, tokens=metrics.get("tokens", 0),
               model_ms=metrics.get("model_ms", 0), stages=metrics.get("stages"),
               request_id=res.get("request_id"),
               result={k: res.get(k) for k in ("status", "source", "coverage", "error")},
               intent={k: (res.get("intent") or {}).get(k) for k in ("intent_type", "business_action", "state_delta")},
               trace={k: tr.get(k) for k in ("task", "deliverable", "decision", "decisionBasis", "executed",
                                             "required", "reason", "publication", "status", "build", "protocol",
                                             "targetScope", "execution")},
               tools=cards.get("tools"), sources=cards.get("sources"), basis=cards.get("basis"),
               cards={k: cards.get(k) for k in ("recommend_courses", "search_courses", "course_details",
                                                "search_rules", "planning", "audit") if cards.get(k) is not None},
               board_before={k: pre_board.get(k) for k in ("state_version", "memories", "memory_authorization")},
               board_after={k: post_board.get(k) for k in ("state_version", "memories", "memory_authorization")},
               failures=failures, parse_errors=[e for e in events if "__parse_error" in e],
               error_class=err_class(status, events, res),
               pre=brief(pre), post=brief(post), answer=answer)
    out["results"].append(rec)
    say("\n=====", tid, turn["kind"], "http", status, "elapsed", timing["elapsed"],
        "calls", calls, "tokens", rec["tokens"], "build", tr.get("build"), "err", rec["error_class"], "=====")
    say("USER:", turn["message"])
    say("ANSWER:", answer[:2200].replace("\n", " | "))
    say("TRACE:", json.dumps(rec["trace"], ensure_ascii=False))
    say("TOOLS:", json.dumps(rec["tools"], ensure_ascii=False))
    say("SOURCES:", json.dumps(rec["sources"], ensure_ascii=False)[:1200])
    say("CARDS:", json.dumps(rec["cards"], ensure_ascii=False)[:2200])
    say("STATE Δ:", {k: (rec["pre"][k], rec["post"][k]) for k in rec["pre"] if rec["pre"][k] != rec["post"][k]})
    if failures:
        say("FAILURE:", json.dumps(failures, ensure_ascii=False)[:500])

out["turns"] = [dict(id=t["id"], kind=t["kind"], message=t["message"], workspace=t["workspace"]) for t in TURNS]
out["final_db"] = {ws: snapshot(ws) for ws in plan["workspaces"]}
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
say("\n=== DONE ===", "total tokens", sum(r["tokens"] for r in out["results"]),
    "total calls", sum(r["model_calls"] for r in out["results"]))
fp.close()
print(json.dumps(dict(out=OUT, plan_sha=PLAN_SHA,
                      tokens=sum(r["tokens"] for r in out["results"]),
                      calls=sum(r["model_calls"] for r in out["results"])), ensure_ascii=False))

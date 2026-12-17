"""FINAL-07D: 6-turn real qwen-plus continuous acceptance runner (serial, read-only).

Fresh isolated SQLite + synthetic student, no preset memory. Captures real tool
receipts, full recommendation trace (model input / objective extraction / recall /
scoring / final candidates), and per-turn SQLite + advice-state snapshots.
Never overwrites an existing result file.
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

HOST, PORT = "127.0.0.1", 3900
DB = "/tmp/pp_final07d.sqlite"
WS = "73bc9c89cd30bc7a"
STU = "local-" + WS
PLAN = "/tmp/pp_final07d_plan.json"
OUT = "/tmp/pp_final07d_result.json"
LOG = "/tmp/pp_final07d_log.txt"
if os.path.exists(OUT):
    print("REFUSE: result exists, no rerun/overwrite", file=sys.stderr)
    raise SystemExit(2)
plan = json.load(open(PLAN, encoding="utf-8"))
PLAN_SHA = hashlib.sha256(open(PLAN, "rb").read()).hexdigest()
TURNS = plan["turns"]
fp = open(LOG, "w", encoding="utf-8", buffering=1)


def say(*a):
    print(*a, file=fp, flush=True)


def req(method, path, body=None, accept="application/json", version=None):
    h = {"Content-Type": "application/json", "Accept": accept, "x-local-workspace": WS}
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


def workspace():
    return json.loads(req("GET", "/personal-workspace")[1])


def board(sid):
    code, raw = req("GET", f"/sessions/{sid}")
    try:
        return code, json.loads(raw)
    except Exception:
        return code, {"raw": raw[:400]}


TABLES = ["student_memory", "academic_hints", "hint_settings", "session_board",
          "memory_action_receipts", "planner_candidates", "plan_versions",
          "personal_profiles", "chat_turn_state", "chat_sessions",
          "personal_course_records", "formal_action_receipts",
          "personal_pathways", "formal_plan_snapshots"]


def snapshot():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    out = {}
    for t in TABLES:
        try:
            col = "student" if t in {"academic_hints", "hint_settings"} else "student_id"
            out[t] = [dict(r) for r in db.execute(f'SELECT * FROM "{t}" WHERE {col}=?', (STU,))]
        except sqlite3.OperationalError as e:
            out[t] = {"error": str(e)[:120]}
    db.close()
    return out


def brief(s):
    return {t: len(v) if isinstance(v, list) else v for t, v in s.items()}


def advice_states(snap):
    out = {}
    for row in snap.get("chat_turn_state", []):
        if not isinstance(row, dict):
            continue
        try:
            st = json.loads(row.get("state_json") or "{}")
        except Exception:
            st = {}
        out[row.get("session_id")] = {k: v for k, v in st.items() if k.startswith("advice.")}
    return out


def advice_delta(before, after):
    keys = sorted(set(before) | set(after))
    return {k: (before.get(k), after.get(k)) for k in keys if before.get(k) != after.get(k)}


def stream_turn(sid, version, message):
    body = json.dumps({"session_id": sid, "message": message}, ensure_ascii=False).encode()
    h = {"Content-Type": "application/json", "Accept": "application/x-ndjson",
         "X-State-Version": str(version), "x-local-workspace": WS}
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


say("=== FINAL-07D 6 轮真实验收 ===", "plan_sha", PLAN_SHA, "ws", WS, "db", DB, "turns", len(TURNS))
out = dict(plan_sha256=PLAN_SHA, workspace=WS, db=DB, turns=[], results=[], preset=[], sessions={})

# 正式产品入口开启自动学业记忆（单独记录，不计入 6 轮）
w = workspace()
body = dict(enabled=True, revision=(w.get("memory") or {}).get("revision", 0),
            curriculum=w["curriculum"], state_version=w["state_version"])
code, raw = req("PUT", "/personal-workspace/memory", body, version=w["state_version"])
out["preset"].append(dict(id="PRESET-MEMORY", code=code, raw=raw[:400], workspace_before=w))
say("MEMORY ON", code, raw[:300])
say("after preset", json.dumps(brief(snapshot()), ensure_ascii=False))

sessions = {}
for turn in TURNS:
    if turn["session"] not in sessions:
        code, raw = req("POST", "/sessions", {})
        sessions[turn["session"]] = json.loads(raw).get("session_id")
        say("new session", turn["session"], code, sessions[turn["session"]])
out["sessions"] = dict(sessions)

for turn in TURNS:
    tid = turn["id"]
    sid = sessions[turn["session"]]
    w = workspace()
    pre = snapshot()
    cb, pre_board = board(sid)
    status, events, timing = stream_turn(sid, w["state_version"], turn["message"])
    fin = next((e for e in reversed(events) if "result" in e), {})
    res, cards = fin.get("result") or {}, fin.get("cards") or {}
    tr = cards.get("recommendationTrace") or {}
    metrics = cards.get("metrics") or {}
    calls = next((e["model_calls"] for e in events if "model_calls" in e), 0)
    failures = [e.get("failure") for e in events if "failure" in e]
    post = snapshot()
    ca, post_board = board(sid)
    answer = res.get("message") or ""
    rec = dict(id=tid, kind=turn["kind"], message=turn["message"], expect=turn["expect"],
               session=turn["session"], session_id=sid, http=status, **timing,
               model_calls=calls, tokens=metrics.get("tokens", 0), model_ms=metrics.get("model_ms", 0),
               stages=metrics.get("stages"), request_id=res.get("request_id"),
               result={k: res.get(k) for k in ("status", "source", "coverage", "error")},
               intent={k: (res.get("intent") or {}).get(k) for k in ("intent_type", "business_action", "state_delta")},
               trace=tr, tools=cards.get("tools"), sources=cards.get("sources"), basis=cards.get("basis"),
               cards={k: cards.get(k) for k in ("recommend_courses", "planning", "audit", "search_courses")
                      if cards.get(k) is not None},
               board_before={k: pre_board.get(k) for k in ("state_version", "memories", "memory_authorization")},
               board_after={k: post_board.get(k) for k in ("state_version", "memories", "memory_authorization")},
               failures=failures, parse_errors=[e for e in events if "__parse_error" in e],
               error_class=err_class(status, events, res),
               pre=brief(pre), post=brief(post),
               pre_full={k: pre[k] for k in ("student_memory", "academic_hints", "hint_settings",
                                            "planner_candidates", "personal_pathways",
                                            "formal_plan_snapshots", "personal_profiles")},
               post_full={k: post[k] for k in ("student_memory", "academic_hints", "hint_settings",
                                             "planner_candidates", "personal_pathways",
                                             "formal_plan_snapshots", "personal_profiles")},
               advice_before=advice_states(pre), advice_after=advice_states(post),
               advice_delta=advice_delta(advice_states(pre).get(sid, {}), advice_states(post).get(sid, {})),
               answer=answer)
    out["results"].append(rec)
    say("\n=====", tid, turn["kind"], "http", status, "elapsed", timing["elapsed"],
        "calls", calls, "tokens", rec["tokens"], "build", tr.get("build"), "err", rec["error_class"], "=====")
    say("USER:", turn["message"])
    say("ANSWER:", answer[:1800].replace("\n", " | "))
    say("TRACE:", json.dumps({k: tr.get(k) for k in ("task", "deliverable", "decision", "decisionBasis",
        "targetScope", "goalSource", "operation", "publication", "execution", "extraction", "matching")},
        ensure_ascii=False)[:1800])
    say("TOOLS:", json.dumps(rec["tools"], ensure_ascii=False))
    say("CARDS:", json.dumps(rec["cards"], ensure_ascii=False)[:3000])
    say("STATE Δ:", {k: (rec["pre"][k], rec["post"][k]) for k in rec["pre"] if rec["pre"][k] != rec["post"][k]})
    say("ADVICE Δ:", json.dumps(rec["advice_delta"], ensure_ascii=False)[:2200])
    say("DB academic_hints:", json.dumps(rec["post_full"]["academic_hints"], ensure_ascii=False)[:900])
    say("DB student_memory:", json.dumps(rec["post_full"]["student_memory"], ensure_ascii=False)[:600])
    if failures:
        say("FAILURE:", json.dumps(failures, ensure_ascii=False)[:500])

out["turns"] = [dict(id=t["id"], kind=t["kind"], message=t["message"], session=t["session"]) for t in TURNS]
out["final_db"] = snapshot()
out["final_workspace"] = workspace()
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
say("\n=== DONE ===", "total tokens", sum(r["tokens"] for r in out["results"]),
    "total calls", sum(r["model_calls"] for r in out["results"]))
fp.close()
print(json.dumps(dict(out=OUT, plan_sha=PLAN_SHA,
                      tokens=sum(r["tokens"] for r in out["results"]),
                      calls=sum(r["model_calls"] for r in out["results"])), ensure_ascii=False))

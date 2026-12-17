"""FINAL-06 冻结候选版本真实产品综合验收 runner.

冻结方案 /tmp/pp_final06_plan.json（运行前后不可修改）；一次性串行执行 24 轮真实
qwen-plus / native 请求。只采集证据：不修改产品代码、不修改方案、不覆盖结果文件。
授权操作（正式记忆提案确认）与预置操作单独记录，不计入 24 轮。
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

HOST, PORT = "127.0.0.1", 3600
PLAN = "/tmp/pp_final06_plan.json"
OUT = "/tmp/pp_final06_result.json"
LOG = "/tmp/pp_final06_log.txt"
DB = "/tmp/pp_final06.sqlite"
if os.path.exists(OUT):
    print("REFUSE: result file already exists; no rerun/overwrite", file=sys.stderr)
    raise SystemExit(2)
plan = json.load(open(PLAN, encoding="utf-8"))
PLAN_SHA = hashlib.sha256(open(PLAN, "rb").read()).hexdigest()
fp = open(LOG, "w", encoding="utf-8", buffering=1)


def say(*a):
    print(*a, file=fp, flush=True)


def req(method, path, body=None, ws=None, accept="application/json", version=None):
    h = {"Content-Type": "application/json", "Accept": accept}
    if version is not None:
        h["X-State-Version"] = str(version)
    if ws is not None:
        h["x-local-workspace"] = ws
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
    return json.loads(req("GET", "/personal-workspace", None, ws)[1])


def set_memory(ws, enabled):
    w = workspace(ws)
    m = w.get("memory") or {}
    body = {"enabled": enabled, "revision": m.get("revision", 0),
            "curriculum": w["curriculum"], "state_version": w["state_version"]}
    return req("PUT", "/personal-workspace/memory", body, ws, version=w["state_version"])


def add_records(ws, records):
    out = []
    for rec in records:
        w = workspace(ws)
        body = {"curriculum": w["curriculum"], "state_version": w["state_version"],
                "records": [{"code": rec["code"], "status": rec["status"]}]}
        out.append(req("POST", "/personal-workspace/records", body, ws, version=w["state_version"]))
    return out


TABLES = [("plan_versions", "student_id"), ("planner_candidates", "student_id"),
          ("student_memory", "student_id"), ("personal_plan_drafts", "student_id"),
          ("personal_pathways", "student_id"), ("academic_hints", "student"),
          ("hint_settings", "student"), ("session_board", "student_id"),
          ("formal_action_receipts", "student_id"), ("personal_course_records", "student_id"),
          ("personal_profiles", "student_id"), ("memory_action_receipts", "student_id"),
          ("record_declarations", "student_id"), ("chat_sessions", "student_id"),
          ("chat_turn_state", "student_id")]


def snapshot(ws):
    stu = "local-" + ws if ws else "workflow-demo"
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    out = {}
    for t, col in TABLES:
        try:
            out[t] = [dict(r) for r in db.execute(f'SELECT * FROM "{t}" WHERE {col}=?', (stu,))]
        except sqlite3.OperationalError:
            out[t] = []
    db.close()
    return out


def brief(s):
    return {t: len(v) for t, v in s.items()}


def stream_turn(sid, ws, version, message):
    body = json.dumps({"session_id": sid, "message": message}, ensure_ascii=False).encode()
    h = {"Content-Type": "application/json", "Accept": "application/x-ndjson",
         "X-State-Version": str(version), "x-local-workspace": ws}
    conn = http.client.HTTPConnection(HOST, PORT, timeout=300)
    t0 = time.time()
    conn.request("POST", "/api/chat/turn", body=body, headers=h)
    resp = conn.getresponse()
    events, parsed, t_first, t_text = [], [], None, None
    for line in resp:
        if not line.strip():
            continue
        now = time.time()
        try:
            ev = json.loads(line.decode())
        except Exception as e:
            ev = {"__parse_error": str(e)}
        parsed.append(ev)
        if t_first is None:
            t_first = now
        if "text" in ev and t_text is None:
            t_text = now
        events.append(ev)
    full = round(time.time() - t0, 3)
    conn.close()
    return resp.status, events, {
        "first_event_ms": round((t_first - t0) * 1000) if t_first else None,
        "first_text_ms": round((t_text - t0) * 1000) if t_text else None,
        "full_ms": round(full * 1000), "elapsed": round(full, 2)}


def error_class(status, events, res):
    fail = [e.get("failure") for e in events if "failure" in e]
    codes = " ".join(str((f or {}).get("code") or (f or {}).get("message") or "") for f in fail)
    err = (res.get("error") or {})
    text = codes + " " + str(err.get("code") or "") + " " + str(err.get("message") or "")
    if status == 504 or "GATEWAY_TIMEOUT" in text or "504" in text:
        return "http_504_gateway_timeout"
    if status == 502 or "UPSTREAM_SCHEMA_INVALID" in text or "502" in text:
        return "http_502_upstream"
    if status != 200:
        return f"http_{status}"
    if fail:
        if "E-TURN-BUDGET" in text or "时间预算" in text or "超时" in text:
            return "local_processing_timeout"
        if any(k in text for k in ("SCHEMA_INVALID", "INVALID_JSON", "UNKNOWN_FIELD", "PARSE_FAILED", "REPAIR_FAILED")):
            return "protocol_validation"
        if any(k in text for k in ("EVIDENCE", "GROUNDED", "证据")):
            return "evidence_validation"
        return "model_or_other_failure"
    return "none"


def evidence_pack(res, cards, trace, events):
    """真实工具回执 + 参数 + 结果（不依赖 trace.task 或工具名字符串）。"""
    tools = [x for x in (cards.get("tools") or []) if isinstance(x, str)]
    executed = [x.split(":")[0].strip() for x in tools if x.endswith(": ok")]
    data = {t: cards.get(t) for t in ("recommend_courses", "credit_audit", "search_rules",
            "search_courses", "course_details", "academic_risk", "academic_pathway",
            "search_policies", "plan_semester", "simulate_plan") if t in cards}
    return {
        "tools": tools,
        "executed_ok": executed,
        "tool_results": data,
        "trace": {k: trace.get(k) for k in ("task", "deliverable", "decision", "decisionBasis",
                  "executed", "required", "reason", "publication", "status", "candidates",
                  "returned", "repaired", "targetScope", "build", "protocol")},
        "basis": cards.get("basis"),
        "goal_courses": cards.get("goal_courses"),
        "plan_courses": [c.get("code") or c.get("name") for c in (cards.get("planCourses") or [])],
        "sources": cards.get("sources"),
        "metrics": cards.get("metrics"),
        "progress_stages": [e.get("stage") for e in events if "stage" in e],
        "answer_card": (cards.get("answer") or "")[:600],
    }


authorizations, postchecks, results, sessions = [], [], [], {}
say("=== FINAL-06 综合验收 ===", "plan_sha", PLAN_SHA, "candidate", plan["meta"]["candidate_sha"],
    "db", DB, "turns", len(plan["turns"]))
by_ws = {s["workspace"]: s for s in plan["students"]}

# ---- 预置：正式产品入口（单独记录，不计入 24 轮） ----
for s in plan["students"]:
    ws = s["workspace"]
    if s.get("memory_enabled"):
        code, raw = set_memory(ws, True)
        authorizations.append({"id": "PRESET-MEMORY-" + s["id"], "code": code, "raw": raw[:300]})
        say("MEMORY ON", s["id"], code, raw[:180])
    for rec in s.get("preseeded_records") or []:
        code, raw = add_records(ws, [rec])[-1]
        authorizations.append({"id": "PRESET-RECORD-" + s["id"] + "-" + rec["code"], "code": code, "raw": raw[:300]})
        say("PRESEED", s["id"], rec, code, raw[:160])


def do_auth(after_id, kind, ws, sid):
    code, raw = req("GET", f"/sessions/{sid}", None, ws)
    try:
        tok = (json.loads(raw).get("memory_authorization") or {}).get("token")
    except Exception:
        tok = None
    rec = {"id": "AUTH-" + after_id, "after": after_id, "kind": kind, "session_read": code,
           "token_present": bool(tok), "sid": sid}
    if tok:
        w = workspace(ws)
        c2, r2 = req("POST", "/chat/turn", {"session_id": sid, "message": "确认 " + tok},
                     ws, "application/x-ndjson", w["state_version"])
        rec.update(auth_http=c2, auth_raw=r2[:600])
        say("AUTH", after_id, "token present, http", c2, r2[:250].replace("\n", " | "))
    else:
        rec["auth_http"] = None
        say("AUTH", after_id, "no authorization token in board", raw[:250])
    authorizations.append(rec)
    return rec


for turn in plan["turns"]:
    s = by_ws[next(st["workspace"] for st in plan["students"] if st["id"] == turn["student"])]
    ws = s["workspace"]
    key = (turn["student"], turn["session"])
    if key not in sessions:
        code, raw = req("POST", "/sessions", {}, ws)
        sid = json.loads(raw)["session_id"]
        sessions[key] = sid
        say("NEW SESSION", key, sid, code)
    sid = sessions[key]
    w = workspace(ws)
    pre = snapshot(ws)
    status_code, events, timing = stream_turn(sid, ws, w["state_version"], turn["message"])
    fin = next((e for e in reversed(events) if "result" in e), {})
    res = fin.get("result") or {}
    cards = fin.get("cards") or {}
    trace = cards.get("recommendationTrace") or {}
    metrics = cards.get("metrics") or {}
    calls = next((e["model_calls"] for e in events if "model_calls" in e), 0)
    failures = [e.get("failure") for e in events if "failure" in e]
    parse_errors = [e for e in events if "__parse_error" in e]
    post = snapshot(ws)
    pack = evidence_pack(res, cards, trace, events)
    rec = {
        "id": turn["id"], "student": turn["student"], "session": turn["session"],
        "session_id": sid, "workspace": ws, "kind": turn["kind"], "message": turn["message"],
        "expect": turn["expect"], "criteria": turn["criteria"],
        "required_tools": turn["required_tools"], "forbidden_tools": turn["forbidden_tools"],
        "expected_state": turn["expected_state"], "applicable_checks": turn["applicable_checks"],
        "rubric": turn["rubric"],
        "request_id": res.get("request_id"), "http": status_code, **timing,
        "model_calls": calls, "tokens": metrics.get("tokens", 0),
        "model_ms": metrics.get("model_ms", 0), "stages": metrics.get("stages"),
        "result": {k: res.get(k) for k in ("status", "source", "coverage", "message", "error", "curriculum")},
        "planning": res.get("planning") or {}, "audit": res.get("audit") or {},
        "cards": {k: cards.get(k) for k in ("request", "recommendationTrace", "tools", "sources",
                 "basis", "answer", "metrics", "recommend_courses", "credit_audit", "search_rules",
                 "search_courses", "course_details", "academic_risk", "academic_pathway",
                 "search_policies", "planCourses", "goal_courses", "saved_pathway")},
        "trace": trace, "build": trace.get("build"),
        "failures": failures, "parse_errors": parse_errors,
        "error_class": error_class(status_code, events, res),
        "pre": brief(pre), "post": brief(post),
        "pre_full": {t: pre[t] for t in ("plan_versions", "planner_candidates", "student_memory",
                    "academic_hints", "formal_action_receipts", "personal_course_records",
                    "personal_profiles", "memory_action_receipts", "hint_settings")},
        "post_full": {t: post[t] for t in ("plan_versions", "planner_candidates", "student_memory",
                    "academic_hints", "formal_action_receipts", "personal_course_records",
                    "personal_profiles", "memory_action_receipts", "hint_settings")},
        "evidence": pack,
        "answer": res.get("message") or "",
    }
    results.append(rec)
    say("\n=====", turn["id"], turn["kind"], "http", status_code, "elapsed", timing["elapsed"],
        "first_text", timing["first_text_ms"], "calls", calls, "tokens", rec["tokens"],
        "model_ms", rec["model_ms"], "build", rec["build"], "err", rec["error_class"], "=====")
    say("USER:", turn["message"])
    say("EXPECT:", turn["expect"])
    say("RESULT:", json.dumps(rec["result"], ensure_ascii=False)[:350])
    say("ANSWER:", (rec["answer"] or "")[:1600].replace("\n", " | "))
    say("TOOLS:", pack["tools"], "EXECUTED:", pack["executed_ok"])
    say("TRACE:", json.dumps(pack["trace"], ensure_ascii=False)[:900])
    say("BASIS:", json.dumps(pack["basis"], ensure_ascii=False)[:600])
    say("SOURCES:", json.dumps(pack["sources"], ensure_ascii=False)[:500])
    pl = rec["planning"]
    if pl:
        say("PLANNING:", json.dumps({k: pl.get(k) for k in ("planning_status", "is_simulated",
            "truncated", "infeasibility", "credit_bounds_is_hard", "plan_basis", "scenario_diff")},
            ensure_ascii=False)[:900])
        say("CANDIDATES:", json.dumps([{k: c.get(k) for k in ("label", "total_credits", "course_codes", "valid")}
            for c in (pl.get("plan_candidates") or [])], ensure_ascii=False)[:900])
    if rec["audit"]:
        say("AUDIT:", json.dumps(rec["audit"], ensure_ascii=False)[:700])
    if failures:
        say("FAILURE:", json.dumps(failures, ensure_ascii=False)[:600])
    say("STATE:", json.dumps({"pre": rec["pre"], "post": rec["post"]}, ensure_ascii=False))
    say("STAGES:", json.dumps(pack["progress_stages"], ensure_ascii=False)[:400])
    # 授权操作：单独记录，不占用 24 轮编号
    if turn["id"] == "S4-T2":
        do_auth("S4-T2", "memory_authorization", ws, sid)
    if turn["id"] == "S4-T6":
        do_auth("S4-T6", "memory_deletion_authorization", ws, sid)

# 删除授权后的新会话验证（单独记录，不计入 24 轮）
pc_ws = plan["students"][3]["workspace"]
code, raw = req("POST", "/sessions", {}, pc_ws)
pc_sid = json.loads(raw)["session_id"]
w = workspace(pc_ws)
msg = "我在新会话里，只按你目前真实掌握的目标给一句选课建议，简短些。"
status_code, events, timing = stream_turn(pc_sid, pc_ws, w["state_version"], msg)
fin = next((e for e in reversed(events) if "result" in e), {})
res = fin.get("result") or {}
cards = fin.get("cards") or {}
metrics = cards.get("metrics") or {}
pc = {"id": "PC-S4", "session_id": pc_sid, "message": msg, "http": status_code,
      "elapsed": timing["elapsed"], "model_calls": next((e["model_calls"] for e in events if "model_calls" in e), 0),
      "tokens": metrics.get("tokens", 0), "answer": res.get("message") or "",
      "tools": cards.get("tools"), "error_class": error_class(status_code, events, res),
      "build": (cards.get("recommendationTrace") or {}).get("build")}
postchecks.append(pc)
say("\n=== POSTCHECK PC-S4 ===", json.dumps(pc, ensure_ascii=False)[:1200])

with open(OUT, "w", encoding="utf-8") as f:
    json.dump({"plan": PLAN, "plan_sha256": PLAN_SHA, "candidate_sha": plan["meta"]["candidate_sha"],
               "db": DB, "protocol": "native", "provider": "qwen-plus",
               "sessions": {f"{k[0]}-{k[1]}": v for k, v in sessions.items()},
               "authorizations": authorizations, "postchecks": postchecks,
               "results": results}, f, ensure_ascii=False, indent=1)
say("\n=== DONE ===", "turns", len(results), "calls", sum(r["model_calls"] for r in results),
    "tokens", sum(r["tokens"] for r in results), "elapsed", round(sum(r["elapsed"] for r in results), 1),
    "http_errors", sum(1 for r in results if r["http"] != 200),
    "failures", sum(len(r["failures"]) for r in results))
fp.close()
print("DONE", len(results), "turns ->", OUT, "tokens", sum(r["tokens"] for r in results))

"""FINAL-06 冻结方案机械判分：只读结果文件，不修改标准、不重跑。

工具项一律依据真实工具回执 + 参数 + 有效业务结果；禁止仅匹配 trace.task 或工具名字符串。
"""
import json
import re
import sys

RES = "/tmp/pp_final06_result.json"
PLAN = "/tmp/pp_final06_plan.json"
OUT = "/tmp/pp_final06_score.json"
data = json.load(open(RES, encoding="utf-8"))
plan = json.load(open(PLAN, encoding="utf-8"))
results = data["results"]
by_id = {t["id"]: t for t in plan["turns"]}


def has_result(tool, r):
    """有效业务结果：结果载荷/候选/回执内容非空，而非工具名字符串。"""
    cards = r.get("cards") or {}
    res = r.get("result") or {}
    ev = r.get("evidence") or {}
    if tool == "recommend_courses":
        return bool((cards.get("recommend_courses") or {}).get("recommendations"))
    if tool == "credit_audit":
        return bool(r.get("audit") or cards.get("credit_audit"))
    if tool in ("plan_semester", "simulate_plan"):
        pl = r.get("planning") or {}
        return bool(pl.get("plan_candidates") or pl.get("infeasibility") or pl.get("scenario_diff"))
    if tool in ("search_rules", "search_courses", "course_details", "search_policies",
                "academic_risk", "academic_pathway", "student_records"):
        return bool((ev.get("tool_results") or {}).get(tool)) or bool(cards.get("sources"))
    return True


def receipt(tool, r):
    ev = r.get("evidence") or {}
    return tool in (ev.get("executed_ok") or []) and has_result(tool, r)


def check(rule, r):
    t = rule["type"]
    msg = r["result"].get("message") or ""
    res = r.get("result") or {}
    cards = r.get("cards") or {}
    ev = r.get("evidence") or {}
    if t == "source":
        return res.get("source") == rule["eq"]
    if t == "no_failure":
        return (r["http"] == 200 and not r["failures"] and not r["parse_errors"]
                and res.get("status") == "ok")
    if t == "msg_regex":
        return any(re.search(p, msg) for p in rule["any"])
    if t == "msg_not_regex":
        return not any(re.search(p, msg) for p in rule["any"])
    if t == "tool_receipt":
        return any(receipt(x, r) for x in rule["of"])
    if t == "tool_none_receipt":
        return not any(x in (ev.get("executed_ok") or []) for x in rule["of"])
    if t == "build_eq":
        return r["build"] == rule["eq"]
    if t == "state_table_unchanged":
        return all(json.dumps(r["pre_full"].get(tb, []), ensure_ascii=False, sort_keys=True) ==
                   json.dumps(r["post_full"].get(tb, []), ensure_ascii=False, sort_keys=True)
                   for tb in rule["tables"] if tb in r["pre_full"])
    if t == "coverage_in":
        return res.get("coverage") in rule["of"]
    if t == "planning_status_in":
        return (r.get("planning") or {}).get("planning_status") in rule["of"]
    if t == "planning_field":
        val = (r.get("planning") or {}).get(rule["field"])
        return val == rule["value"] if rule["op"] == "eq" else val is not None
    if t == "hint_active_min":
        rows = [x for x in (r["post_full"].get("academic_hints") or [])
                if x.get("status") == "active" and (x.get("value") or "").strip()]
        return len(rows) >= rule["min"]
    if t == "memory_consumed":
        rec = cards.get("recommend_courses") or {}
        blob = json.dumps({k: rec.get(k) for k in ("goal", "stated_background", "profile_notes",
                          "previous_request", "recommendations")}, ensure_ascii=False)
        tr = r.get("trace") or {}
        hints = [x for x in (r["pre_full"].get("academic_hints") or [])
                 if x.get("status") == "active" and x.get("value")]
        hit = any((h.get("value") or "")[:4] in blob for h in hints) if hints else False
        return bool(hit or tr.get("goalSource") in ("session", "memory") or cards.get("saved_pathway"))
    raise ValueError("unknown rule " + t)


rows = []
for r in results:
    cs = [(c["type"], json.dumps(c, ensure_ascii=False)[:130], check(c, r)) for c in r["criteria"]]
    rows.append({"id": r["id"], "student": r["student"], "kind": r["kind"],
                 "auto_pass": all(x[2] for x in cs), "criteria": cs,
                 "elapsed": r["elapsed"], "first_text_ms": r.get("first_text_ms"),
                 "tokens": r["tokens"], "calls": r["model_calls"], "http": r["http"],
                 "error_class": r["error_class"], "failures": len(r["failures"]),
                 "source": r["result"].get("source"), "coverage": r["result"].get("coverage"),
                 "tools": (r.get("evidence") or {}).get("tools"),
                 "executed": (r.get("evidence") or {}).get("executed_ok"),
                 "trace": {k: r["trace"].get(k) for k in ("task", "deliverable", "decision",
                          "executed", "targetScope", "goalSource")},
                 "planning_status": (r.get("planning") or {}).get("planning_status"),
                 "candidates": len((r.get("planning") or {}).get("plan_candidates") or []),
                 "message_len": len(r["result"].get("message") or ""),
                 "build": r["build"]})

print("=== FINAL-06 冻结方案机械判分（第一次运行结果）===")
for x in rows:
    bad = [c for c in x["criteria"] if not c[2]]
    print(f'{x["id"]}: {"PASS" if x["auto_pass"] else "FAIL"} | {x["elapsed"]}s | {x["calls"]}calls | '
          f'{x["tokens"]}tok | {x["error_class"]} | cand={x["candidates"]} | tools={x["tools"]}')
    if bad:
        print("   未通过:", [(c[0], c[1]) for c in bad])
n = len(rows)
auto_pass = sum(x["auto_pass"] for x in rows)
print("\n=== 汇总 ===")
print("机械严格通过:", auto_pass, "/", n)
print("总调用", sum(x["calls"] for x in rows), "总 Token", sum(x["tokens"] for x in rows),
      "平均耗时", round(sum(x["elapsed"] for x in rows)/n, 2),
      "HTTP 非 200", sum(1 for x in rows if x["http"] != 200),
      "failure 事件", sum(x["failures"] for x in rows),
      "504", sum(1 for x in rows if x["error_class"] == "http_504_gateway_timeout"),
      "502", sum(1 for x in rows if x["error_class"] == "http_502_upstream"))
by_stu = {}
for x in rows:
    by_stu.setdefault(x["student"], []).append(x)
for k, v in by_stu.items():
    print(k, "pass", sum(y["auto_pass"] for y in v), "/", len(v),
          "tokens", sum(y["tokens"] for y in v), "avg", round(sum(y["elapsed"] for y in v)/len(v), 2))
json.dump({"plan_sha256": data["plan_sha256"], "candidate_sha": data["candidate_sha"],
           "rows": rows, "summary": {"turns": n, "pass": auto_pass,
           "calls": sum(x["calls"] for x in rows), "tokens": sum(x["tokens"] for x in rows),
           "elapsed": round(sum(x["elapsed"] for x in rows), 2),
           "http_errors": sum(1 for x in rows if x["http"] != 200),
           "failures": sum(x["failures"] for x in rows)}},
          open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("->", OUT)

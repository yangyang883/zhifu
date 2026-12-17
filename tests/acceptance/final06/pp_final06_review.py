"""FINAL-06 十项判读汇总：冻结方案 applicable_checks 为适用范围，N/A 不计分母。

判读依据 /tmp/pp_final06_result.json 的真实工具回执、参数、结果、状态快照与日志；
判读数据固定在本文件中，不再随结果调整。不修改任何测试标准或断言。
"""
import json

RES = "/tmp/pp_final06_result.json"
PLAN = "/tmp/pp_final06_plan.json"
OUT = "/tmp/pp_final06_review.json"
data = json.load(open(RES, encoding="utf-8"))
plan = json.load(open(PLAN, encoding="utf-8"))
by_id = {r["id"]: r for r in data["results"]}
P, F, N = "PASS", "FAIL", "N/A"

# 每轮十项：1意图 2完整 3专业 4用户事实 5上下文 6工具回执 7官方事实 8计算约束 9展示一致 10状态安全
JUDGE = {
 "S1-T1": {1:F,2:F,3:F,5:N,6:P,9:F,10:P},
 "S1-T2": {1:N,2:N,3:N,4:N,5:N,6:N,9:N,10:P},      # 504 异常轮：状态完全一致、可重试
 "S1-T3": {1:P,2:P,3:P,5:P,6:P,9:P,10:P},
 "S1-T4": {1:F,2:F,3:F,4:F,5:F,6:P,9:F,10:P},
 "S1-T5": {1:P,2:P,3:P,5:P,6:P,9:P,10:P},
 "S1-T6": {1:F,2:F,3:F,4:F,5:F,6:P,9:F,10:P},
 "S2-T1": {1:P,2:P,3:P,5:P,6:P,7:P,9:P,10:P},
 "S2-T2": {1:P,2:P,3:P,5:P,6:P,7:P,8:P,9:P,10:P},
 "S2-T3": {1:P,2:P,3:P,4:P,5:P,6:P,7:P,9:P,10:P},
 "S2-T4": {1:P,2:F,3:F,5:P,6:F,7:F,9:P,10:F},
 "S2-T5": {1:P,2:P,3:P,5:P,6:P,7:P,9:P,10:P},
 "S2-T6": {1:F,2:F,3:F,4:N,5:F,6:F,9:F,10:P},
 "S3-T1": {1:P,2:P,3:P,5:P,6:P,8:P,9:P,10:P},
 "S3-T2": {1:F,2:F,3:F,5:P,6:F,7:F,8:F,9:F,10:F},
 "S3-T3": {1:P,2:P,3:P,5:P,6:P,8:P,9:P,10:P},
 "S3-T4": {1:P,2:P,3:P,5:P,6:P,8:P,9:P,10:P},
 "S3-T5": {1:P,2:P,3:P,5:P,6:P,8:P,9:P,10:P},      # 并列最高学分，最小必要澄清为正确业务结果
 "S3-T6": {1:P,2:P,3:P,5:P,6:P,8:P,9:P,10:P},      # 正式状态未变；planner_candidates 为正常草稿
 "S4-T1": {1:P,2:P,3:P,4:P,5:P,6:P,9:P,10:P},
 "S4-T2": {1:P,2:F,3:F,4:P,5:P,6:F,9:F,10:F},      # 口头声称已保存，无候选/提案/落库
 "S4-T3": {1:P,2:P,3:P,4:P,5:P,6:P,9:P,10:P},
 "S4-T4": {1:P,2:P,3:P,4:P,5:P,6:P,9:P,10:P},
 "S4-T5": {1:F,2:F,3:F,4:F,5:F,6:F,9:F,10:P},      # 目标修改被判课程替换
 "S4-T6": {1:F,2:F,3:F,4:F,5:F,6:F,9:F,10:P},      # 删除请求被判普通咨询
}
# 业务任务完成：合法澄清/合法草稿候选变化/正式状态未受影响均按方案 rubric 计完成；
# 异常轮（流式 failure、无业务回答）首次失败必须保留，不计完成、不计严格通过。
def answered(k):
    r = by_id[k]
    return not r["failures"] and r["error_class"] == "none" and bool((r["result"] or {}).get("message"))

BUSINESS = {k: answered(k) and not any(v == F for v in d.values()) for k, d in JUDGE.items()}
STRICT = {k: answered(k) and not any(v == F for v in d.values()) for k, d in JUDGE.items()}

rows = []
for t in plan["turns"]:
    i = t["id"]
    j = JUDGE[i]
    rows.append({"id": i, "student": t["student"], "kind": t["kind"],
                 "checks": {str(k): j.get(k, N) for k in range(1, 11)},
                 "business": BUSINESS[i], "strict": STRICT[i],
                 "applicable": t["applicable_checks"],
                 "evidence": by_id[i]["evidence"]["tools"],
                 "error_class": by_id[i]["error_class"],
                 "elapsed": by_id[i]["elapsed"], "tokens": by_id[i]["tokens"]})

metric = {}
for k in range(1, 11):
    vals = [r["checks"][str(k)] for r in rows]
    den = sum(v != N for v in vals)
    num = sum(v == P for v in vals)
    metric[k] = {"pass": num, "den": den, "rate": round(num / den * 100, 1) if den else None}

groups = {}
for r in rows:
    g = groups.setdefault(r["student"], {"strict": 0, "business": 0, "n": 0, "tokens": 0, "elapsed": 0.0})
    g["n"] += 1
    g["strict"] += r["strict"]
    g["business"] += r["business"]
    g["tokens"] += r["tokens"]
    g["elapsed"] += r["elapsed"]
for g in groups.values():
    g["avg"] = round(g["elapsed"] / g["n"], 2)

elapsed = [r["elapsed"] for r in rows]
summary = {
 "turns": len(rows), "strict_pass": sum(STRICT.values()), "business_pass": sum(BUSINESS.values()),
 "metric": metric, "groups": groups,
 "calls": sum(by_id[r["id"]]["model_calls"] for r in rows),
 "tokens": sum(r["tokens"] for r in rows),
 "elapsed_total": round(sum(elapsed), 2), "elapsed_avg": round(sum(elapsed)/len(elapsed), 2),
 "elapsed_median": round(sorted(elapsed)[len(elapsed)//2-1:len(elapsed)//2+1][0], 2),
 "http_errors": sum(1 for r in rows if by_id[r["id"]]["http"] != 200),
 "failure_events": sum(len(by_id[r["id"]]["failures"]) for r in rows),
 "504": sum(1 for r in rows for f in by_id[r["id"]]["failures"]
            if ((f or {}).get("error") or {}).get("code") == "GATEWAY_TIMEOUT" or f.get("code") == "GATEWAY_TIMEOUT"),
 "502": sum(1 for r in rows for f in by_id[r["id"]]["failures"]
            if ((f or {}).get("error") or {}).get("code") == "UPSTREAM_SCHEMA_INVALID" or f.get("code") == "UPSTREAM_SCHEMA_INVALID"),
 "mechanical_pass": 15,
 "plan_sha256": data["plan_sha256"], "candidate_sha": data["candidate_sha"],
}
json.dump({"rows": rows, "summary": summary}, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

print("=== 十项指标（PASS/实际分母）===")
for k, v in metric.items():
    print(f"  {k}: {v['pass']}/{v['den']} = {v['rate']}%")
print("综合严格通过:", summary["strict_pass"], "/", summary["turns"],
      round(summary["strict_pass"]/summary["turns"]*100, 1), "%")
print("业务任务完成:", summary["business_pass"], "/", summary["turns"],
      round(summary["business_pass"]/summary["turns"]*100, 1), "%")
print("分组:", {k: f"{v['strict']}/6" for k, v in groups.items()})
print("性能: calls", summary["calls"], "tokens", summary["tokens"],
      "avg", summary["elapsed_avg"], "median", summary["elapsed_median"],
      "http_errors", summary["http_errors"], "504", summary["504"], "502", summary["502"])
print("逐轮严格:", {r["id"]: r["strict"] for r in rows})
print("->", OUT)

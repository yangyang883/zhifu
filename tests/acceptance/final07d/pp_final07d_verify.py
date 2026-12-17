"""FINAL-07D: verify the 6-turn acceptance against business state, not prose."""
import json

PLAN = "/tmp/pp_final07d_plan.json"
RESULT = "/tmp/pp_final07d_result.json"
OUT = "/tmp/pp_final07d_verify.json"

plan = json.load(open(PLAN, encoding="utf-8"))
r = json.load(open(RESULT, encoding="utf-8"))
R = {t["id"]: t for t in r["results"]}
checks = []


def check(name, ok, detail):
    checks.append(dict(name=name, ok=bool(ok), detail=detail))


def codes(turn):
    rc = (turn["cards"] or {}).get("recommend_courses") or {}
    return [x["course"]["code"] for x in (rc.get("recommendations") or [])]


def advice(turn, key, session=None):
    sid = session or turn["session_id"]
    return (turn["advice_after"].get(sid) or {}).get(key)


def hints(turn):
    return {h["kind"]: (h["value"], h["status"]) for h in turn["post_full"]["academic_hints"]}


FORMAL_KEYS = ("advice.last_recommendation", "advice.skills", "advice.focus", "advice.self_report")
DURABLE = ("student_memory", "planner_candidates", "personal_pathways",
           "formal_plan_snapshots", "personal_profiles")

check("plan_sha_matches", r["plan_sha256"] == __import__("hashlib").sha256(open(PLAN, "rb").read()).hexdigest(),
      r["plan_sha256"])
check("six_turns_all_http_200", len(R) == 6 and all(t["http"] == 200 for t in R.values()),
      {k: (v["http"], v["error_class"]) for k, v in R.items()})
check("no_failure_events", all(not t["failures"] for t in R.values()),
      {k: t["failures"] for k, t in R.items() if t["failures"]})

# 1. real goal enters legal automatic academic memory
h1 = hints(R["D1"])
check("D1_real_goal_in_automatic_memory", len(h1) >= 2 and "数据库系统开发" in h1.get("goal", ("", ""))[0]
      and all(v[1] == "active" for v in h1.values()), h1)
check("D1_no_formal_preference_proposal", R["D1"]["post_full"]["student_memory"] == [],
      len(R["D1"]["post_full"]["student_memory"]))

# 2. real recommendation with real capability extraction, recall and scoring
m2 = (R["D2"]["trace"].get("matching") or {})
check("D2_real_receipt", "recommend_courses: ok" in (R["D2"]["tools"] or [])
      and R["D2"]["trace"]["execution"]["delivered"], R["D2"]["tools"])
check("D2_capability_extraction_and_recall", m2.get("extraction", {}).get("call") == "ok"
      and m2.get("searched", 0) > 0 and m2.get("eligible", 0) > 0 and m2.get("goalSource") == "session",
      {k: m2.get(k) for k in ("searched", "eligible", "program", "shared", "goalSource")})
check("D2_scored_candidates", all(x.get("contributions") for x in
      ((R["D2"]["cards"] or {}).get("recommend_courses") or {}).get("recommendations", [])),
      [(x["course"]["code"], x.get("contributions")) for x in
       ((R["D2"]["cards"] or {}).get("recommend_courses") or {}).get("recommendations", [])])
check("D2_formal_snapshot_scope_actual", (advice(R["D2"], "advice.last_recommendation") or {}).get("scope") == "actual",
      (advice(R["D2"], "advice.last_recommendation") or {}).get("goal"))

# 3. new hypothesis: isolated, real re-extraction, different candidates
d2, d3 = codes(R["D2"]), codes(R["D3"])
m3 = (R["D3"]["trace"].get("matching") or {})
check("D3_hypothetical_scope", R["D3"]["trace"].get("targetScope") == "hypothetical"
      and R["D3"]["trace"].get("goalSource") == "hypothetical",
      {k: R["D3"]["trace"].get(k) for k in ("targetScope", "goalSource", "decision", "operation")})
check("D3_re_extracts_capabilities", m3.get("extraction", {}).get("call") == "ok"
      and m3.get("searched", 0) > 0 and m3.get("goalSource") == "hypothetical",
      {k: m3.get(k) for k in ("searched", "eligible", "goalSource", "unmatched")})
o2 = [o["skill"] for o in (m2.get("objectives") or [])]
o3 = [o["skill"] for o in (m3.get("objectives") or [])]
check("D3_not_old_goal_explanation", bool(o2) and bool(o3) and not (set(o2) & set(o3)),
      dict(actual=o2, hypothetical=o3))
check("D3_candidates_differ_with_shared_basics", d2 != d3 and set(d2) & set(d3) == {"BDT102"},
      dict(actual=d2, hypothetical=d3, shared=sorted(set(d2) & set(d3))))
formal_after_d2 = {k: advice(R["D2"], k) for k in FORMAL_KEYS}
formal_after_d3 = {k: advice(R["D3"], k) for k in FORMAL_KEYS}
check("D3_formal_state_untouched", formal_after_d2 == formal_after_d3,
      {k: formal_after_d2[k] != formal_after_d3[k] for k in FORMAL_KEYS})
check("D3_scenario_snapshot_isolated", (advice(R["D3"], "advice.scenario") or {}).get("snapshot", {}).get("scope")
      == "hypothetical" and (advice(R["D3"], "advice.scenario") or {}).get("goal") == "算法研究",
      (advice(R["D3"], "advice.scenario") or {}).get("goal"))
check("D3_no_durable_writes", all(R["D3"]["pre_full"][t] == R["D3"]["post_full"][t] for t in
      ("academic_hints", "student_memory", "planner_candidates", "personal_pathways",
       "formal_plan_snapshots", "personal_profiles")),
      {t: (len(R["D3"]["pre_full"][t]), len(R["D3"]["post_full"][t])) for t in DURABLE})

# 4. scenario continuation stays inside the hypothetical scope
check("D4_scoped_to_hypothetical", R["D4"]["trace"].get("targetScope") == "hypothetical"
      and R["D4"]["trace"].get("goalSource") == "hypothetical",
      {k: R["D4"]["trace"].get(k) for k in ("targetScope", "goalSource", "decision")})
check("D4_formal_state_untouched", {k: advice(R["D4"], k) for k in FORMAL_KEYS} == formal_after_d2,
      {k: advice(R["D4"], k) != formal_after_d2[k] for k in FORMAL_KEYS})

# 5. exit restores the legal formal object and clears the scenario
check("D5_real_goal_restored", (advice(R["D5"], "advice.last_recommendation") or {}).get("goal")
      == formal_after_d2["advice.last_recommendation"]["goal"],
      (advice(R["D5"], "advice.last_recommendation") or {}).get("goal"))
check("D5_scenario_cleared", advice(R["D5"], "advice.scenario") is None,
      advice(R["D5"], "advice.scenario"))
check("D5_replays_formal_snapshot", codes(R["D5"]) == d2
      and (R["D5"]["trace"].get("matching") or {}).get("strategy") == "原推荐快照复核",
      dict(codes=codes(R["D5"]), strategy=(R["D5"]["trace"].get("matching") or {}).get("strategy")))
check("D5_scope_actual", R["D5"]["trace"].get("targetScope") == "actual"
      and R["D5"]["trace"].get("goalSource") != "hypothetical",
      {k: R["D5"]["trace"].get(k) for k in ("targetScope", "goalSource", "decision")})

# 6. new session consumes legal memory only
check("D6_new_session", R["D6"]["session"] == "check" and R["D6"]["session_id"] != R["D1"]["session_id"],
      dict(check=R["D6"]["session_id"], main=R["D1"]["session_id"]))
check("D6_reads_legal_memory", R["D6"]["trace"].get("goalSource") == "memory"
      and R["D6"]["trace"].get("targetScope") == "actual",
      {k: R["D6"]["trace"].get(k) for k in ("goalSource", "targetScope")})
check("D6_no_scenario_or_hypothesis", advice(R["D6"], "advice.scenario") is None
      and "算法研究" not in R["D6"]["answer"]
      and (advice(R["D6"], "advice.skills") or {}).get("source") == "memory",
      dict(skills=advice(R["D6"], "advice.skills"), answer_has_hypothesis="算法研究" in R["D6"]["answer"]))
check("D6_legal_goal_unchanged", hints(R["D6"]).get("goal") == h1.get("goal")
      and R["D6"]["post_full"]["student_memory"] == [],
      dict(goal=hints(R["D6"]).get("goal"), memories=len(R["D6"]["post_full"]["student_memory"])))
# Every hypothetical turn kept durable state identical to the pre-hypothesis state.
for tid in ("D3", "D4"):
    check(f"{tid}_durable_tables_unchanged",
          all(R[tid]["pre_full"][t] == R[tid]["post_full"][t] for t in
              ("academic_hints", "student_memory", "planner_candidates", "personal_pathways",
               "formal_plan_snapshots", "personal_profiles")),
          {t: (len(R[tid]["pre_full"][t]), len(R[tid]["post_full"][t]))
           for t in ("academic_hints", "student_memory")})

summary = dict(plan_sha256=r["plan_sha256"], checks=checks,
               passed=sum(c["ok"] for c in checks), total=len(checks),
               failed=[c["name"] for c in checks if not c["ok"]],
               tokens=sum(t["tokens"] for t in r["results"]),
               model_calls=sum(t["model_calls"] for t in r["results"]),
               sessions=r["sessions"])
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(summary, f, ensure_ascii=False, indent=1)
for c in checks:
    print(("PASS " if c["ok"] else "FAIL ") + c["name"] + " | " + json.dumps(c["detail"], ensure_ascii=False)[:260])
print("\n=== SUMMARY ===", summary["passed"], "/", summary["total"],
      "tokens", summary["tokens"], "calls", summary["model_calls"], "failed", summary["failed"])

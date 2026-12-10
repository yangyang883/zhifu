"""Read-only recommendation, pathway and risk results for the existing Agent tools."""
from collections import Counter
from typing import Annotated

from pydantic import StringConstraints

from .catalog_activation import catalog_binding_status
from .db.repository import CourseRecordRepository, CurriculumRepository

AdviceText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160,
                                             pattern=r"^[^\r\n\[\]<>]+$")]
ADVICE_TOOLS = {"recommend_courses", "academic_pathway", "academic_risk"}


def records_for(tools):
    return CourseRecordRepository(tools.db).completed(tools.context.student_id, tools.key)


def scoped_courses(tools):
    return {code: row for code, row in tools.courses.items()
            if row.get("evidence", {}).get("verification") == "verified" and row["evidence"].get("page")}


def recommendations(tools, args, rank):
    catalog = scoped_courses(tools)
    records = records_for(tools)
    covered = {row.course_code for row in records if row.source_type == "VERIFIED" and row.confirmed
               and row.completion_status in {"PASSED", "IN_PROGRESS"}}
    groups = next((item.params.get("value", []) for item in tools.context.effective_state
                   if item.scope == "long_term" and item.key == "preferred_course_groups"), [])
    available = [row for row in catalog.values() if row["code"] not in covered]
    available.sort(key=lambda row: row["category"] not in groups)
    matches = rank(available, args.queries, lambda row: " ".join([
        row["code"], row["name"], row.get("category") or "", row.get("course_note") or "",
    ]), args.limit)
    related = tools.course_details(args.course_args([row["code"] for row in matches])) if matches else {}
    prerequisites = {}
    for item in related.get("known_relations", []):
        if item.get("evidence_state") == "VERIFIED":
            prerequisites.setdefault(item["course_code"], []).append(item)
    results = []
    for row in related.get("courses", []):
        code = row["code"]
        rules = prerequisites.get(code, [])
        exact = [query for query in args.queries
                 if query.casefold() in (row["name"] + " " + (row.get("course_note") or "")).casefold()]
        reason = (
            "与检索方向相关，可优先核对教学大纲。"
            if not exact else "课程名称或目录说明命中「" + "、".join(exact[:2]) + "」，可核对大纲是否契合目标。"
        )
        if row.get("category") in groups:
            reason += "符合已确认的课程类别偏好。"
        results.append({"course": row, "reason": reason,
                        "prerequisites": rules, "prerequisite_status": "VERIFIED" if rules else "UNKNOWN",
                        "records": [item.model_dump(mode="json", include={"completion_status", "source_type", "confirmed"})
                                    for item in records if item.course_code == code]})
    return {"goal": args.goal, "stated_background": args.background, "recommendations": results,
            "limitations": "相关性用于缩小候选范围。一般学习基础建议独立于官方先修；实际开课和教学班时间待核实。"}


def pathway(tools, args):
    catalog = scoped_courses(tools)
    codes = {code for stage in args.stages for code in stage.courses}
    if codes - catalog.keys():
        return {"available": False, "unknown_courses": sorted(codes - catalog.keys())}
    records = records_for(tools)
    passed = {row.course_code for row in records if row.source_type == "VERIFIED" and row.confirmed
              and row.completion_status == "PASSED"}
    verified_rules = {}
    if codes:
        for rule in tools.repo.prerequisites(tools.key):
            if rule.course_code in codes and rule.evidence_state == "VERIFIED" and rule.required_courses:
                verified_rules.setdefault(rule.course_code, []).append(rule)
    prior = set(passed)
    stages = []
    for stage in args.stages:
        accepted, deferred = [], []
        for code in dict.fromkeys(stage.courses):
            if code in prior:
                continue
            blocking = [rule for rule in verified_rules.get(code, []) if set(rule.required_courses) - prior]
            if blocking:
                deferred.append({
                    "course": tools.course(catalog[code]),
                    "needed": sorted({ref for rule in blocking for ref in rule.required_courses} - prior),
                    "sources": [tools.evidence(rule.model_dump(mode="json", exclude={"curriculum"})) for rule in blocking],
                })
            else:
                accepted.append(code)
        stages.append(stage.model_dump(exclude={"courses"}) | {
            "courses": [tools.course(catalog[code]) for code in accepted], "deferred": deferred,
        })
        prior.update(accepted)
    return {"goal": args.goal, "current_stage": args.current_stage, "gaps": args.gaps, "stages": stages,
            "advisory_risks": args.advisory_risks, "limitations": "阶段是学习建议；未求解跨学期硬约束，实际开课、先修可修性和教学班时间需单独核验。"}


def risk(tools, args):
    binding = CurriculumRepository(tools.db).find(tools.key)
    activated = binding is not None and catalog_binding_status(tools.db, tools.key, binding["id"]) is True
    if activated:
        tools.run_audit()
    records = records_for(tools)
    counts = Counter(row.completion_status for row in records if row.source_type == "VERIFIED" and row.confirmed)
    coverage = tools.audit.coverage if tools.audit else "PENDING"
    audit_rows = tools.credit_audit(args).get("rule_issues", []) if tools.audit else []
    issues = []
    for row in audit_rows:
        # A shortage on the available records alone cannot establish a complete transcript or graduation verdict.
        status = row["status"]
        if status == "FAIL" and not counts.get("PASSED"):
            status = "UNKNOWN"
        issues.append({"rule_id": row["rule_id"], "assessment": status, "observed_audit_status": row["status"],
                       "message": row["message"], **({"description": row["description"]} if "description" in row else {}),
                       **({"reference": row["reference"]} if "reference" in row else {})})
    planning = tools.scenario or tools.plan
    planning_issues = list(planning.errors) if planning else []
    if planning and planning.plan_candidates:
        planning_issues += planning.plan_candidates[0].hard_issues
    mandatory_rows = [row for row in scoped_courses(tools).values() if "必修" in (row.get("category") or "")]
    passed = {row.course_code for row in records if row.source_type == "VERIFIED" and row.confirmed
              and row.completion_status == "PASSED"}
    unchecked = [tools.course(row) for row in mandatory_rows if row["code"] not in passed][:5] if activated else []
    return {"coverage": coverage, "catalog_status": "activated" if activated else "not_activated",
            "verified_records": dict(counts), "rules": issues,
            "mandatory": {"labelled_count": len(mandatory_rows), "without_verified_pass": unchecked},
            "plan_checks": [row.model_dump(mode="json", include={"status", "code", "message"})
                            for row in planning_issues[:8]],
            "limitations": "学分差额仅基于现有核验记录。记录完整性、未覆盖规则、实际开课或课表未知时，不能判断完整毕业资格。负担与发展匹配属于建议。"}

def advice_panels(results):
    """Compose RC4's existing message blocks from structured tool results."""
    latest = {row["tool"]: row["data"] for row in results
              if row["status"] == "ok" and row["tool"] in ADVICE_TOOLS}
    panels, advisory, refs = [], [], set()

    def reference(row):
        return f" [[{row['reference']}]]" if row.get("reference") else ""

    path = latest.get("academic_pathway")
    if path:
        advisory.append("### 长期学业与职业路径建议\n"
                        f"当前阶段：{path['current_stage']}\n发展目标：{path['goal']}\n"
                        f"能力缺口：{'、'.join(path['gaps']) or '待进一步评估'}")
        for stage in path["stages"]:
            courses = "、".join(f"{row['name']}（{row['code']}）{reference(row)}" for row in stage["courses"])
            advisory.append(f"**阶段：{stage['title']}**\n目标：{stage['objective']}\n"
                            f"技能：{'、'.join(stage['skills'])}\n实践：{stage['practice']}\n"
                            f"建议了解：{courses or '按阶段技能选择练习材料'}")
            for entry in stage["deferred"]:
                course = entry["course"]
                citations = "".join(dict.fromkeys(reference(row) for row in [course, *entry["sources"]]))
                advisory.append(f"- {course['name']}（{course['code']}）暂缓：已核验的先修 "
                                f"{'、'.join(entry['needed'])} 未在可用记录或较早阶段满足。{citations}")
        if path["advisory_risks"]:
            advisory.append("**建议关注的风险**\n" + "\n".join(f"- {item}" for item in path["advisory_risks"]))
        panels.append(path["limitations"])

    risks = latest.get("academic_risk")
    if risks:
        lines = ["### 学业风险与毕业条件", f"规则审核覆盖：{risks['coverage']}。"]
        records = risks["verified_records"]
        lines.append(f"现有核验记录：通过 {records.get('PASSED', 0)} 门，在修 {records.get('IN_PROGRESS', 0)} 门，"
                     f"未通过 {records.get('FAILED', 0)} 门。")
        if risks["catalog_status"] != "activated":
            lines.append("绑定方案未正式激活，暂不提供正式规则核算。")
        states = {"PASS": "已满足（现有记录）", "FAIL": "未满足（现有记录）", "UNKNOWN": "证据不足"}
        for row in risks["rules"]:
            suffix = ""
            if row.get("reference"):
                ref = row["reference"]
                refs.add(ref)
                suffix = f" [{ref.rsplit(':', 1)[-1]}]"
            lines.append(f"- {states[row['assessment']]}：{row['message']}{suffix}")
        mandatory = risks["mandatory"]
        if mandatory["labelled_count"] == 0:
            lines.append("- 缺少明确标注的必修课程清单，无法逐门核对。")
        for row in mandatory["without_verified_pass"]:
            lines.append(f"- 未找到必修课 {row['name']}（{row['code']}）的核验通过记录。")
            if row.get("reference"):
                refs.add(row["reference"])
        for row in risks["plan_checks"]:
            lines.append(f"- 本轮修读建议规则 · {states[row['status']]}：{row['message']}")
        lines.append(risks["limitations"])
        panels.append("\n".join(lines))

    recommendation = latest.get("recommend_courses")
    if recommendation:
        panels.append(recommendation["limitations"])
        rows = []
        for item in recommendation["recommendations"]:
            row = item["course"]
            details = [item["reason"]]
            if row.get("credits") is not None:
                details.append(f"{row['credits']:g} 学分")
            if not item["prerequisites"]:
                details.append("官方先修待核验")
            else:
                codes = sorted({code for rule in item["prerequisites"] for code in rule.get("required_courses") or []})
                if codes:
                    details.append("已收录的官方先修：" + "、".join(codes))
                elif all(rule.get("prereq_status") == "EXPLICIT_NONE" for rule in item["prerequisites"]):
                    details.append("官方来源明确无先修")
                else:
                    details.append("官方先修待核验")
            for source in (row, *item["prerequisites"]):
                if source.get("reference"):
                    refs.add(source["reference"])
            if row.get("reference"):
                details.append(f"目录来源 [{row['reference'].rsplit(':', 1)[-1]}]")
            rows.append(f"{row['name']}（{row['code']}） · " + " · ".join(details))
        if rows:
            panels.append("相关课程\n" + "\n".join(rows))
        else:
            panels.append("未找到同时匹配目标且具有可核验目录来源的课程。")

    return panels, advisory, refs

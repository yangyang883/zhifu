"""Read-only recommendation, pathway and risk results for the existing Agent tools."""
from collections import Counter
from typing import Annotated

from pydantic import StringConstraints

from .catalog_activation import catalog_binding_status
from .db.repository import CourseRecordRepository, CurriculumRepository

AdviceText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160,
                                             pattern=r"^[^\r\n\[\]<>]+$")]
ADVICE_TOOLS = {"recommend_courses", "academic_pathway", "academic_risk"}

#: 三类信息的标签口径，直接写进用户可见的说明行。组员3 的决策 7 要求在正文里能区分
#: 官方事实、一般知识与模型建议，这里给出唯一措辞，避免两处渲染各写一套。
EVIDENCE_LABELS = ("官方事实：有官方来源的目录、规则与学籍记录；"
                   "本轮计算：课程组合、学分审核与情景模拟的结果；"
                   "建议与一般知识：技能、实践、负担、方向判断以及由个人自述派生的提示。")

#: 风险解释的两张表：一条规则不满足时"会怎样"与"下一步做什么"。后者是建议，
#: 不是官方要求，因此正文里统一加"建议"字样。
IMPACT_TEXT = {
    "PASS": "按现有记录已满足，暂不构成缺口。",
    "FAIL": "按现有记录尚缺，可能影响毕业或选课进度。",
    "UNKNOWN": "证据不足，不能判定是否满足。",
}
NEXT_STEP = {
    "PASS": "建议保留记录，学分或规则变动后复算。",
    "FAIL": "建议先确认缺哪些课程或学分，再安排下学期修读。",
    "UNKNOWN": "建议补齐学籍记录，或向教务核实该条口径。",
}


def profile_of(tools):
    """本轮个人信号；缺失时返回 None，所有派生措辞自动跳过。"""
    return getattr(tools, "profile", None)


def records_for(tools):
    if hasattr(tools, "personal_records"):
        return tools.personal_records
    return CourseRecordRepository(tools.db).review_records(tools.context.student_id, tools.key, personal=True)


def occupied_codes(records):
    return {r.course_code for r in records if r.completion_status in {"PASSED","IN_PROGRESS"}
            and (r.source_type == "USER_DECLARED" or (r.source_type == "VERIFIED" and r.confirmed))}


def scoped_courses(tools):
    return {code: row for code, row in tools.courses.items()
            if row.get("evidence", {}).get("verification") == "verified" and row["evidence"].get("page")}


def recommendation_catalog(tools):
    """Use verified program rows first and only scoped, evidenced shared categories."""
    program = {c:r for c,r in scoped_courses(tools).items() if r["evidence"].get("file")}
    general = getattr(tools, "general", None) or {}
    rules = getattr(tools, "staged", {}).get("rules", [])
    groups = {category for category in ("通识课程", "通修课程")
              if any(rule.get("rule_id", "").startswith("cat-" + category + "-")
                     and (rule.get("evidence") or {}).get("verification") == "verified"
                     for rule in rules)}
    common = {}
    for row in general.get("courses", []):
        code = row["code"]
        ev = row.get("evidence") or {}
        if (code in tools.courses or row.get("category") not in groups
                or row.get("attribute") not in {"必修", "选修"}
                or ev.get("verification") != "verified" or not ev.get("file") or not ev.get("page")):
            continue
        # Shared catalog membership is not individual eligibility or credit recognition.
        entry = tools.lookup_courses.get(code)
        if entry and entry.get("evidence") == ev and entry["name"] == row["name"]:
            common[code] = entry
    return program | common


def _row_text(row):
    return " ".join([row.get("name") or "", row.get("category") or "", row.get("course_note") or ""])


def _interest_hits(row, signals):
    """目录文字里命中的兴趣方向标签，用于排序与理由措辞。"""
    if signals is None:
        return []
    text = _row_text(row)
    return [label for label in signals.interests if label in text]


def _gap_hits(row, signals):
    """目录文字里命中的"自述弱项"方向，用于追加降低难度的建议（不是官方难度）。"""
    if signals is None:
        return []
    text = _row_text(row)
    return [area for area in signals.gaps if area in text]


def recommendations(tools, args, rank):
    catalog = recommendation_catalog(tools)
    records = records_for(tools)
    signals = profile_of(tools)
    covered = {row.course_code for row in records if row.source_type == "VERIFIED" and row.confirmed
               and row.completion_status in {"PASSED", "IN_PROGRESS"}}
    groups = next((item.params.get("value", []) for item in tools.context.effective_state
                   if item.scope == "long_term" and item.key == "preferred_course_groups"), [])
    declared = {row.course_code for row in records if row.source_type == "USER_DECLARED"
                and row.completion_status in {"PASSED", "IN_PROGRESS"}}
    occupied = occupied_codes(records)
    # Server-side category boundary: an explicit "只看专业课程/不要通识" in this
    # turn must filter the candidate pool, not merely change the reason wording.
    from .recommendation_task import category_is_excluded
    excluded = getattr(tools, "excluded_categories", None) or set()
    def allowed_category(row):
        return not category_is_excluded(row.get("category"), excluded)
    available = [row for row in catalog.values()
                 if row["code"] not in occupied and allowed_category(row)]
    # Keep the user's current subject as the candidate boundary. Profile matches only
    # reorder relevant courses and never change official prerequisite eligibility.
    saved = getattr(tools, "saved_profile", {})
    failed = {row.course_code for row in records if row.completion_status == "FAILED"
              and (row.source_type == "USER_DECLARED" or (row.source_type == "VERIFIED" and row.confirmed))}
    verified_passes = {row.course_code for row in records if row.source_type == "VERIFIED"
                       and row.confirmed and row.completion_status == "PASSED"}
    in_progress = [row for row in records if row.completion_status == "IN_PROGRESS"
                   and row.course_code in covered | declared]
    current_load = {row.course_code for row in in_progress}
    semantic = {s.code:s for s in getattr(args, "skill_matches", [])}
    credit_order = {code:i for i,code in enumerate(semantic)} if getattr(tools, "credit_selection", False) else {}
    replay = getattr(tools, "replay_codes", None)
    if replay is not None:
        relevant = [row for row in available if row["code"] in replay]
    elif semantic or getattr(tools, "semantic_required", False):
        # Never backfill a semantic shortlist with weak bigram hits.
        relevant = [row for row in available if row["code"] in semantic]
    else:
        relevant = rank(available, args.queries, lambda row: row["code"] + " " + _row_text(row), len(available))
        relevant = [row for row in relevant if any(
            q.casefold() in (row["code"] + " " + _row_text(row)).casefold() for q in args.queries)]
    def matched_codes(field):
        text = saved.get(field, "")
        if not text:
            return set()
        return {row["code"] for row in rank(relevant, [text], lambda row: row["name"], len(relevant))}

    strengths = matched_codes("strengths")
    difficulties = matched_codes("difficulties")
    focus = matched_codes("goal") if not (signals and signals.goal_label) else set()
    def priority(row):
        code = row["code"]
        if replay is not None:
            return (replay.index(code),)
        if credit_order:
            return (code in failed, credit_order[code])
        return (code in failed, -sum(getattr(tools, "contributions", {}).get(code, {}).values()),
                list(semantic).index(code) if code in semantic else len(semantic),
                not any(q.casefold() in row["name"].casefold() for q in args.queries),
                -len(_interest_hits(row, signals)), code not in focus, code not in strengths,
                row.get("category") not in groups, code in difficulties)

    matches = sorted(relevant, key=priority)[:args.limit]
    related = tools.course_details(args.course_args([row["code"] for row in matches])) if matches else {}
    prerequisites = {}
    for item in related.get("known_relations", []):
        if item.get("evidence_state") == "VERIFIED":
            prerequisites.setdefault(item["course_code"], []).append(item)
    if getattr(tools, "operation", "") == "sequence":
        # Stable topological order on the known, verified subset only.
        order = {row["code"]:i for i,row in enumerate(matches)}
        pending = sorted(related.get("courses", []), key=lambda row:order[row["code"]])
        ordered = []
        while pending:
            codes = {r["code"] for r in pending}
            front = next((r for r in pending if not any(
                set(p.get("required_courses") or []) & codes for p in prerequisites.get(r["code"], []))), None)
            if front is None:
                tools.sequence_conflict = True
                break
            ordered.append(front)
            pending.remove(front)
        related["courses"] = ordered + pending
    goal_label = getattr(tools,"goal_input",None) or saved.get("goal") or (signals.goal_label if signals else None)
    op = getattr(tools, "operation", "new")
    basis = getattr(tools, "match_basis", {})
    scores = getattr(tools, "contributions", {})
    old_rows = (getattr(tools, "previous_advice", None) or {}).get("items", [])
    previous_rank = {item["code"]:i+1 for i,item in enumerate(old_rows)}
    results = []
    for row in related.get("courses", []):
        code = row["code"]
        rules = prerequisites.get(code, [])
        exact = [query for query in args.queries
                 if query.casefold() in (row["name"] + " " + (row.get("course_note") or "")).casefold()]
        interests = _interest_hits(row, signals)
        reasons = []
        if exact:
            reasons.append("课程名称或目录说明命中「" + "、".join(exact[:2]) + "」")
        if interests:
            reasons.append("目录说明与你在意的「" + "、".join(interests[:2]) + "」方向一致")
        if not reasons:
            reasons.append("此前按目录文字匹配，具体内容需查教学大纲" if replay is not None
                           else "与检索方向相关，可优先核对教学大纲")
        if goal_label:
            reasons.insert(0, f"对照你的自述目标「{goal_label}」")
        if code in strengths:
            reasons.append("可以先从熟悉的部分入手，试做一次练习")
        if code in focus:
            reasons.append("选前可以对照个人目标查看课程项目")
        match = semantic.get(code)
        reason = (f"从课名看，可以围绕「{match.skill}」练习。课外可尝试：{match.practice}（具体教学内容待核实）"
                  if match else "；".join(reasons) + "。")
        link = basis.get(code) or {}
        parts = scores.get(code, {})
        if link.get("credit_reason"):
            reason = link["credit_reason"]
        elif match and link:
            weight_label = {"core":"核心","foundation":"基础","support":"辅助","advanced":"进阶"}.get(link.get("weight"),"辅助")
            relation = link.get("relation")
            relation_label = link.get("relation_label") or {"direct":"直接相关","supporting":"基础支持",
                "indirect":"间接相关","explore":"探索拓展"}.get(relation,"相关")
            level = {"direct":"直接术语","synonym":"近义术语","capability":"通用能力","domain":"学科领域"}.get(link.get("level"), "目录文字")
            official = link.get("field") in {"name","course_note","description","learning_objectives","syllabus"}
            lead = (f"课名/目录中的「{link['term']}」" if official
                    else f"分析性能力标签（{link['source']}）中的「{link['term']}」")
            # Say what the course is likely to build for the stated direction, not
            # just "按技能标签匹配". Keep it to a couple of sentences and vary the
            # wording by relation/gap so different courses read differently.
            role = {"direct":"直接支撑", "supporting":"打基础", "indirect":"提供背景支撑",
                    "explore":"作为了解入口"}.get(relation, "关联")
            reason = f"对「{match.skill}」，这门课{role}{weight_label}能力。"
            if match.gap == "build":
                reason += "如果想加强这项能力，可以先核对课程大纲。"
            elif match.gap == "extend":
                reason += "它能把你已有的基础往目标能力上延伸。"
            elif match.gap == "explore":
                reason += "可作为低成本了解该方向的入口，先试再决定是否深入。"
            else:
                reason += "可作为该能力的候选。"
            reason += f"关联依据是{lead}（分析性推断，具体教学内容待核实）。"
            cap = row.get("capability") if isinstance(row.get("capability"), dict) else {}
            stage = (cap.get("study_stage") or "").strip()
            term = row.get("suggested_term")
            if type(term) is int and term > 0:
                reason += f"目录建议第 {term} 学期修读（不代表当期开课）；"
            if stage:
                reason += f"能力标签建议的学习阶段为「{stage}」。"
            elif type(term) is int and term > 0:
                reason += "。"
            if match.foundation == "unknown" and link.get("weight") == "core":
                reason += "你未明确说明该方向的基础，按未知处理，建议先看大纲再决定投入。"
            if op == "lower":
                reason += ("它主要对应辅助能力，对当前核心目标的支持较间接。" if weight_label=="辅助" else
                           "它仍关联核心能力，仅在本组目标优先次序中靠后。")
            elif op == "sequence":
                if results and results[-1].get("skill"):
                    reason += f"建议先练习「{results[-1]['skill']}」，再尝试「{match.skill}」。"
                if code in getattr(tools, "prepare_codes", ()) and getattr(tools, "condition", None):
                    reason += "按本轮设定的条件，可先试做基础练习，再决定是否深入。"
                else:
                    reason += {"ready":"可利用已有基础先衔接。","prepare":"建议先补相关基础再深入。",
                               "unknown":"基础掌握程度未知，建议先做小范围预习。"}[match.foundation]
            elif op == "compare":
                reason += "优先考虑该能力时可侧重这门课。"
            elif op not in {"exclude","demote","filter","difference"} and match.practice != "暂未提供独立练习":
                reason += f"课外练习建议：{match.practice}。"
            if parts.get("requirement"):
                reason += "同时涉及当前审核中的类别缺口，已单独计入培养要求维度。"
        if row.get("category") in groups:
            reason += "符合已确认的课程类别偏好。"
        gaps = _gap_hits(row, signals)
        caution = ("目录说明涉及" + "、".join(gaps[:2]) + "方向，而你把该方向列为弱项："
                   "建议先补基础再选，或先看教学大纲确认工作量（一般学习建议，不是官方要求）。"
                   if gaps else None)
        warnings = [caution] if caution else []
        if match and match.foundation == "prepare":
            warnings.append("结合自述基础，建议先做入门练习再决定修读顺序。")
        if code in difficulties:
            warnings.append("课名与自述的学习困难有交集，建议先看大纲并试做一道基础练习。")
        if row.get("scope"):
            warnings.append(row["scope"] + "，专业计入和实际可选资格待核实。")
        if code in failed:
            warnings.append("档案中有未通过记录，建议先核实重修要求。")
        missing = sorted({needed for rule in rules for needed in rule.get("required_courses") or []
                          if needed not in verified_passes})
        grades = getattr(tools, "declared_grades", {})
        related_grades = [f"{ref} 自报 {grades[ref]:g} 分" for ref in [code, *missing] if ref in grades]
        if related_grades:
            warnings.append("、".join(related_grades) + "。可先复习薄弱部分，自报成绩仅供参考。")
        if missing:
            warnings.append("尚缺核验通过记录的先修课：" + "、".join(missing) + "。")
        results.append({"course": row, "priority":len(results)+1,
                        "previous_priority": previous_rank.get(code), "match_basis": link,
                        "career_score": None if link.get("credit_reason") else parts.get("semantic_rank"),
                        "score": sum(parts.values()) if parts else None,
                        "practice": match.practice if match else None,
                        "gap": match.gap if match else None,
                        "foundation": match.foundation if match else "unknown",
                        "mapping_source": "advisory" if match else "catalog_text",
                        "contributions":getattr(tools,"contributions",{}).get(code,{}), "reason": reason, "skill": match.skill if match else None, "reason_signals": {
                            "goal": goal_label, "interests": interests, "exact": exact,
                            "category_preference": row.get("category") in groups,
                            "evidence": "catalog_match + user_declared",
                        },
                        "caution": "".join(warnings) or None,
                        "prerequisites": rules,
                        "prerequisite_status": "VERIFIED" if rules and all(
                            r.get("required_courses") or r.get("prereq_status") == "EXPLICIT_NONE"
                            for r in rules) else "UNKNOWN",
                        "records": [item.model_dump(mode="json", include={"completion_status", "source_type", "confirmed"})
                                    for item in records if item.course_code == code]})
    notes = list(signals.advisory_notes()) if signals else []
    if results and goal_label and not credit_order and not getattr(tools, "isolated", False):
        notes.append(f"参考方向为「{goal_label}」。课程关联是学习建议，不是官方要求。")
    if current_load:
        notes.append(f"档案中有 {len(current_load)} 门在修课。加课前先对照现有作业和考试安排估算每周可用时间。")
    shortage = f"当前只找到 {len(results)} 门有依据的相关课程。" if len(results) < args.limit else ""
    if records and getattr(tools, "record_coverage", "PARTIAL") == "PARTIAL":
        shortage += "仅依据已录入的部分记录筛选，未录入课程的状态未知。"
    if not records and getattr(tools, "record_coverage", "MISSING") == "MISSING":
        shortage += "未提供修读记录，不能判断是否已修。"
    coverage = getattr(tools, "catalog_coverage", {})
    unmatched = getattr(tools, "unmatched", [])
    if getattr(tools, "match_error", ""):
        shortage = tools.match_error
    elif not results and op == "lower":
        shortage = "没有可区分的较低关联项，不能据此删课。"
    elif not results and replay is not None:
        shortage = "原清单中没有可核实且符合本次选择的课程。"
    elif not results:
        shortage = {"insufficient_semantics":"未取得足够具体的能力术语，无法可靠匹配。",
                    "record_filter":"匹配的课程均已通过或在修。",
                    "no_relevant_course":"现有目录中暂未找到关联依据充分的课程，不代表学校没有开设相关课程。"
                    }.get(getattr(tools,"empty_reason",""), "在已核验且可推荐的目录范围内未找到足够依据。")
    if (getattr(tools, "requested_count", None) or 0) > args.limit:
        shortage = f"你要求 {tools.requested_count} 门，单次最多展示 {args.limit} 门。" + shortage
    if getattr(tools, "filtered_skills", []):
        shortage += "相关课程已通过或在修，未重复推荐：" + "、".join(tools.filtered_skills) + "。"
    if unmatched:
        shortage += "在现有资料中尚未建立关联的能力：" + "、".join(unmatched) + "。不代表学校没有开设相关课程。"
    if getattr(tools,"study_suggestions",None):
        shortage += "独立课外练习建议（不属于校内教学内容）：" + "；".join(tools.study_suggestions) + "。"
    shared = [r["course"]["code"] for r in results if r["course"]["code"] not in tools.courses]
    if shared:
        shortage += "公共课" + "、".join(shared) + "仅供参考，尚无个人适用及计入学分的完整依据，未纳入规划求解。"
    if op == "lower":
        shortage += "仅比较职业关联，不代表可免修。"
    if op == "sequence":
        shortage += "此处顺序是学习建议，不是官方先修链。"
    return {"operation":op, "sequence_conflict":getattr(tools,"sequence_conflict",False), "coverage_info":coverage, "unmatched":unmatched,
            "goal": getattr(tools,"goal_input",None) or saved.get("goal") or args.goal, "stated_background": args.background, "recommendations": results,
            "previous_request": tools.previous_advice["request"] if replay is not None else None,
            "profile_notes": notes,
            "limitations": coverage.get("status","") + shortage + "相关性用于缩小候选范围。一般学习基础建议独立于官方先修；实际开课和教学班时间待核实。"
            + ("已按个人自报排除已通过或在修课程；该筛选不构成正式核验。" if declared else "")}


def pathway(tools, args):
    catalog = recommendation_catalog(tools) | scoped_courses(tools)
    signals = profile_of(tools)
    codes = {code for stage in args.stages for code in stage.courses}
    excluded_count = len(codes - catalog.keys())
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
            if code not in catalog or code in prior or any(r.course_code == code and r.completion_status in {"PASSED","IN_PROGRESS"} for r in records):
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
        rows = [catalog[code] for code in accepted]
        credits = [row["credits"] for row in rows if row.get("credits") is not None]
        stages.append(stage.model_dump(exclude={"courses"}) | {
            "courses": [tools.course(catalog[code]) for code in accepted], "deferred": deferred,
            # 阶段学分合计只加目录里已核验的学分数，缺学分的课程单独计数，不按 0 计入。
            "credits_total": round(sum(credits), 2), "credits_unknown": len(rows) - len(credits),
        })
        prior.update(accepted)
    semesters = [stage["semester"] for stage in stages if stage.get("semester")]
    structured = {
        "stage_count": len(stages),
        "course_count": sum(len(stage["courses"]) for stage in stages),
        "unverified_course_count": excluded_count,
        "deferred_count": sum(len(stage["deferred"]) for stage in stages),
        "credits_total": round(sum(stage["credits_total"] for stage in stages), 2),
        "credits_unknown": sum(stage["credits_unknown"] for stage in stages),
        "semesters": semesters,
        "labels": {
            "courses_credits": "官方事实：目录已核验课程及其学分数",
            "prerequisites": "官方事实：先修关系仅取已核验规则",
            "stages_skills_practice": "建议：阶段划分、技能与实践来自模型建议",
            "unknowns": "未知：开课学期、教学班时间、实际可修性与跨学期硬约束均未求解",
        },
    }
    goal_change_note = None
    if signals is not None and signals.goal_changed and not getattr(tools,"isolated",False):
        goal_change_note = (f"目标已从「{signals.previous_label}」变成「{signals.goal_label}」："
                            f"以下阶段按新目标重排，旧路径不再作为当前方案。")
    return {"goal": args.goal, "current_stage": args.current_stage, "gaps": args.gaps, "stages": stages,
            "structured": structured, "goal_change_note": goal_change_note,
            "profile_notes": list(signals.advisory_notes()) if signals else [],
            "advisory_risks": args.advisory_risks,
            "limitations": "阶段是学习建议；未求解跨学期硬约束，实际开课、先修可修性和教学班时间需单独核验。"
            + (f"已省略 {excluded_count} 门不在本方案核验目录中的课程。" if excluded_count else "")}


def risk(tools, args):
    binding = CurriculumRepository(tools.db).find(tools.key)
    activated = binding is not None and catalog_binding_status(tools.db, tools.key, binding["id"]) is True
    if activated:
        tools.run_audit()
    records = records_for(tools)
    counts = Counter(row.completion_status for row in records if row.source_type == "VERIFIED" and row.confirmed)
    personal_counts = Counter(r.completion_status for r in records)
    coverage = tools.audit.coverage if tools.audit else "PENDING"
    audit_rows = tools.credit_audit(args).get("rule_issues", []) if tools.audit else []
    issues = []
    for row in audit_rows:
        # A shortage on the available records alone cannot establish a complete transcript or graduation verdict.
        status = row["status"]
        if status == "FAIL" and getattr(tools, "record_coverage", "PARTIAL") in {"MISSING", "PARTIAL"}:
            status = "UNKNOWN"
        label = row["message"]
        if status != row["status"]:
            label = ("未提供完整修读记录，实际是否达标未知。" if not personal_counts.get("PASSED")
                     else "仅据已录入记录自查：" + label + " 实际差额需补全记录后核实。")
        issues.append({"rule_id": row["rule_id"], "assessment": status, "observed_audit_status": row["status"],
                       "message": label, **({"description": row["description"]} if "description" in row else {}),
                       **({"reference": row["reference"]} if "reference" in row else {})})
    planning = tools.scenario or tools.plan
    planning_issues = list(planning.errors) if planning else []
    if planning:
        planning_issues.extend(i for c in planning.plan_candidates for i in c.hard_issues if i.status!="PASS")
    mandatory_rows = [row for row in scoped_courses(tools).values() if "必修" in (row.get("category") or "")]
    passed = {row.course_code for row in records if row.source_type == "VERIFIED" and row.confirmed
              and row.completion_status == "PASSED"}
    passed.update(r.course_code for r in records if r.completion_status=="PASSED")
    unchecked = [tools.course(row) for row in mandatory_rows if row["code"] not in passed][:5] if activated else []
    # 自然语言解释：每条规则给出「依据 / 影响 / 下一步」三件事，下一步一律标为建议，
    # 不让它读起来像官方要求。措辞由三张固定表拼出，同一输入永远同一输出。
    narrative = [{"rule_id": row["rule_id"], "basis": row["message"],
                  "assessment": row["assessment"],
                  "impact": IMPACT_TEXT[row["assessment"]], "next": NEXT_STEP[row["assessment"]],
                  "official": bool(row.get("reference"))} for row in issues]
    summary = Counter(row["assessment"] for row in issues)
    return {"record_status": getattr(tools,"record_coverage", "PARTIAL" if records else "MISSING"), "coverage": coverage, "catalog_status": "activated" if activated else "not_activated",
            "verified_records": dict(counts), "personal_records":dict(personal_counts), "rules": issues, "narrative": narrative,
            "summary": {"checked_rules": len(issues), "satisfied": summary.get("PASS", 0),
                        "shortfall": summary.get("FAIL", 0), "insufficient_evidence": summary.get("UNKNOWN", 0)},
            "mandatory": {"labelled_count": len(mandatory_rows), "without_verified_pass": unchecked,"missing_count":sum(r["code"] not in passed for r in mandatory_rows)},
            "plan_checks": [row.model_dump(mode="json", include={"status", "code", "message"})
                            for row in planning_issues[:8]],
            "limitations": "学分差额按个人自查计算，含自报。未录入不等于未通过。记录完整性、未覆盖规则、实际开课或课表未知时，不能判断完整毕业资格。负担与发展匹配属于建议。"}

def advice_panels(results):
    """Compose RC4's existing message blocks from structured tool results."""
    latest = {row["tool"]: row["data"] for row in results
              if row["status"] == "ok" and row["tool"] in ADVICE_TOOLS}
    panels, advisory, refs = [], [], set()

    def reference(row):
        return f" [[{row['reference']}]]" if row.get("reference") else ""

    path = latest.get("academic_pathway")
    if path:
        advisory.append("### 跨学期学业与职业路径建议\n"
                        f"当前阶段：{path['current_stage']}\n发展目标：{path['goal']}\n"
                        f"能力缺口：{'、'.join(path['gaps']) or '待进一步评估'}")
        structured = path.get("structured") or {}
        if structured:
            if structured["course_count"]:
                advisory.append(
                    f"共 {structured['stage_count']} 个阶段、{structured['course_count']} 门课程，"
                    f"目录已核验学分合计 {structured['credits_total']:g}"
                    + (f"（另有 {structured['credits_unknown']} 门缺学分，未计入）"
                       if structured.get("credits_unknown") else "")
                    + f"；暂缓 {structured['deferred_count']} 门先修未满足的课程。")
            else:
                # 阶段里没有具体课程时学分合计恒为 0，写出来会被读成"毕业只需 0 学分"。
                advisory.append(f"共 {structured['stage_count']} 个阶段；本轮未点名具体课程，学分无法合计。")
        if path.get("goal_change_note"):
            advisory.append(path["goal_change_note"])
        for stage in path["stages"]:
            courses = "、".join(f"{row['name']}（{row['code']}）{reference(row)}" for row in stage["courses"])
            heading = f"**阶段：{stage['title']}**" if not stage.get("semester") else \
                f"**阶段（{stage['semester']}）：{stage['title']}**"
            credit_note = (f"阶段学分：{stage['credits_total']:g}"
                           if stage.get("courses") and stage.get("credits_total") is not None else "")
            if stage.get("credits_unknown"):
                credit_note += f"（另有 {stage['credits_unknown']} 门缺学分）"
            advisory.append(f"{heading}\n目标：{stage['objective']}\n"
                            f"技能：{'、'.join(stage['skills'])}\n实践：{stage['practice']}\n"
                            f"建议了解：{courses or '按阶段技能选择练习材料'}"
                            + (f"\n{credit_note}" if credit_note else ""))
            for entry in stage["deferred"]:
                course = entry["course"]
                citations = "".join(dict.fromkeys(reference(row) for row in [course, *entry["sources"]]))
                advisory.append(f"- {course['name']}（{course['code']}）暂缓：已核验的先修 "
                                f"{'、'.join(entry['needed'])} 未在可用记录或较早阶段满足。{citations}")
        if path["advisory_risks"]:
            advisory.append("**建议关注的风险**\n" + "\n".join(f"- {item}" for item in path["advisory_risks"]))
        for note in path.get("profile_notes") or []:
            advisory.append(f"- {note}")
        panels.append(path["limitations"])

    risks = latest.get("academic_risk")
    if risks:
        lines = ["### 学业风险与毕业条件", f"规则审核覆盖：{risks['coverage']}。"]
        records = risks.get("personal_records",risks["verified_records"])
        if risks.get("record_status") == "MISSING":
            lines.append("未提供修读记录，实际学业进度未知。")
        else:
            lines.append(f"个人自查（含自报）：通过 {records.get('PASSED', 0)} 门，在修 {records.get('IN_PROGRESS', 0)} 门，"
                         f"未通过 {records.get('FAILED', 0)} 门。")
        summary = risks.get("summary") or {}
        if summary:
            lines.append(f"风险总览：共核对 {summary['checked_rules']} 条规则，已满足 {summary['satisfied']} 条、"
                         f"存在缺口 {summary['shortfall']} 条、证据不足 {summary['insufficient_evidence']} 条。")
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
        # 逐条影响与下一步：影响属于对结果的解释，下一步属于建议，与官方要求分开写。
        narrative = risks.get("narrative") or []
        if narrative:
            lines.append("**逐条影响**")
            for item in narrative:
                lines.append(f"- {item['basis']} → {item['impact']}")
            steps = []
            for item in narrative:
                if item["next"] not in steps:
                    steps.append(item["next"])
            lines.append("**建议下一步（非官方要求）**\n" + "\n".join(f"- {step}" for step in steps[:4]))
        mandatory = risks["mandatory"]
        if mandatory["labelled_count"] == 0:
            lines.append("- 缺少明确标注的必修课程清单，无法逐门核对。")
        for row in mandatory["without_verified_pass"]:
            lines.append(f"- 未找到必修课 {row['name']}（{row['code']}）的通过记录。")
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
            if row.get("category"):
                details.append(row["category"])
            if item.get("caution"):
                details.append(f"提示：{item['caution']}")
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
        for note in recommendation.get("profile_notes") or []:
            panels.append("选课提示（依据你的自述，不是官方要求）\n- " + note)

    if panels:
        panels.append("判定口径：" + EVIDENCE_LABELS)
    return panels, advisory, refs

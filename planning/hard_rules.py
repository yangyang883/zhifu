"""智辅（PathPilot）硬约束检查（D3 并在 D4 扩展多教学班选择与硬性学分上下限）。

核心硬约束检查项（状态仅限 PASS / FAIL / UNKNOWN）：
1. COURSE_EXISTS（课程存在）
2. ALREADY_COMPLETED（已修排除）
3. PREREQUISITE_MET（先修已满足）
4. TIME_CONFLICT（时间不冲突，支持多教学班选择参数 selected_offerings）
5. CREDIT_BOUNDS（仅当请求明确把学分上下限标为硬性限制时触发，证据等级 USER_DECLARED）
6. REQUIRED_COURSES / EXCLUDED_COURSES（仅当学生显式声明必选/排除课程时触发）

重要原则：
- 仅将 VERIFIED 状态的数据作为校方硬约束依据；PARTIAL / PENDING 或数据缺失时必须返回 UNKNOWN；
- 跨方案课程或跨方案先修规则一律判为 FAIL，并在中文说明中标明其所属方案；
- 纯函数实现，绝不修改传入的 candidate_courses、request 与 context。
"""

from __future__ import annotations

from planning.contracts import (
    CompletedCourse,
    Course,
    CurriculumContext,
    Offering,
    PlanRequest,
    PrerequisiteRule,
    RuleIssue,
    SoftPreferences,
    TimeSlot,
    resolve_completed_course_map,
)


def _slots_overlap(slot_a: TimeSlot, slot_b: TimeSlot) -> bool:
    """判断两个上课时间段是否存在同一天节次重叠。"""
    if slot_a.day_of_week != slot_b.day_of_week:
        return False
    return slot_a.start_period <= slot_b.end_period and slot_b.start_period <= slot_a.end_period


def _offerings_overlap(off_a: Offering, off_b: Offering) -> bool:
    """判断两个教学班是否存在任意重叠的上课时间段。"""
    for slot_a in off_a.time_slots:
        for slot_b in off_b.time_slots:
            if _slots_overlap(slot_a, slot_b):
                return True
    return False


def _format_slot(slot: TimeSlot) -> str:
    """将时间段格式化为可读中文说明，用于冲突提示。"""
    return f"周{slot.day_of_week}第{slot.start_period}-{slot.end_period}节"


def _offering_preference_sort_key(
    offering: Offering,
    soft_preferences: SoftPreferences | None,
) -> tuple[int, int, str]:
    """生成单个教学班的偏好排序键：先避开早八、再周五下午空闲、最后按 offering_id 升序。"""
    early_periods = 0
    friday_pm_periods = 0
    if soft_preferences is not None:
        if soft_preferences.avoid_early_morning:
            for slot in offering.time_slots:
                for period in range(slot.start_period, slot.end_period + 1):
                    if period in (1, 2):
                        early_periods += 1
        if soft_preferences.prefer_free_friday:
            for slot in offering.time_slots:
                if slot.day_of_week == 5:
                    for period in range(slot.start_period, slot.end_period + 1):
                        if 5 <= period <= 10:
                            friday_pm_periods += 1
    return (early_periods, friday_pm_periods, offering.offering_id)


def select_non_conflicting_offerings(
    candidate_courses: list[str],
    target_cid: str,
    context: CurriculumContext,
    soft_preferences: SoftPreferences | None = None,
) -> tuple[dict[str, str], bool]:
    """为候选课程选择互不冲突的已核实教学班（ISSUE-04：按课程代码排序并兼顾软偏好）。"""
    verified_by_course: dict[str, list[Offering]] = {}
    for offering in context.offerings:
        if (
            offering.curriculum_id == target_cid
            and offering.evidence_state == "VERIFIED"
            and len(offering.time_slots) > 0
        ):
            verified_by_course.setdefault(offering.course_code, []).append(offering)

    courses_with_verified: list[str] = []
    for code in sorted(set(candidate_courses)):
        if code in verified_by_course:
            verified_by_course[code].sort(
                key=lambda item: _offering_preference_sort_key(item, soft_preferences)
            )
            courses_with_verified.append(code)

    if not courses_with_verified:
        return {}, True

    chosen: list[tuple[str, Offering]] = []

    def _backtrack(idx: int) -> bool:
        if idx == len(courses_with_verified):
            return True
        code = courses_with_verified[idx]
        for off in verified_by_course[code]:
            if all(not _offerings_overlap(off, prev_off) for _, prev_off in chosen):
                chosen.append((code, off))
                if _backtrack(idx + 1):
                    return True
                chosen.pop()
        return False

    if _backtrack(0):
        return {code: off.offering_id for code, off in chosen}, True

    # 所有教学班组合均冲突时，回退返回首个教学班便于后续生成可读冲突原因
    fallback = {code: verified_by_course[code][0].offering_id for code in courses_with_verified}
    return fallback, False


def _check_course_exists(
    candidate_courses: list[str],
    target_cid: str,
    context: CurriculumContext,
) -> RuleIssue:
    """检查项 1：COURSE_EXISTS（课程存在与跨方案隔离）。"""
    cross_hits: list[str] = []
    cross_courses: list[str] = []
    current_catalog: dict[str, Course] = {}

    for course in context.courses:
        if course.curriculum_id == target_cid:
            current_catalog[course.course_code] = course
        elif course.course_code in candidate_courses:
            cross_courses.append(course.course_code)
            cross_hits.append(f"{course.course_code}（所属方案 {course.curriculum_id}）")

    if cross_hits:
        return RuleIssue(
            rule_id="hard-course-exists",
            code="COURSE_EXISTS",
            status="FAIL",
            message=(
                f"检测到跨方案课程引用：{', '.join(cross_hits)}，"
                f"不属于当前培养方案 {target_cid}，已判定不通过。"
            ),
            course_codes=cross_courses,
            evidence_level="COMPUTED",
            source_ref=f"curriculum:{target_cid}",
            curriculum_id=target_cid,
        )

    if context.catalog_evidence_state == "PENDING":
        return RuleIssue(
            rule_id="hard-course-exists",
            code="COURSE_EXISTS",
            status="UNKNOWN",
            message=(
                f"培养方案 {target_cid} 的课程目录当前状态为 PENDING（未核实），"
                "缺少已核实目录来源，无法确认候选课程是否存在。"
            ),
            course_codes=list(candidate_courses),
            evidence_level="UNKNOWN",
            source_ref=f"catalog:{target_cid}:PENDING",
            curriculum_id=target_cid,
        )

    missing = [code for code in candidate_courses if code not in current_catalog]
    if missing:
        return RuleIssue(
            rule_id="hard-course-exists",
            code="COURSE_EXISTS",
            status="FAIL",
            message=(
                f"以下候选课程不在当前培养方案 {target_cid} 的课程目录中："
                f"{', '.join(missing)}。"
            ),
            course_codes=missing,
            evidence_level="SOURCE_BACKED",
            source_ref=f"catalog:{target_cid}",
            curriculum_id=target_cid,
        )

    # ISSUE-01：目录为 PARTIAL 或任一候选课程证据状态不是 VERIFIED 时，必须返回 UNKNOWN
    unverified_courses = [
        f"{code}（{current_catalog[code].evidence_state}）"
        for code in candidate_courses
        if current_catalog[code].evidence_state != "VERIFIED"
    ]
    if context.catalog_evidence_state == "PARTIAL" or unverified_courses:
        reasons: list[str] = []
        if context.catalog_evidence_state == "PARTIAL":
            reasons.append(f"培养方案 {target_cid} 的课程目录处于 PARTIAL 状态（尚未完全核实）")
        if unverified_courses:
            reasons.append(f"候选课程 {', '.join(unverified_courses)} 的证据状态尚未核实")
        return RuleIssue(
            rule_id="hard-course-exists",
            code="COURSE_EXISTS",
            status="UNKNOWN",
            message=f"{'；'.join(reasons)}，无法将课程存在性判定为已通过。",
            course_codes=[
                code
                for code in candidate_courses
                if context.catalog_evidence_state == "PARTIAL"
                or current_catalog[code].evidence_state != "VERIFIED"
            ],
            evidence_level="UNKNOWN",
            source_ref=f"catalog:{target_cid}:{context.catalog_evidence_state}",
            curriculum_id=target_cid,
        )

    source_refs = sorted(
        {
            current_catalog[code].source_ref
            for code in candidate_courses
            if current_catalog[code].source_ref
        }
    )
    return RuleIssue(
        rule_id="hard-course-exists",
        code="COURSE_EXISTS",
        status="PASS",
        message=f"全部 {len(candidate_courses)} 门候选课程均存在于当前培养方案 {target_cid} 目录中。",
        course_codes=list(candidate_courses),
        evidence_level="SOURCE_BACKED" if source_refs else "COMPUTED",
        source_ref="; ".join(source_refs) if source_refs else f"catalog:{target_cid}",
        curriculum_id=target_cid,
    )


def _check_already_completed(
    candidate_courses: list[str],
    target_cid: str,
    request: PlanRequest,
) -> RuleIssue:
    """检查项 2：ALREADY_COMPLETED（已修课程排除）。"""
    candidate_set = set(candidate_courses)
    cross_completed: list[str] = []
    cross_completed_codes: list[str] = []
    for comp in request.completed_courses:
        if (
            comp.course_code in candidate_set
            and comp.curriculum_id is not None
            and comp.curriculum_id != target_cid
        ):
            cross_completed.append(f"{comp.course_code}（已修记录所属方案 {comp.curriculum_id}）")
            if comp.course_code not in cross_completed_codes:
                cross_completed_codes.append(comp.course_code)

    completed_map: dict[str, CompletedCourse] = resolve_completed_course_map(
        request.completed_courses
    )

    confirmed_duplicates: list[str] = []
    unconfirmed_declared: list[str] = []

    for code in candidate_courses:
        comp = completed_map.get(code)
        if comp is None:
            continue
        if comp.curriculum_id is not None and comp.curriculum_id != target_cid:
            continue
        if comp.completion_status in ("FAILED", "IN_PROGRESS"):
            continue
        if comp.source_type == "USER_DECLARED" and not comp.confirmed:
            unconfirmed_declared.append(code)
        else:
            confirmed_duplicates.append(code)

    if cross_completed:
        return RuleIssue(
            rule_id="hard-already-completed",
            code="ALREADY_COMPLETED",
            status="FAIL",
            message=(
                f"已修课程记录存在跨方案引用：{', '.join(cross_completed)}，"
                f"与当前培养方案 {target_cid} 不一致。"
            ),
            course_codes=cross_completed_codes,
            evidence_level="COMPUTED",
            source_ref=f"student:{request.student_id}",
            curriculum_id=target_cid,
        )

    if confirmed_duplicates:
        return RuleIssue(
            rule_id="hard-already-completed",
            code="ALREADY_COMPLETED",
            status="FAIL",
            message=(
                f"候选课程中包含已修课程：{', '.join(confirmed_duplicates)}，"
                "不可重复选修（依据学生已修记录）。"
            ),
            course_codes=confirmed_duplicates,
            evidence_level="SOURCE_BACKED",
            source_ref=f"completed_courses:{request.student_id}",
            curriculum_id=target_cid,
        )

    if unconfirmed_declared:
        return RuleIssue(
            rule_id="hard-already-completed",
            code="ALREADY_COMPLETED",
            status="UNKNOWN",
            message=(
                f"候选课程 {', '.join(unconfirmed_declared)} 命中用户声明但未经确认的已修记录，"
                "需先核实成绩单或教务记录后才能判定是否重复修读。"
            ),
            course_codes=unconfirmed_declared,
            evidence_level="USER_DECLARED",
            source_ref=f"user_declared:{request.student_id}",
            curriculum_id=target_cid,
        )

    return RuleIssue(
        rule_id="hard-already-completed",
        code="ALREADY_COMPLETED",
        status="PASS",
        message="候选课程中未包含已修课程。",
        course_codes=list(candidate_courses),
        evidence_level="COMPUTED",
        source_ref=f"completed_courses:{request.student_id}",
        curriculum_id=target_cid,
    )


def _check_prerequisite_met(
    candidate_courses: list[str],
    target_cid: str,
    request: PlanRequest,
    context: CurriculumContext,
) -> RuleIssue:
    """检查项 3：PREREQUISITE_MET（先修课程已满足）。"""
    completed_map: dict[str, CompletedCourse] = resolve_completed_course_map(
        request.completed_courses
    )

    rules_by_course: dict[str, list[PrerequisiteRule]] = {}
    for rule in context.prerequisites:
        rules_by_course.setdefault(rule.course_code, []).append(rule)

    cross_fail_msgs: list[str] = []
    cross_fail_codes: list[str] = []
    unmet_fail_msgs: list[str] = []
    unmet_fail_codes: list[str] = []
    unknown_msgs: list[str] = []
    unknown_codes: list[str] = []
    verified_refs: list[str] = []

    for code in candidate_courses:
        rules = rules_by_course.get(code, [])
        if not rules:
            unknown_codes.append(code)
            unknown_msgs.append(f"{code} 缺少先修规则数据")
            continue

        for rule in rules:
            if rule.curriculum_id != target_cid:
                cross_fail_codes.append(code)
                cross_fail_msgs.append(
                    f"课程 {code} 引用的先修规则 {rule.rule_id} 属于方案 {rule.curriculum_id}"
                )
                continue

            if rule.evidence_state != "VERIFIED":
                unknown_codes.append(code)
                unknown_msgs.append(
                    f"{code} 的先修规则 {rule.rule_id} 处于 {rule.evidence_state} 状态（未核实）"
                )
                continue

            if rule.source_ref and rule.source_ref not in verified_refs:
                verified_refs.append(rule.source_ref)

            missing_reqs: list[str] = []
            in_progress_reqs: list[str] = []
            unconfirmed_reqs: list[str] = []
            for req_code in rule.required_courses:
                comp = completed_map.get(req_code)
                if comp is None or comp.completion_status == "FAILED":
                    missing_reqs.append(req_code)
                elif comp.completion_status == "IN_PROGRESS":
                    in_progress_reqs.append(req_code)
                elif comp.source_type == "USER_DECLARED" and not comp.confirmed:
                    unconfirmed_reqs.append(req_code)

            if missing_reqs:
                unmet_fail_codes.append(code)
                unmet_fail_msgs.append(
                    f"{code} 缺少已通过的已核实先修课：{', '.join(missing_reqs)}（规则 {rule.rule_id}）"
                )
            elif in_progress_reqs:
                unknown_codes.append(code)
                unknown_msgs.append(
                    f"{code} 的先修课 {', '.join(in_progress_reqs)} 正在修读中（IN_PROGRESS），"
                    "能否作为先修依据待核实"
                )
            elif unconfirmed_reqs:
                unknown_codes.append(code)
                unknown_msgs.append(
                    f"{code} 的先修课 {', '.join(unconfirmed_reqs)} 仅为用户声明且未经确认"
                )

    if cross_fail_msgs:
        return RuleIssue(
            rule_id="hard-prerequisite-met",
            code="PREREQUISITE_MET",
            status="FAIL",
            message=(
                f"检测到跨方案先修规则：{'; '.join(cross_fail_msgs)}，"
                f"与当前方案 {target_cid} 不一致。"
            ),
            course_codes=sorted(set(cross_fail_codes)),
            evidence_level="COMPUTED",
            source_ref=f"curriculum:{target_cid}",
            curriculum_id=target_cid,
        )

    if unmet_fail_msgs:
        return RuleIssue(
            rule_id="hard-prerequisite-met",
            code="PREREQUISITE_MET",
            status="FAIL",
            message=f"已核实先修约束未满足：{'; '.join(unmet_fail_msgs)}。",
            course_codes=sorted(set(unmet_fail_codes)),
            evidence_level="SOURCE_BACKED",
            source_ref="; ".join(verified_refs) if verified_refs else f"prereq:{target_cid}",
            curriculum_id=target_cid,
        )

    if unknown_msgs:
        return RuleIssue(
            rule_id="hard-prerequisite-met",
            code="PREREQUISITE_MET",
            status="UNKNOWN",
            message=f"部分先修条件无法判定（不可视为已通过）：{'; '.join(unknown_msgs)}。",
            course_codes=sorted(set(unknown_codes)),
            evidence_level="UNKNOWN",
            source_ref="; ".join(verified_refs) if verified_refs else None,
            curriculum_id=target_cid,
        )

    return RuleIssue(
        rule_id="hard-prerequisite-met",
        code="PREREQUISITE_MET",
        status="PASS",
        message="候选课程对应的已核实先修规则均已满足。",
        course_codes=list(candidate_courses),
        evidence_level="SOURCE_BACKED" if verified_refs else "COMPUTED",
        source_ref="; ".join(verified_refs) if verified_refs else f"prereq:{target_cid}",
        curriculum_id=target_cid,
    )


def _check_time_conflict(
    candidate_courses: list[str],
    target_cid: str,
    context: CurriculumContext,
    selected_offerings: dict[str, str] | None = None,
) -> RuleIssue:
    """检查项 4：TIME_CONFLICT（上课时间不冲突，支持指定教学班选择）。"""
    offerings_by_course: dict[str, list[Offering]] = {}
    for offering in context.offerings:
        offerings_by_course.setdefault(offering.course_code, []).append(offering)

    cross_msgs: list[str] = []
    cross_codes: list[str] = []
    verified_offerings: dict[str, Offering] = {}
    missing_time_codes: list[str] = []

    for code in candidate_courses:
        course_offerings = offerings_by_course.get(code, [])
        same_curriculum = [o for o in course_offerings if o.curriculum_id == target_cid]
        other_curriculum = [o for o in course_offerings if o.curriculum_id != target_cid]

        if other_curriculum:
            cross_codes.append(code)
            cross_msgs.append(
                f"{code} 的教学班 {other_curriculum[0].offering_id} 属于方案 "
                f"{other_curriculum[0].curriculum_id}"
            )
            continue

        valid_verified = [
            o for o in same_curriculum if o.evidence_state == "VERIFIED" and len(o.time_slots) > 0
        ]
        if not valid_verified:
            missing_time_codes.append(code)
            continue

        # 若调用方传入了教学班选择，优先采用指定的已核实教学班；否则保持原逻辑取第一个
        chosen_offering: Offering | None = None
        if selected_offerings and code in selected_offerings:
            target_off_id = selected_offerings[code]
            for off in valid_verified:
                if off.offering_id == target_off_id:
                    chosen_offering = off
                    break
        verified_offerings[code] = chosen_offering or valid_verified[0]

    if cross_msgs:
        return RuleIssue(
            rule_id="hard-time-conflict",
            code="TIME_CONFLICT",
            status="FAIL",
            message=(
                f"检测到跨方案教学班时间数据：{'; '.join(cross_msgs)}，"
                f"与当前方案 {target_cid} 不一致。"
            ),
            course_codes=cross_codes,
            evidence_level="COMPUTED",
            source_ref=f"curriculum:{target_cid}",
            curriculum_id=target_cid,
        )

    verified_codes = [c for c in candidate_courses if c in verified_offerings]
    conflict_details: list[str] = []
    conflict_codes: list[str] = []
    conflict_refs: list[str] = []

    for idx in range(len(verified_codes)):
        code_a = verified_codes[idx]
        off_a = verified_offerings[code_a]
        for jdx in range(idx + 1, len(verified_codes)):
            code_b = verified_codes[jdx]
            off_b = verified_offerings[code_b]
            for slot_a in off_a.time_slots:
                for slot_b in off_b.time_slots:
                    if _slots_overlap(slot_a, slot_b):
                        conflict_details.append(
                            f"{code_a}（{_format_slot(slot_a)}）与 "
                            f"{code_b}（{_format_slot(slot_b)}）时间重叠"
                        )
                        for cc in (code_a, code_b):
                            if cc not in conflict_codes:
                                conflict_codes.append(cc)
                        for ref in (off_a.source_ref, off_b.source_ref):
                            if ref and ref not in conflict_refs:
                                conflict_refs.append(ref)

    if conflict_details:
        return RuleIssue(
            rule_id="hard-time-conflict",
            code="TIME_CONFLICT",
            status="FAIL",
            message=f"已核实的上课时间存在冲突：{'; '.join(conflict_details)}。",
            course_codes=conflict_codes,
            evidence_level="SOURCE_BACKED",
            source_ref="; ".join(conflict_refs) if conflict_refs else f"offerings:{target_cid}",
            curriculum_id=target_cid,
        )

    if missing_time_codes:
        return RuleIssue(
            rule_id="hard-time-conflict",
            code="TIME_CONFLICT",
            status="UNKNOWN",
            message=(
                f"课程 {', '.join(missing_time_codes)} 缺少已核实的教学班上课时间，"
                "当前无法判定是否存在排课重叠（未补全任何默认时间）。"
            ),
            course_codes=missing_time_codes,
            evidence_level="UNKNOWN",
            source_ref=None,
            curriculum_id=target_cid,
        )

    all_refs = sorted(
        {
            verified_offerings[c].source_ref
            for c in verified_codes
            if verified_offerings[c].source_ref
        }
    )
    return RuleIssue(
        rule_id="hard-time-conflict",
        code="TIME_CONFLICT",
        status="PASS",
        message="全部候选课程均具备已核实的上课时间，且各时间段互不重叠。",
        course_codes=list(candidate_courses),
        evidence_level="SOURCE_BACKED" if all_refs else "COMPUTED",
        source_ref="; ".join(all_refs) if all_refs else f"offerings:{target_cid}",
        curriculum_id=target_cid,
    )


def _check_hard_credit_bounds(
    candidate_courses: list[str],
    target_cid: str,
    request: PlanRequest,
    context: CurriculumContext,
) -> RuleIssue | None:
    """检查学生明确标为硬性限制的学分上下限（证据等级 USER_DECLARED）。"""
    hc = request.hard_constraints
    if not hc.credit_bounds_is_hard or (hc.min_credits is None and hc.max_credits is None):
        return None

    credits_by_code = {
        c.course_code: c.credits
        for c in context.courses
        if c.curriculum_id == target_cid
    }
    total_credits = round(
        sum(credits_by_code[c] for c in candidate_courses if c in credits_by_code),
        2,
    )

    if hc.min_credits is not None and total_credits < hc.min_credits:
        return RuleIssue(
            rule_id="hard-credit-bounds",
            code="CREDIT_BOUNDS",
            status="FAIL",
            message=(
                f"候选组合总学分 {total_credits} 低于学生声明的硬性下限 {hc.min_credits} 学分。"
            ),
            course_codes=list(candidate_courses),
            evidence_level="USER_DECLARED",
            source_ref=f"request:{request.request_id}#hard_constraints",
            curriculum_id=target_cid,
        )

    if hc.max_credits is not None and total_credits > hc.max_credits:
        return RuleIssue(
            rule_id="hard-credit-bounds",
            code="CREDIT_BOUNDS",
            status="FAIL",
            message=(
                f"候选组合总学分 {total_credits} 超过学生声明的硬性上限 {hc.max_credits} 学分。"
            ),
            course_codes=list(candidate_courses),
            evidence_level="USER_DECLARED",
            source_ref=f"request:{request.request_id}#hard_constraints",
            curriculum_id=target_cid,
        )

    return RuleIssue(
        rule_id="hard-credit-bounds",
        code="CREDIT_BOUNDS",
        status="PASS",
        message=f"候选组合总学分 {total_credits} 满足学生声明的硬性学分上下限。",
        course_codes=list(candidate_courses),
        evidence_level="USER_DECLARED",
        source_ref=f"request:{request.request_id}#hard_constraints",
        curriculum_id=target_cid,
    )


def check_hard_constraints(
    candidate_courses: list[str],
    request: PlanRequest,
    context: CurriculumContext,
    selected_offerings: dict[str, str] | None = None,
) -> list[RuleIssue]:
    """对一组候选课程执行硬约束检查。

    不传 selected_offerings 时与 D3 行为完全一致；不会修改传入的任何参数。
    """
    target_cid = request.curriculum.curriculum_id
    issues: list[RuleIssue] = []

    if request.curriculum != context.curriculum:
        issues.append(
            RuleIssue(
                rule_id="hard-curriculum-isolation",
                code="CURRICULUM_MISMATCH",
                status="FAIL",
                message=(
                    f"请求方案键（{request.curriculum.curriculum_id}）与上下文方案键"
                    f"（{context.curriculum.curriculum_id}）不一致，违反方案隔离规则。"
                ),
                course_codes=list(candidate_courses),
                evidence_level="COMPUTED",
                source_ref=None,
                curriculum_id=target_cid,
            )
        )

    issues.extend(
        [
            _check_course_exists(candidate_courses, target_cid, context),
            _check_already_completed(candidate_courses, target_cid, request),
            _check_prerequisite_met(candidate_courses, target_cid, request, context),
            _check_time_conflict(
                candidate_courses,
                target_cid,
                context,
                selected_offerings=selected_offerings,
            ),
        ]
    )

    credit_issue = _check_hard_credit_bounds(candidate_courses, target_cid, request, context)
    if credit_issue is not None:
        issues.append(credit_issue)

    # 若学生显式声明了必选课或排除课，同样按 USER_DECLARED 硬约束检查
    hc = request.hard_constraints
    if hc.required_courses:
        missing_required = [c for c in hc.required_courses if c not in candidate_courses]
        if missing_required:
            issues.append(
                RuleIssue(
                    rule_id="hard-required-courses",
                    code="REQUIRED_COURSES",
                    status="FAIL",
                    message=f"候选组合缺少学生声明的必选课程：{', '.join(missing_required)}。",
                    course_codes=missing_required,
                    evidence_level="USER_DECLARED",
                    source_ref=f"request:{request.request_id}#hard_constraints",
                    curriculum_id=target_cid,
                )
            )
    if hc.excluded_courses:
        hit_excluded = [c for c in hc.excluded_courses if c in candidate_courses]
        if hit_excluded:
            issues.append(
                RuleIssue(
                    rule_id="hard-excluded-courses",
                    code="EXCLUDED_COURSES",
                    status="FAIL",
                    message=f"候选组合包含学生声明排除的课程：{', '.join(hit_excluded)}。",
                    course_codes=hit_excluded,
                    evidence_level="USER_DECLARED",
                    source_ref=f"request:{request.request_id}#hard_constraints",
                    curriculum_id=target_cid,
                )
            )

    return issues


def summarize_hard_issues(issues: list[RuleIssue]) -> tuple[bool, bool, int]:
    """汇总硬约束检查结果，返回 (valid, has_unknown, unknown_count)。"""
    has_fail = any(issue.status == "FAIL" for issue in issues)
    unknown_count = sum(1 for issue in issues if issue.status == "UNKNOWN")
    return (not has_fail, unknown_count > 0, unknown_count)

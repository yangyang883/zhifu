"""智辅（PathPilot）规划输入校验与待选课程过滤（D2）。

职责：
1. 校验培养方案键完整性与一致性（方案隔离第一条规则）；
2. 拒绝跨方案课程、先修规则与教学班引用；
3. 对待选课程去重，并剔除已修课程（记入警告而非错误）；
4. 识别缺失或未核实的教学班/上课时间、课程目录与先修规则，记入 unknown_fields，绝不补默认时间；
5. 将已核实数据与模拟数据分开列出，供调用方辨别结论的数据基础。
"""

from __future__ import annotations

from planning.contracts import (
    CurriculumContext,
    CurriculumKey,
    PlanRequest,
    RuleIssue,
    ValidationResult,
    resolve_completed_course_map,
)


def _find_blank_key_fields(key: CurriculumKey) -> list[str]:
    """检查五字段方案键中是否存在纯空白字符串。"""
    blank_fields: list[str] = []
    for field_name in ("major_code", "program_track", "curriculum_id", "curriculum_version"):
        value = getattr(key, field_name)
        if not value or not value.strip():
            blank_fields.append(field_name)
    return blank_fields


def validate_plan_input(
    request: PlanRequest,
    context: CurriculumContext,
) -> ValidationResult:
    """校验规划请求与培养方案上下文，并返回过滤后的待选课程及数据核实清单。

    该函数不会修改传入的 request 与 context 对象。
    """
    errors: list[RuleIssue] = []
    warnings: list[str] = []
    unknown_fields: list[str] = []
    verified_data_items: list[str] = []
    simulated_data_items: list[str] = []

    req_cid = request.curriculum.curriculum_id.strip() or "UNKNOWN_CURRICULUM"
    ctx_cid = context.curriculum.curriculum_id.strip() or "UNKNOWN_CURRICULUM"

    # 1. 记录请求与上下文整体的模拟/核实状态，便于调用方识别模拟数据边界
    if request.is_simulated:
        simulated_data_items.append(f"request:{request.request_id}")
    if context.is_simulated:
        simulated_data_items.append(f"curriculum_context:{ctx_cid}")
    elif context.catalog_evidence_state == "VERIFIED":
        verified_data_items.append(f"curriculum_catalog:{ctx_cid}")

    # 2. 校验方案键完整性与一致性（不完整或不一致直接拒绝）
    req_blanks = _find_blank_key_fields(request.curriculum)
    if req_blanks:
        errors.append(
            RuleIssue(
                rule_id="val-req-curriculum-key-incomplete",
                code="CURRICULUM_KEY_INCOMPLETE",
                status="FAIL",
                message=f"规划请求的培养方案键不完整，空白字段：{', '.join(req_blanks)}。",
                course_codes=[],
                evidence_level="COMPUTED",
                source_ref=None,
                curriculum_id=req_cid,
            )
        )

    ctx_blanks = _find_blank_key_fields(context.curriculum)
    if ctx_blanks:
        errors.append(
            RuleIssue(
                rule_id="val-ctx-curriculum-key-incomplete",
                code="CURRICULUM_KEY_INCOMPLETE",
                status="FAIL",
                message=f"培养方案上下文的方案键不完整，空白字段：{', '.join(ctx_blanks)}。",
                course_codes=[],
                evidence_level="COMPUTED",
                source_ref=None,
                curriculum_id=ctx_cid,
            )
        )

    if request.curriculum != context.curriculum:
        errors.append(
            RuleIssue(
                rule_id="val-curriculum-mismatch",
                code="CURRICULUM_MISMATCH",
                status="FAIL",
                message=(
                    f"规划请求的培养方案键（{request.curriculum.curriculum_id} / "
                    f"{request.curriculum.cohort} / {request.curriculum.major_code}）"
                    f"与上下文方案键（{context.curriculum.curriculum_id} / "
                    f"{context.curriculum.cohort} / {context.curriculum.major_code}）不一致，已拒绝请求。"
                ),
                course_codes=[],
                evidence_level="COMPUTED",
                source_ref=None,
                curriculum_id=req_cid,
            )
        )

    # 3. 校验方案隔离：上下文中的课程、先修规则、教学班及已修记录不得混入其他方案
    for course in context.courses:
        if course.curriculum_id != context.curriculum.curriculum_id:
            errors.append(
                RuleIssue(
                    rule_id=f"val-cross-curriculum-course-{course.course_code}",
                    code="CROSS_CURRICULUM",
                    status="FAIL",
                    message=(
                        f"课程目录中混入跨方案课程 {course.course_code}"
                        f"（所属方案 {course.curriculum_id}，当前请求方案 {req_cid}），整次请求按不合法处理。"
                    ),
                    course_codes=[course.course_code],
                    evidence_level="COMPUTED",
                    source_ref=course.source_ref,
                    curriculum_id=req_cid,
                )
            )

    for rule in context.prerequisites:
        if rule.curriculum_id != context.curriculum.curriculum_id:
            errors.append(
                RuleIssue(
                    rule_id=f"val-cross-curriculum-prereq-{rule.rule_id}",
                    code="CROSS_CURRICULUM",
                    status="FAIL",
                    message=(
                        f"先修规则 {rule.rule_id}（课程 {rule.course_code}）属于其他方案"
                        f" {rule.curriculum_id}，与当前方案 {req_cid} 冲突，整次请求按不合法处理。"
                    ),
                    course_codes=[rule.course_code],
                    evidence_level="COMPUTED",
                    source_ref=rule.source_ref,
                    curriculum_id=req_cid,
                )
            )

    for offering in context.offerings:
        if offering.curriculum_id != context.curriculum.curriculum_id:
            errors.append(
                RuleIssue(
                    rule_id=f"val-cross-curriculum-offering-{offering.offering_id}",
                    code="CROSS_CURRICULUM",
                    status="FAIL",
                    message=(
                        f"教学班 {offering.offering_id}（课程 {offering.course_code}）属于其他方案"
                        f" {offering.curriculum_id}，与当前方案 {req_cid} 冲突，整次请求按不合法处理。"
                    ),
                    course_codes=[offering.course_code],
                    evidence_level="COMPUTED",
                    source_ref=offering.source_ref,
                    curriculum_id=req_cid,
                )
            )

    for comp in request.completed_courses:
        if comp.curriculum_id is not None and comp.curriculum_id != request.curriculum.curriculum_id:
            errors.append(
                RuleIssue(
                    rule_id=f"val-cross-curriculum-completed-{comp.course_code}",
                    code="CROSS_CURRICULUM",
                    status="FAIL",
                    message=(
                        f"已修课程 {comp.course_code} 标注的方案编号为 {comp.curriculum_id}，"
                        f"与当前请求方案 {req_cid} 不一致，整次请求按不合法处理。"
                    ),
                    course_codes=[comp.course_code],
                    evidence_level="COMPUTED",
                    source_ref=None,
                    curriculum_id=req_cid,
                )
            )

    # 4. 建立当前方案的课程索引，并对待选课程去重
    catalog_by_code = {
        c.course_code: c
        for c in context.courses
        if c.curriculum_id == context.curriculum.curriculum_id
    }

    deduped_candidates: list[str] = []
    seen_codes: set[str] = set()
    duplicated_codes: list[str] = []
    for code in request.candidate_courses:
        if code in seen_codes:
            if code not in duplicated_codes:
                duplicated_codes.append(code)
            continue
        seen_codes.add(code)
        deduped_candidates.append(code)

    if duplicated_codes:
        warnings.append(
            f"待选课程中存在重复项，已自动去重并保留首次出现：{', '.join(duplicated_codes)}。"
        )

    # 5. 检查待选课程是否全部存在于当前方案目录中；不存在则直接拒绝并注明课程代码与方案号
    missing_codes = [code for code in deduped_candidates if code not in catalog_by_code]
    for code in missing_codes:
        errors.append(
            RuleIssue(
                rule_id=f"val-course-not-in-curriculum-{code}",
                code="COURSE_NOT_IN_CURRICULUM",
                status="FAIL",
                message=(
                    f"待选课程 {code} 不在当前培养方案（curriculum_id={req_cid}）的课程目录中，"
                    "禁止跨方案替换或忽略，已拒绝请求。"
                ),
                course_codes=[code],
                evidence_level="COMPUTED",
                source_ref=None,
                curriculum_id=req_cid,
            )
        )

    # 5b. 校验必选课程与排除课程的冲突及必选课程在当前方案目录中的存在性
    hc = request.hard_constraints
    excluded_set = set(hc.excluded_courses)
    seen_required: set[str] = set()
    for code in hc.required_courses:
        if code in seen_required:
            continue
        seen_required.add(code)
        if code in excluded_set:
            errors.append(
                RuleIssue(
                    rule_id=f"val-required-excluded-conflict-{code}",
                    code="CONFLICTING_CONSTRAINTS",
                    status="FAIL",
                    message=(
                        f"课程 {code} 同时出现在必选课程（required_courses）和排除课程（excluded_courses）中，"
                        "硬约束自相矛盾，已拒绝请求。"
                    ),
                    course_codes=[code],
                    evidence_level="USER_DECLARED",
                    source_ref=f"request:{request.request_id}#hard_constraints",
                    curriculum_id=req_cid,
                )
            )
        if code not in catalog_by_code and code not in missing_codes:
            errors.append(
                RuleIssue(
                    rule_id=f"val-required-course-not-in-curriculum-{code}",
                    code="COURSE_NOT_IN_CURRICULUM",
                    status="FAIL",
                    message=(
                        f"必选课程 {code} 不在当前培养方案（curriculum_id={req_cid}）的课程目录中，"
                        "禁止跨方案替换或忽略，已拒绝请求。"
                    ),
                    course_codes=[code],
                    evidence_level="COMPUTED",
                    source_ref=None,
                    curriculum_id=req_cid,
                )
            )

    # 6. 仅剔除已确认/核实的已通过（PASSED）课程；未确认的 USER_DECLARED、FAILED、IN_PROGRESS 均不剔除
    completed_by_code = resolve_completed_course_map(request.completed_courses)
    removed_completed: list[str] = []
    unconfirmed_declared_candidates: list[str] = []
    retake_candidates: list[str] = []
    in_progress_candidates: list[str] = []
    filtered_candidates: list[str] = []
    for code in deduped_candidates:
        if code not in catalog_by_code:
            continue
        comp = completed_by_code.get(code)
        is_confirmed_passed = (
            comp is not None
            and comp.completion_status == "PASSED"
            and not (comp.source_type == "USER_DECLARED" and not comp.confirmed)
        )
        if is_confirmed_passed:
            removed_completed.append(code)
        else:
            filtered_candidates.append(code)
            if comp is not None and comp.completion_status == "PASSED":
                unconfirmed_declared_candidates.append(code)
            elif comp is not None and comp.completion_status == "FAILED":
                retake_candidates.append(code)
            elif comp is not None and comp.completion_status == "IN_PROGRESS":
                in_progress_candidates.append(code)

    if removed_completed:
        warnings.append(
            f"待选课程中包含已通过课程，已从待选列表中剔除：{', '.join(removed_completed)}。"
        )
    if unconfirmed_declared_candidates:
        warnings.append(
            f"以下课程仅为用户声明但未确认的已修记录，未从待选列表中剔除（硬约束检查将标为 UNKNOWN）："
            f"{', '.join(unconfirmed_declared_candidates)}。"
        )
    if retake_candidates:
        warnings.append(
            f"以下课程历史修读为未通过（FAILED），允许重修并保留在待选列表：{', '.join(retake_candidates)}。"
        )
    if in_progress_candidates:
        warnings.append(
            f"以下课程当前正在修读（IN_PROGRESS），未从待选列表中剔除：{', '.join(in_progress_candidates)}。"
        )

    # 7. 若过滤后待选课程为空，返回明确结果与原因，不抛出未处理异常
    if not errors and not filtered_candidates:
        if not request.candidate_courses:
            empty_reason = "原始待选课程列表为空，无法进行规划求解。"
        elif removed_completed:
            empty_reason = (
                f"所有待选课程均已修读并被剔除（{', '.join(removed_completed)}），"
                "过滤后待选课程列表为空。"
            )
        else:
            empty_reason = "过滤后待选课程列表为空，无法进行规划求解。"
        errors.append(
            RuleIssue(
                rule_id="val-empty-candidates",
                code="EMPTY_CANDIDATES",
                status="FAIL",
                message=empty_reason,
                course_codes=removed_completed,
                evidence_level="COMPUTED",
                source_ref=None,
                curriculum_id=req_cid,
            )
        )

    # 8. 梳理已核实数据、模拟数据以及无法判断的字段（如缺失/未核实的上课时间）
    offerings_by_code: dict[str, list] = {}
    for offering in context.offerings:
        if offering.curriculum_id == context.curriculum.curriculum_id:
            offerings_by_code.setdefault(offering.course_code, []).append(offering)

    prereqs_by_code: dict[str, list] = {}
    for rule in context.prerequisites:
        if rule.curriculum_id == context.curriculum.curriculum_id:
            prereqs_by_code.setdefault(rule.course_code, []).append(rule)

    if context.catalog_evidence_state != "VERIFIED":
        unknown_fields.append("catalog_evidence_state")

    missing_time_courses: list[str] = []
    for code in filtered_candidates:
        course = catalog_by_code[code]
        if course.is_simulated:
            simulated_data_items.append(f"course:{code}")
        elif course.evidence_state == "VERIFIED":
            verified_data_items.append(f"course:{code}")

        # 核查先修规则数据是否齐备且已核实
        rules = prereqs_by_code.get(code, [])
        if not rules or any(r.evidence_state != "VERIFIED" for r in rules):
            unknown_fields.append(f"prerequisites.{code}")
        elif not context.is_simulated:
            verified_data_items.append(f"prerequisites:{code}")
        else:
            simulated_data_items.append(f"prerequisites:{code}")

        # 核查教学班与上课时间：缺失或未核实时记入 unknown_fields，绝不补默认时间
        course_offerings = offerings_by_code.get(code, [])
        has_verified_schedule = any(
            off.evidence_state == "VERIFIED" and len(off.time_slots) > 0
            for off in course_offerings
        )
        for off in course_offerings:
            if off.is_simulated:
                simulated_data_items.append(f"offering:{off.offering_id}")
            elif off.evidence_state == "VERIFIED" and off.time_slots:
                verified_data_items.append(f"offering:{off.offering_id}")

        if not has_verified_schedule:
            missing_time_courses.append(code)
            unknown_fields.append(f"offerings.{code}.time_slots")

    if missing_time_courses:
        if "TIME_CONFLICT" not in unknown_fields:
            unknown_fields.insert(0, "TIME_CONFLICT")
        warnings.append(
            f"以下课程缺少已核实的教学班或上课时间，时间冲突项将标记为 UNKNOWN（未补默认时间）："
            f"{', '.join(missing_time_courses)}。"
        )

    # 记录已修课程中的核实与模拟状态
    for comp in request.completed_courses:
        if comp.source_type == "SIMULATED":
            simulated_data_items.append(f"completed_course:{comp.course_code}")
        elif comp.source_type == "VERIFIED" or (
            comp.source_type == "USER_DECLARED" and comp.confirmed
        ):
            verified_data_items.append(f"completed_course:{comp.course_code}")
        else:
            unknown_fields.append(f"completed_courses.{comp.course_code}")

    return ValidationResult(
        is_valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        filtered_candidates=filtered_candidates if len(errors) == 0 else [],
        unknown_fields=unknown_fields,
        verified_data_items=verified_data_items,
        simulated_data_items=simulated_data_items,
    )

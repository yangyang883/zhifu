"""智辅（PathPilot）无解解释与最小放宽建议模块（D6 并在 ISSUE-06 中支持两步放宽）。"""

from __future__ import annotations

import copy
import itertools
from collections import Counter

from planning.contracts import (
    CurriculumContext,
    InfeasibilityExplanation,
    PlanRequest,
    PlanResult,
    RelaxationSuggestion,
)
from planning.hard_rules import (
    check_hard_constraints,
    select_non_conflicting_offerings,
)
from planning.solver import MAX_ENUMERATED_COMBINATIONS, solve
from planning.validators import validate_plan_input

# 两步放宽组合试探上限常量：避免待选课程较多时反复求解导致耗时过大
MAX_TWO_STEP_RELAXATION_TRIALS: int = 30


def explain_infeasible(
    result: PlanResult,
    request: PlanRequest,
    context: CurriculumContext,
    max_combinations: int = MAX_ENUMERATED_COMBINATIONS,
) -> InfeasibilityExplanation:
    """汇总无解原因；若因数据缺失无法判定则返回 UNKNOWN。"""
    is_sim = request.is_simulated or context.is_simulated

    if context.catalog_evidence_state == "PENDING" and len(result.candidates) == 0:
        return InfeasibilityExplanation(
            status="UNKNOWN",
            truncated=result.truncated,
            enumerated_count=result.enumerated_count,
            summary="培养方案课程目录处于 PENDING（未核实）状态，缺少判定依据，暂无法下无解结论。",
            failed_check_counts={},
            top_conflict_pairs=[],
            most_involved_courses=[],
            is_simulated=is_sim,
        )

    validation = validate_plan_input(request, context)
    if not validation.is_valid:
        failed_counts = Counter(err.code for err in validation.errors)
        involved = Counter(code for err in validation.errors for code in err.course_codes)
        return InfeasibilityExplanation(
            status="UNSAT",
            truncated=False,
            enumerated_count=0,
            summary="输入校验未通过，未进入组合枚举：" + "；".join(e.message for e in validation.errors),
            failed_check_counts=dict(failed_counts),
            top_conflict_pairs=[],
            most_involved_courses=[c for c, _ in involved.most_common()],
            is_simulated=is_sim,
        )

    target_cid = request.curriculum.curriculum_id
    sorted_courses = sorted(validation.filtered_candidates)

    failed_check_counts: Counter[str] = Counter()
    course_fail_counts: Counter[str] = Counter()
    conflict_pair_counts: Counter[tuple[str, str]] = Counter()

    enumerated = 0
    truncated = result.truncated

    for size in range(1, len(sorted_courses) + 1):
        if enumerated >= max_combinations:
            truncated = True
            break
        for combo_tuple in itertools.combinations(sorted_courses, size):
            if enumerated >= max_combinations:
                truncated = True
                break
            enumerated += 1
            combo = list(combo_tuple)
            selected_offerings, _ = select_non_conflicting_offerings(
                combo,
                target_cid,
                context,
                soft_preferences=request.soft_preferences,
            )
            issues = check_hard_constraints(
                combo,
                request,
                context,
                selected_offerings=selected_offerings,
            )
            for issue in issues:
                if issue.status != "FAIL":
                    continue
                failed_check_counts[issue.code] += 1
                for cc in issue.course_codes:
                    course_fail_counts[cc] += 1
                if issue.code == "TIME_CONFLICT" and len(issue.course_codes) >= 2:
                    for pair in itertools.combinations(sorted(set(issue.course_codes)), 2):
                        conflict_pair_counts[pair] += 1

    top_conflict_pairs = [
        f"{c1} 与 {c2} 已核实上课时间重叠（出现 {cnt} 次）"
        for (c1, c2), cnt in conflict_pair_counts.most_common(5)
    ]
    most_involved_courses = [c for c, _ in course_fail_counts.most_common(5)]

    scope_prefix = (
        f"在已枚举的组合范围内无解（共枚举 {enumerated} 个组合，已触发上限截断）"
        if truncated
        else f"在全部 {enumerated} 个候选组合中无解"
    )
    reason_parts: list[str] = [scope_prefix]
    if failed_check_counts:
        top_checks = "、".join(
            f"{code}({cnt}次)" for code, cnt in failed_check_counts.most_common()
        )
        reason_parts.append(f"导致淘汰的硬约束检查项：{top_checks}")
    if top_conflict_pairs:
        reason_parts.append(f"高频冲突：{top_conflict_pairs[0]}")
    if most_involved_courses:
        reason_parts.append(f"卷入失败最多的课程：{', '.join(most_involved_courses)}")

    return InfeasibilityExplanation(
        status="UNKNOWN" if truncated else "UNSAT",
        truncated=truncated,
        enumerated_count=enumerated,
        summary="；".join(reason_parts) + "。",
        failed_check_counts=dict(failed_check_counts),
        top_conflict_pairs=top_conflict_pairs,
        most_involved_courses=most_involved_courses,
        is_simulated=is_sim,
    )


def _remove_courses_from_request(request: PlanRequest, codes_to_remove: list[str]) -> PlanRequest:
    """在请求深拷贝上移除指定待选与必选课程，绝不触碰校方规则。"""
    remove_set = set(codes_to_remove)
    mod_req = copy.deepcopy(request)
    mod_req.candidate_courses = [c for c in mod_req.candidate_courses if c not in remove_set]
    mod_req.hard_constraints.required_courses = [
        c for c in mod_req.hard_constraints.required_courses if c not in remove_set
    ]
    return mod_req


def suggest_relaxations(
    request: PlanRequest,
    context: CurriculumContext,
    max_combinations: int = MAX_ENUMERATED_COMBINATIONS,
    max_two_step_trials: int = MAX_TWO_STEP_RELAXATION_TRIALS,
    out_notes: list[str] | None = None,
) -> list[RelaxationSuggestion]:
    """生成并经重新求解验证的最小放宽建议（先单步，单步为空再试两步）。"""
    validation = validate_plan_input(request, context)
    if not validation.is_valid:
        if out_notes is not None:
            out_notes.append("输入校验未通过，未进入放宽建议搜索。")
        return []

    target_cid = request.curriculum.curriculum_id
    catalog_by_code = {
        c.course_code: c
        for c in context.courses
        if c.curriculum_id == target_cid
    }
    filtered = sorted(validation.filtered_candidates)
    hc = request.hard_constraints

    single_step_suggestions: list[RelaxationSuggestion] = []

    def _verify_and_append(
        target_list: list[RelaxationSuggestion],
        modified_req: PlanRequest,
        suggestion_id: str,
        step_count: int,
        action_type: str,
        description: str,
        removed_courses_count: int,
        relaxation_magnitude: float,
        target_courses: list[str] | None = None,
        new_min_credits: float | None = None,
        new_max_credits: float | None = None,
    ) -> bool:
        """在副本上重新求解，只有验证产出至少 1 个有效候选时才输出建议。"""
        re_solved = solve(modified_req, context, max_combinations=max_combinations)
        if re_solved.valid_candidate_count >= 1 and len(re_solved.candidates) >= 1:
            target_list.append(
                RelaxationSuggestion(
                    suggestion_id=suggestion_id,
                    step_count=step_count,  # type: ignore[arg-type]
                    action_type=action_type,  # type: ignore[arg-type]
                    description=(
                        f"{description}（验证后可产生 {re_solved.valid_candidate_count} 个有效候选）"
                    ),
                    removed_courses_count=removed_courses_count,
                    relaxation_magnitude=round(relaxation_magnitude, 2),
                    verified_valid_candidate_count=re_solved.valid_candidate_count,
                    target_courses=target_courses or [],
                    new_min_credits=new_min_credits,
                    new_max_credits=new_max_credits,
                )
            )
            return True
        return False

    # === 阶段一：单步放宽搜索 ===
    if hc.credit_bounds_is_hard:
        candidate_credits = sorted(
            {catalog_by_code[c].credits for c in filtered if c in catalog_by_code}
        )
        total_possible_credits = round(
            sum(catalog_by_code[c].credits for c in filtered if c in catalog_by_code),
            2,
        )

        if hc.min_credits is not None and hc.min_credits > 0:
            step_targets = sorted(
                {
                    max(0.0, round(hc.min_credits - delta, 2))
                    for delta in (1.0, 2.0, 3.0, 4.0, hc.min_credits)
                }
                | {c for c in candidate_credits if c < hc.min_credits},
                reverse=True,
            )
            for new_min in step_targets:
                if new_min >= hc.min_credits:
                    continue
                mod_req = copy.deepcopy(request)
                mod_req.hard_constraints.min_credits = new_min
                if _verify_and_append(
                    target_list=single_step_suggestions,
                    modified_req=mod_req,
                    suggestion_id=f"relax-min-credits-{new_min}",
                    step_count=1,
                    action_type="RELAX_CREDIT_MIN",
                    description=f"将学生自声明的硬性学分下限从 {hc.min_credits} 放宽至 {new_min} 学分",
                    removed_courses_count=0,
                    relaxation_magnitude=round(hc.min_credits - new_min, 2),
                    new_min_credits=new_min,
                ):
                    break

        if hc.max_credits is not None and hc.max_credits < total_possible_credits:
            step_targets = sorted(
                {round(hc.max_credits + delta, 2) for delta in (1.0, 2.0, 3.0, 4.0)}
                | {total_possible_credits}
            )
            for new_max in step_targets:
                if new_max <= hc.max_credits:
                    continue
                mod_req = copy.deepcopy(request)
                mod_req.hard_constraints.max_credits = new_max
                if _verify_and_append(
                    target_list=single_step_suggestions,
                    modified_req=mod_req,
                    suggestion_id=f"relax-max-credits-{new_max}",
                    step_count=1,
                    action_type="RELAX_CREDIT_MAX",
                    description=f"将学生自声明的硬性学分上限从 {hc.max_credits} 放宽至 {new_max} 学分",
                    removed_courses_count=0,
                    relaxation_magnitude=round(new_max - hc.max_credits, 2),
                    new_max_credits=new_max,
                ):
                    break

    for req_code in sorted(set(hc.required_courses)):
        mod_req = copy.deepcopy(request)
        mod_req.hard_constraints.required_courses = [
            c for c in mod_req.hard_constraints.required_courses if c != req_code
        ]
        _verify_and_append(
            target_list=single_step_suggestions,
            modified_req=mod_req,
            suggestion_id=f"remove-required-{req_code}",
            step_count=1,
            action_type="REMOVE_REQUIRED_COURSE",
            description=f"本学期暂不修必选课程 {req_code}（取消其必选限制）",
            removed_courses_count=1,
            relaxation_magnitude=0.0,
            target_courses=[req_code],
        )

    if len(filtered) > 1:
        for code in filtered:
            mod_req = _remove_courses_from_request(request, [code])
            _verify_and_append(
                target_list=single_step_suggestions,
                modified_req=mod_req,
                suggestion_id=f"remove-candidate-{code}",
                step_count=1,
                action_type="REMOVE_CANDIDATE_COURSE",
                description=f"本学期暂不修课程 {code}（从待选课程中移除）",
                removed_courses_count=1,
                relaxation_magnitude=0.0,
                target_courses=[code],
            )

    if single_step_suggestions:
        single_step_suggestions.sort(
            key=lambda item: (
                item.step_count,
                item.removed_courses_count,
                item.relaxation_magnitude,
                item.suggestion_id,
            )
        )
        return single_step_suggestions

    # === 阶段二：单步为空时尝试两步组合放宽（受上限常量限制） ===
    two_step_suggestions: list[RelaxationSuggestion] = []
    trials = 0

    if hc.credit_bounds_is_hard and (hc.min_credits is not None or hc.max_credits is not None):
        removable_pool = sorted(set(hc.required_courses) | set(filtered))
        for code in removable_pool:
            if trials >= max_two_step_trials:
                break
            remaining_after = [c for c in filtered if c != code]
            if not remaining_after:
                continue

            if hc.min_credits is not None and hc.min_credits > 0:
                delta_cr = catalog_by_code[code].credits if code in catalog_by_code else hc.min_credits
                new_min = max(0.0, round(hc.min_credits - delta_cr, 2))
                if new_min == hc.min_credits:
                    new_min = 0.0
                mod_req = _remove_courses_from_request(request, [code])
                mod_req.hard_constraints.min_credits = new_min
                trials += 1
                _verify_and_append(
                    target_list=two_step_suggestions,
                    modified_req=mod_req,
                    suggestion_id=f"two-step-min-{new_min}-drop-{code}",
                    step_count=2,
                    action_type="RELAX_CREDIT_AND_REMOVE_COURSE",
                    description=(
                        f"本学期暂不修课程 {code}，同时将硬性学分下限从 {hc.min_credits} 放宽至 {new_min} 学分"
                    ),
                    removed_courses_count=1,
                    relaxation_magnitude=round(hc.min_credits - new_min, 2),
                    target_courses=[code],
                    new_min_credits=new_min,
                )

            if trials >= max_two_step_trials:
                break

            if hc.max_credits is not None:
                delta_cr = catalog_by_code[code].credits if code in catalog_by_code else 3.0
                new_max = round(hc.max_credits + max(delta_cr, 3.0), 2)
                mod_req = _remove_courses_from_request(request, [code])
                mod_req.hard_constraints.max_credits = new_max
                trials += 1
                _verify_and_append(
                    target_list=two_step_suggestions,
                    modified_req=mod_req,
                    suggestion_id=f"two-step-max-{new_max}-drop-{code}",
                    step_count=2,
                    action_type="RELAX_CREDIT_AND_REMOVE_COURSE",
                    description=(
                        f"本学期暂不修课程 {code}，同时将硬性学分上限从 {hc.max_credits} 放宽至 {new_max} 学分"
                    ),
                    removed_courses_count=1,
                    relaxation_magnitude=round(new_max - hc.max_credits, 2),
                    target_courses=[code],
                    new_max_credits=new_max,
                )

    if len(hc.required_courses) >= 2:
        for pair in itertools.combinations(sorted(set(hc.required_courses)), 2):
            if trials >= max_two_step_trials:
                break
            mod_req = copy.deepcopy(request)
            mod_req.hard_constraints.required_courses = [
                c for c in mod_req.hard_constraints.required_courses if c not in pair
            ]
            trials += 1
            _verify_and_append(
                target_list=two_step_suggestions,
                modified_req=mod_req,
                suggestion_id=f"two-step-drop-req-{pair[0]}-{pair[1]}",
                step_count=2,
                action_type="REMOVE_TWO_CANDIDATE_COURSES",
                description=f"本学期暂不修必选课程 {pair[0]} 与 {pair[1]}（取消两门必选限制）",
                removed_courses_count=2,
                relaxation_magnitude=0.0,
                target_courses=list(pair),
            )

    if len(filtered) >= 3:
        for pair in itertools.combinations(filtered, 2):
            if trials >= max_two_step_trials:
                break
            mod_req = _remove_courses_from_request(request, list(pair))
            trials += 1
            _verify_and_append(
                target_list=two_step_suggestions,
                modified_req=mod_req,
                suggestion_id=f"two-step-drop-{pair[0]}-{pair[1]}",
                step_count=2,
                action_type="REMOVE_TWO_CANDIDATE_COURSES",
                description=f"本学期暂不修课程 {pair[0]} 与 {pair[1]}（从待选课程中移除两门课）",
                removed_courses_count=2,
                relaxation_magnitude=0.0,
                target_courses=list(pair),
            )

    if two_step_suggestions:
        two_step_suggestions.sort(
            key=lambda item: (
                item.step_count,
                item.removed_courses_count,
                item.relaxation_magnitude,
                item.suggestion_id,
            )
        )
        return two_step_suggestions

    if out_notes is not None:
        out_notes.append(
            f"已尝试单步放宽和两步放宽（两步共试探 {trials} 组，上限 {max_two_step_trials}），"
            "均未找到满足已核实硬约束的有效候选方案。"
        )
    return []

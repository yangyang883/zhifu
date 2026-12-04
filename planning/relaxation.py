"""智辅（PathPilot）无解解释与最小放宽建议模块（D6）。

职责：
1. explain_infeasible(result, request, context)：
   - 仅在枚举完成后没有任何无 FAIL 候选时判定无解；
   - 数据缺失导致无法下结论（如课程目录处于 PENDING）时返回 UNKNOWN，不输出无解；
   - 若枚举被截断，结论严格写为“在已枚举的组合范围内无解”，不写成整体无解；
   - 汇总淘汰最多的检查项、最常见冲突对与卷入失败最多的课程。
2. suggest_relaxations(request, context)：
   - 仅针对可放宽条件提出建议（去掉某门待选/必选课、放宽学生自声明的硬性学分上下限）；
   - 对校方先修规则导致的失败，只建议“不修这门课”，绝不建议跳过先修；
   - 每条建议均在副本上重新调用 solve() 验证，必须产出至少 1 个有效候选才输出；
   - 按改动从小到大排序（先看去掉的课程数，再看学分放宽幅度）。
"""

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


def explain_infeasible(
    result: PlanResult,
    request: PlanRequest,
    context: CurriculumContext,
    max_combinations: int = MAX_ENUMERATED_COMBINATIONS,
) -> InfeasibilityExplanation:
    """汇总无解原因；若因数据缺失无法判定则返回 UNKNOWN。"""
    is_sim = request.is_simulated or context.is_simulated

    # 数据缺失（例如课程目录处于 PENDING）导致无法下结论时，返回 UNKNOWN 而非无解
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
        involved = Counter(
            code for err in validation.errors for code in err.course_codes
        )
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
            selected_offerings, _ = select_non_conflicting_offerings(combo, target_cid, context)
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
        status="UNSAT",
        truncated=truncated,
        enumerated_count=enumerated,
        summary="；".join(reason_parts) + "。",
        failed_check_counts=dict(failed_check_counts),
        top_conflict_pairs=top_conflict_pairs,
        most_involved_courses=most_involved_courses,
        is_simulated=is_sim,
    )


def suggest_relaxations(
    request: PlanRequest,
    context: CurriculumContext,
    max_combinations: int = MAX_ENUMERATED_COMBINATIONS,
) -> list[RelaxationSuggestion]:
    """生成并经重新求解验证的最小放宽建议，按改动从小到大排序。

    不修改传入的 request 与 context。
    """
    validation = validate_plan_input(request, context)
    if not validation.is_valid:
        return []

    target_cid = request.curriculum.curriculum_id
    catalog_by_code = {
        c.course_code: c
        for c in context.courses
        if c.curriculum_id == target_cid
    }
    filtered = list(validation.filtered_candidates)
    hc = request.hard_constraints

    suggestions: list[RelaxationSuggestion] = []

    def _verify_and_record(
        modified_req: PlanRequest,
        suggestion_id: str,
        action_type: str,
        description: str,
        removed_courses_count: int,
        relaxation_magnitude: float,
        target_courses: list[str] | None = None,
        new_min_credits: float | None = None,
        new_max_credits: float | None = None,
    ) -> None:
        """在副本上重新求解，只有验证产出至少 1 个有效候选时才输出建议。"""
        re_solved = solve(modified_req, context, max_combinations=max_combinations)
        if re_solved.valid_candidate_count >= 1 and len(re_solved.candidates) >= 1:
            suggestions.append(
                RelaxationSuggestion(
                    suggestion_id=suggestion_id,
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

    # 1. 放宽学生自己声明的硬性学分上下限（去掉课程数为 0，改动最小）
    if hc.credit_bounds_is_hard:
        candidate_credits = sorted(
            {catalog_by_code[c].credits for c in filtered if c in catalog_by_code}
        )
        total_possible_credits = round(
            sum(catalog_by_code[c].credits for c in filtered if c in catalog_by_code),
            2,
        )

        # 尝试降低硬性学分下限（仅试探合理步长，不跳过任何校方规则）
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
                re_solved = solve(mod_req, context, max_combinations=max_combinations)
                if re_solved.valid_candidate_count >= 1:
                    delta = round(hc.min_credits - new_min, 2)
                    suggestions.append(
                        RelaxationSuggestion(
                            suggestion_id=f"relax-min-credits-{new_min}",
                            action_type="RELAX_CREDIT_MIN",
                            description=(
                                f"将学生自声明的硬性学分下限从 {hc.min_credits} 放宽至 {new_min} 学分"
                                f"（验证后可产生 {re_solved.valid_candidate_count} 个有效候选）"
                            ),
                            removed_courses_count=0,
                            relaxation_magnitude=delta,
                            verified_valid_candidate_count=re_solved.valid_candidate_count,
                            new_min_credits=new_min,
                        )
                    )
                    break

        # 尝试提高硬性学分上限
        if hc.max_credits is not None and hc.max_credits < total_possible_credits:
            step_targets = sorted(
                {
                    round(hc.max_credits + delta, 2)
                    for delta in (1.0, 2.0, 3.0, 4.0)
                }
                | {total_possible_credits}
            )
            for new_max in step_targets:
                if new_max <= hc.max_credits:
                    continue
                mod_req = copy.deepcopy(request)
                mod_req.hard_constraints.max_credits = new_max
                re_solved = solve(mod_req, context, max_combinations=max_combinations)
                if re_solved.valid_candidate_count >= 1:
                    delta = round(new_max - hc.max_credits, 2)
                    suggestions.append(
                        RelaxationSuggestion(
                            suggestion_id=f"relax-max-credits-{new_max}",
                            action_type="RELAX_CREDIT_MAX",
                            description=(
                                f"将学生自声明的硬性学分上限从 {hc.max_credits} 放宽至 {new_max} 学分"
                                f"（验证后可产生 {re_solved.valid_candidate_count} 个有效候选）"
                            ),
                            removed_courses_count=0,
                            relaxation_magnitude=delta,
                            verified_valid_candidate_count=re_solved.valid_candidate_count,
                            new_max_credits=new_max,
                        )
                    )
                    break

    # 2. 若学生显式声明了必选课导致冲突或先修未满足，尝试取消单门必选要求（不跳过先修，仅建议不修该课）
    for req_code in sorted(set(hc.required_courses)):
        mod_req = copy.deepcopy(request)
        mod_req.hard_constraints.required_courses = [
            c for c in mod_req.hard_constraints.required_courses if c != req_code
        ]
        _verify_and_record(
            modified_req=mod_req,
            suggestion_id=f"remove-required-{req_code}",
            action_type="REMOVE_REQUIRED_COURSE",
            description=f"本学期暂不修必选课程 {req_code}（取消其必选限制）",
            removed_courses_count=1,
            relaxation_magnitude=0.0,
            target_courses=[req_code],
        )

    # 3. 尝试从待选课程中去掉单门课程（例如去掉先修未满足或冲突课程）
    if len(filtered) > 1:
        for code in sorted(filtered):
            mod_req = copy.deepcopy(request)
            mod_req.candidate_courses = [c for c in mod_req.candidate_courses if c != code]
            mod_req.hard_constraints.required_courses = [
                c for c in mod_req.hard_constraints.required_courses if c != code
            ]
            _verify_and_record(
                modified_req=mod_req,
                suggestion_id=f"remove-candidate-{code}",
                action_type="REMOVE_CANDIDATE_COURSE",
                description=f"本学期暂不修课程 {code}（从待选课程中移除）",
                removed_courses_count=1,
                relaxation_magnitude=0.0,
                target_courses=[code],
            )

    # 按改动从小到大排序：先看去掉的课程数量，再看放宽幅度，最后按 suggestion_id 稳定排序
    suggestions.sort(
        key=lambda item: (
            item.removed_courses_count,
            item.relaxation_magnitude,
            item.suggestion_id,
        )
    )
    return suggestions

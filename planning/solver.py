"""智辅（PathPilot）真实候选枚举求解器（D4 并在 ISSUE-02/ISSUE-03 中优化排序与截断）。"""

from __future__ import annotations

import itertools

from planning.contracts import (
    CurriculumContext,
    PlanCandidate,
    PlanRequest,
    PlanResult,
)
from planning.hard_rules import (
    check_hard_constraints,
    select_non_conflicting_offerings,
    summarize_hard_issues,
)
from planning.score import score_candidate
from planning.validators import validate_plan_input

MAX_ENUMERATED_COMBINATIONS: int = 20_000


def _build_ab_diff_summary(combo_a: list[str], combo_b: list[str]) -> str:
    """生成 B 方案相对 A 方案的课程增减差异说明。"""
    set_a = set(combo_a)
    set_b = set(combo_b)
    added = sorted(set_b - set_a)
    removed = sorted(set_a - set_b)
    parts: list[str] = []
    if added:
        parts.append(f"多了 {', '.join(added)}")
    if removed:
        parts.append(f"少了 {', '.join(removed)}")
    if not parts:
        return "方案 B 与方案 A 课程组合相同。"
    return f"方案 B 相比方案 A：{'，'.join(parts)}。"


def _estimate_target_course_count(
    sorted_courses: list[str],
    credits_by_code: dict[str, float],
    target_credits: float,
    min_count: int = 1,
) -> int:
    """根据目标学分与待选课程平均学分估算最接近的课程数 k_est。

    估算方法：avg_credits = sum(待选课程学分) / len(待选课程)，
    k_est = round(target_credits / avg_credits) 并截断到 [min_count, n]；平均学分为 0 时回退为 min_count。
    """
    n = len(sorted_courses)
    if n == 0:
        return 0
    if target_credits <= 0 and min_count == 0:
        return 0
    if n == 1:
        if min_count == 0:
            avg_credits = credits_by_code.get(sorted_courses[0], 0.0)
            if avg_credits <= 0:
                return 0
            return max(0, min(1, round(target_credits / avg_credits)))
        return 1
    avg_credits = sum(credits_by_code.get(c, 0.0) for c in sorted_courses) / n
    if avg_credits <= 0:
        return min_count
    k_est = round(target_credits / avg_credits)
    return max(min_count, min(n, k_est))


def _build_size_order_from_center(n: int, center: int, min_size: int = 1) -> list[int]:
    """从中心课程数 center 向更多和更少两个方向在 [min_size, n] 内交替展开。"""
    order: list[int] = [center]
    total_sizes = n - min_size + 1
    step = 1
    while len(order) < total_sizes:
        if center + step <= n:
            order.append(center + step)
        if center - step >= min_size:
            order.append(center - step)
        step += 1
    return order


def _enumerate_with_hard_credit_pruning(
    sorted_courses: list[str],
    credits_by_code: dict[str, float],
    min_credits: float | None,
    max_credits: float | None,
    max_combinations: int,
) -> tuple[list[list[str]], bool, dict[int, bool]]:
    """带硬性学分上下限前瞻剪枝的组合生成器（确定超范围的组合不生成也不计入枚举数）。"""
    n = len(sorted_courses)
    course_credits = [credits_by_code.get(c, 0.0) for c in sorted_courses]
    suffix_max = [0.0] * (n + 1)
    for i in range(n - 1, -1, -1):
        suffix_max[i] = round(suffix_max[i + 1] + course_credits[i], 6)

    generated: list[list[str]] = []
    truncated = False
    size_completion: dict[int, bool] = {size: False for size in range(1, n + 1)}

    for target_size in range(1, n + 1):
        if truncated:
            break
        completed_this_size = True

        def _dfs(
            start_idx: int,
            current: list[str],
            current_credits: float,
            size_limit: int = target_size,
        ) -> None:
            nonlocal truncated, completed_this_size
            if truncated:
                return
            needed = size_limit - len(current)
            if needed == 0:
                if min_credits is not None and current_credits < min_credits:
                    return
                if max_credits is not None and current_credits > max_credits:
                    return
                if len(generated) >= max_combinations:
                    truncated = True
                    completed_this_size = False
                    return
                generated.append(list(current))
                return
            if n - start_idx < needed:
                return
            if max_credits is not None and current_credits > max_credits:
                return
            if min_credits is not None and current_credits + suffix_max[start_idx] < min_credits:
                return
            for idx in range(start_idx, n - needed + 1):
                next_credits = round(current_credits + course_credits[idx], 6)
                if max_credits is not None and next_credits > max_credits:
                    continue
                if min_credits is not None and next_credits + suffix_max[idx + 1] < min_credits:
                    continue
                current.append(sorted_courses[idx])
                _dfs(idx + 1, current, next_credits)
                current.pop()
                if truncated:
                    return

        _dfs(0, [], 0.0)
        if completed_this_size and not truncated:
            size_completion[target_size] = True

    return generated, truncated, size_completion


def solve(
    request: PlanRequest,
    context: CurriculumContext,
    max_combinations: int = MAX_ENUMERATED_COMBINATIONS,
    *, goal_courses: frozenset[str] = frozenset(),
    goal_order: tuple[str, ...] = (), gap_groups: frozenset[str] = frozenset(),
) -> PlanResult:
    """D4 真实候选枚举求解入口。不会修改传入的 request 与 context。"""
    validation = validate_plan_input(request, context)
    if not validation.is_valid:
        return PlanResult(
            request_id=request.request_id,
            student_id=request.student_id,
            curriculum=request.curriculum,
            solver_mode="ENUMERATE",
            status="INVALID",
            candidates=[],
            errors=validation.errors,
            warnings=validation.warnings,
            truncated=False,
            enumerated_count=0,
            valid_candidate_count=0,
            is_simulated=request.is_simulated or context.is_simulated,
        )

    target_cid = request.curriculum.curriculum_id
    catalog_by_code = {
        c.course_code: c for c in context.courses if c.curriculum_id == target_cid
    }
    credits_by_code = {code: c.credits for code, c in catalog_by_code.items()}

    # Preserve existing scores. The advisory ranking influences bounded enumeration
    # and breaks ties only within equally feasible, equally preferred combinations.
    priority = {code: len(goal_order)-i for i, code in enumerate(goal_order) if code in goal_courses}
    gaps = {code for code, course in catalog_by_code.items() if course.course_group in gap_groups}
    sorted_courses = sorted(validation.filtered_candidates,
                            key=lambda c: (c not in goal_courses, -priority.get(c, 0), c not in gaps, c))
    hc = request.hard_constraints
    excluded_set = set(hc.excluded_courses)
    required_set = set(hc.required_courses)
    has_hard_credit_bounds = bool(
        hc.credit_bounds_is_hard and (hc.min_credits is not None or hc.max_credits is not None)
    )

    # 枚举前置剪枝：先排除 excluded_courses，并将 required_courses 固定为组合底座，避免无效组合消耗截断额度
    sorted_set = set(sorted_courses)
    required_unsatisfiable = bool(
        required_set and (not required_set.issubset(sorted_set) or bool(required_set & excluded_set))
    )
    fixed_courses = sorted(required_set) if not required_unsatisfiable else []
    fixed_count = len(fixed_courses)
    fixed_credits = round(sum(credits_by_code.get(c, 0.0) for c in fixed_courses), 6)
    optional_courses = (
        [c for c in sorted_courses if c not in excluded_set and c not in required_set]
        if not required_unsatisfiable
        else []
    )
    opt_n = len(optional_courses)
    min_total_size = fixed_count if fixed_count > 0 else (1 if opt_n > 0 else 0)
    max_total_size = fixed_count + opt_n

    warnings = list(validation.warnings)
    combos_to_evaluate: list[list[str]] = []
    truncated = False
    size_completion: dict[int, bool] = (
        {size: False for size in range(min_total_size, max_total_size + 1)}
        if max_total_size > 0
        else {}
    )

    if required_unsatisfiable or max_total_size == 0:
        enumeration_strategy = (
            "HARD_CREDIT_PRUNED"
            if has_hard_credit_bounds
            else (
                "TARGET_CREDIT_CENTERED"
                if request.soft_preferences.target_credits is not None
                else "SIZE_ASC"
            )
        )
        enumeration_note = "必选或排除约束已使可选空间为空，无需枚举无效组合。"
    elif has_hard_credit_bounds:
        enumeration_strategy = "HARD_CREDIT_PRUNED"
        enumeration_note = "请求带有硬性学分上下限，已在枚举过程中按必选/排除约束与剩余最大可提供学分剪枝，超范围组合不计入枚举数。"
        rem_min = None if hc.min_credits is None else round(hc.min_credits - fixed_credits, 6)
        rem_max = None if hc.max_credits is None else round(hc.max_credits - fixed_credits, 6)
        if rem_max is not None and rem_max < 0:
            size_completion = {size: True for size in size_completion}
        else:
            if fixed_count > 0:
                if (rem_min is None or rem_min <= 0) and (rem_max is None or rem_max >= 0):
                    if len(combos_to_evaluate) >= max_combinations:
                        truncated = True
                    else:
                        combos_to_evaluate.append(list(fixed_courses))
                        size_completion[fixed_count] = True
                else:
                    size_completion[fixed_count] = True

            if opt_n > 0 and not truncated:
                opt_min = max(0.0, rem_min) if rem_min is not None else None
                opt_combos, opt_truncated, opt_completion = _enumerate_with_hard_credit_pruning(
                    sorted_courses=optional_courses,
                    credits_by_code=credits_by_code,
                    min_credits=opt_min,
                    max_credits=rem_max,
                    max_combinations=max_combinations - len(combos_to_evaluate),
                )
                for opt_combo in opt_combos:
                    combos_to_evaluate.append(
                        sorted(fixed_courses + opt_combo) if fixed_count > 0 else opt_combo
                    )
                truncated = opt_truncated
                for opt_sz, done in opt_completion.items():
                    size_completion[fixed_count + opt_sz] = done
    elif request.soft_preferences.target_credits is not None:
        min_opt_size = 0 if fixed_count > 0 else 1
        rem_target = round(request.soft_preferences.target_credits - fixed_credits, 6)
        if opt_n == 0:
            k_est = fixed_count
            size_order = [fixed_count]
            opt_size_order = [0]
        else:
            opt_k_est = _estimate_target_course_count(
                optional_courses,
                credits_by_code,
                rem_target,
                min_count=min_opt_size,
            )
            opt_size_order = _build_size_order_from_center(opt_n, opt_k_est, min_size=min_opt_size)
            k_est = fixed_count + opt_k_est
            size_order = [fixed_count + sz for sz in opt_size_order]
        enumeration_strategy = "TARGET_CREDIT_CENTERED"
        enumeration_note = (
            f"按目标学分（{request.soft_preferences.target_credits} 学分）估算优先课程数 k={k_est}，"
            f"按课程数顺序 {size_order} 向两侧展开枚举。"
        )
        for opt_size in opt_size_order:
            if truncated:
                break
            completed_this_size = True
            for combo_tuple in itertools.combinations(optional_courses, opt_size):
                if len(combos_to_evaluate) >= max_combinations:
                    truncated = True
                    completed_this_size = False
                    break
                combos_to_evaluate.append(
                    sorted(fixed_courses + list(combo_tuple)) if fixed_count > 0 else list(combo_tuple)
                )
            if completed_this_size and not truncated:
                size_completion[fixed_count + opt_size] = True
    else:
        enumeration_strategy = "SIZE_ASC"
        enumeration_note = "请求既无硬性学分上下限也无目标学分，保持从最少到全部可选课程的升序枚举。"
        min_opt_size = 0 if fixed_count > 0 else 1
        for opt_size in range(min_opt_size, opt_n + 1):
            if truncated:
                break
            completed_this_size = True
            for combo_tuple in itertools.combinations(optional_courses, opt_size):
                if len(combos_to_evaluate) >= max_combinations:
                    truncated = True
                    completed_this_size = False
                    break
                combos_to_evaluate.append(
                    sorted(fixed_courses + list(combo_tuple)) if fixed_count > 0 else list(combo_tuple)
                )
            if completed_this_size and not truncated:
                size_completion[fixed_count + opt_size] = True

    enumerated_count = len(combos_to_evaluate)
    valid_candidates: list[PlanCandidate] = []

    for combo in combos_to_evaluate:
        if hc.required_courses and any(c not in combo for c in hc.required_courses):
            continue
        if hc.excluded_courses and any(c in combo for c in hc.excluded_courses):
            continue

        total_credits = round(sum(credits_by_code.get(c, 0.0) for c in combo), 2)
        selected_offerings, _ = select_non_conflicting_offerings(
            combo, target_cid, context, soft_preferences=request.soft_preferences
        )
        hard_issues = check_hard_constraints(
            combo, request, context, selected_offerings=selected_offerings
        )
        valid, has_unknown, unknown_count = summarize_hard_issues(hard_issues)
        if not valid:
            continue

        evidence_refs = sorted({issue.source_ref for issue in hard_issues if issue.source_ref})
        candidate = PlanCandidate(
            candidate_id=f"{request.request_id}-CAND-{len(valid_candidates) + 1:04d}",
            course_codes=combo,
            total_credits=total_credits,
            valid=True,
            has_unknown=has_unknown,
            unknown_count=unknown_count,
            hard_issues=hard_issues,
            selected_offerings=selected_offerings,
            evidence_refs=evidence_refs,
            label="CANDIDATE",
            is_simulated=request.is_simulated or context.is_simulated,
        )

        score_detail = score_candidate(candidate, request, context)
        soft_score_dict = {"total": score_detail.total_score, **score_detail.item_scores}
        candidate = candidate.model_copy(
            update={
                "soft_score": soft_score_dict,
                "soft_score_detail": score_detail,
                "unmet_preferences": score_detail.unmet_preferences,
            }
        )
        valid_candidates.append(candidate)

    if truncated:
        warnings.append(
            f"组合总数超过上限（{max_combinations}），已停止枚举，实际枚举了 {enumerated_count} 个组合。"
        )

    valid_candidates.sort(
        key=lambda cand: (
            -(cand.soft_score_detail.total_score if cand.soft_score_detail else 0.0),
            len(cand.soft_score_detail.unknown_items) if cand.soft_score_detail else 0,
            -len(goal_courses.intersection(cand.course_codes)),
            -sum(priority.get(c, 0) for c in cand.course_codes),
            -len(gaps.intersection(cand.course_codes)),
            -cand.total_credits,
            tuple(cand.course_codes),
        )
    )

    total_valid = len(valid_candidates)
    is_sim = request.is_simulated or context.is_simulated

    if total_valid == 0:
        from planning.relaxation import explain_infeasible

        empty_result = PlanResult(
            request_id=request.request_id,
            student_id=request.student_id,
            curriculum=request.curriculum,
            solver_mode="ENUMERATE",
            status="UNSAT",
            candidates=[],
            errors=[],
            warnings=warnings,
            truncated=truncated,
            enumerated_count=enumerated_count,
            valid_candidate_count=0,
            enumeration_strategy=enumeration_strategy,
            enumeration_note=enumeration_note,
            size_completion=size_completion,
            insufficiency_reason=None,
            is_simulated=is_sim,
        )
        infeasibility = explain_infeasible(
            empty_result, request, context, max_combinations=max_combinations
        )
        return empty_result.model_copy(
            update={
                "status": "UNKNOWN" if infeasibility.status == "UNKNOWN" else "UNSAT",
                "truncated": infeasibility.truncated,
                "infeasibility_reason": infeasibility.summary,
                "infeasibility_detail": infeasibility,
            }
        )

    if total_valid == 1:
        cand_a = valid_candidates[0].model_copy(
            update={
                "candidate_id": f"{request.request_id}-PLAN-A",
                "label": "PLAN-A",
                "diff_summary": "仅找到 1 个有效候选方案，无方案 B 可对比。",
            }
        )
        return PlanResult(
            request_id=request.request_id,
            student_id=request.student_id,
            curriculum=request.curriculum,
            solver_mode="ENUMERATE",
            status="INSUFFICIENT_CANDIDATES",
            candidates=[cand_a],
            errors=[],
            warnings=warnings,
            truncated=truncated,
            enumerated_count=enumerated_count,
            valid_candidate_count=1,
            enumeration_strategy=enumeration_strategy,
            enumeration_note=enumeration_note,
            size_completion=size_completion,
            insufficiency_reason="仅找到 1 个满足已核实硬约束的有效候选方案，不足 2 个（未使用含 FAIL 的组合凑数）。",
            is_simulated=is_sim,
        )

    best_a = valid_candidates[0]
    set_a = set(best_a.course_codes)
    best_b = next(
        (cand for cand in valid_candidates[1:] if set(cand.course_codes) != set_a),
        None,
    )

    if best_b is None:
        cand_a = best_a.model_copy(
            update={
                "candidate_id": f"{request.request_id}-PLAN-A",
                "label": "PLAN-A",
                "diff_summary": "有效候选的课程组合均相同，无法构造差异化方案 B。",
            }
        )
        return PlanResult(
            request_id=request.request_id,
            student_id=request.student_id,
            curriculum=request.curriculum,
            solver_mode="ENUMERATE",
            status="INSUFFICIENT_CANDIDATES",
            candidates=[cand_a],
            errors=[],
            warnings=warnings,
            truncated=truncated,
            enumerated_count=enumerated_count,
            valid_candidate_count=total_valid,
            enumeration_strategy=enumeration_strategy,
            enumeration_note=enumeration_note,
            size_completion=size_completion,
            insufficiency_reason="所有有效候选课程组合完全相同，无法生成差异化 B 方案。",
            is_simulated=is_sim,
        )

    diff_text = _build_ab_diff_summary(best_a.course_codes, best_b.course_codes)
    cand_a = best_a.model_copy(
        update={
            "candidate_id": f"{request.request_id}-PLAN-A",
            "label": "PLAN-A",
            "diff_summary": diff_text,
        }
    )
    cand_b = best_b.model_copy(
        update={
            "candidate_id": f"{request.request_id}-PLAN-B",
            "label": "PLAN-B",
            "diff_summary": diff_text,
        }
    )

    return PlanResult(
        request_id=request.request_id,
        student_id=request.student_id,
        curriculum=request.curriculum,
        solver_mode="ENUMERATE",
        status="OK",
        candidates=[cand_a, cand_b],
        errors=[],
        warnings=warnings,
        truncated=truncated,
        enumerated_count=enumerated_count,
        valid_candidate_count=total_valid,
        enumeration_strategy=enumeration_strategy,
        enumeration_note=enumeration_note,
        size_completion=size_completion,
        is_simulated=is_sim,
    )

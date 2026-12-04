"""智辅（PathPilot）真实候选枚举求解器（D4 并在第三批修复截断偏差与硬性学分剪枝）。

职责：
1. 先调用 validate_plan_input 校验输入与方案隔离，不通过直接返回带错误的 PlanResult；
2. 枚举策略分为三类，且在结果中写明各个课程数（size）是否完整枚举：
   - 带有硬性学分上下限（credit_bounds_is_hard=True）时，按已选学分与剩余课程最大可提供学分做分支剪枝，
     确定超范围的组合不再生成，也不计入枚举数量；
   - 无硬性学分限制但给出了目标学分时，按“课程数与目标学分最接近的组合优先”顺序枚举：
     先按 `round(target_credits / avg_credits)` 估算目标课程数 k_est（限制在 [1, n]），
     从 k_est 开始向 k_est+1、k_est-1、k_est+2、k_est-2 ... 两个方向依次展开；
   - 既无硬性学分限制也无目标学分时，保持从 1 门到全部课程的顺序，并在结果中明确说明；
3. 枚举总数超过上限 MAX_ENUMERATED_COMBINATIONS 时停止枚举，标记 truncated=True 并记录实际枚举数量；
4. 按硬约束过滤、多教学班选择与 D5 软约束评分排序，选出差异化 A/B 方案。
"""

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

# 候选组合枚举上限常量：超过上限立即停止并标记 truncated=True，避免组合爆炸
MAX_ENUMERATED_COMBINATIONS: int = 20_000


def _build_ab_diff_summary(
    combo_a: list[str],
    combo_b: list[str],
) -> str:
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
) -> int:
    """根据目标学分与待选课程平均学分估算最接近的课程数 k_est。

    估算方法：
    - avg_credits = sum(待选课程学分) / len(待选课程)
    - 若 avg_credits > 0，则 k_est = round(target_credits / avg_credits)，并截断到 [1, len(待选课程)]；
    - 若 avg_credits == 0，回退为 1。
    """
    n = len(sorted_courses)
    if n <= 1:
        return max(1, n)
    avg_credits = sum(credits_by_code.get(c, 0.0) for c in sorted_courses) / n
    if avg_credits <= 0:
        return 1
    k_est = round(target_credits / avg_credits)
    return max(1, min(n, k_est))


def _build_size_order_from_center(n: int, center: int) -> list[int]:
    """从中心课程数 center 开始，向更多与更少两个方向交替展开（center, center+1, center-1, ...）。"""
    order: list[int] = [center]
    step = 1
    while len(order) < n:
        if center + step <= n:
            order.append(center + step)
        if center - step >= 1:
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
    """带硬性学分上下限剪枝的组合生成器。

    使用后缀最大剩余学分数组做前瞻剪枝：
    - 若当前已选学分 > max_credits，则当前及所有扩展分支必然超上限，直接剪枝且不计入枚举数；
    - 若当前已选学分 + 剩余课程最大总学分 < min_credits，则无法达到下限，直接剪枝且不计入枚举数；
    - 只有学分落在 [min_credits, max_credits] 范围内的合法规模组合才计入枚举数。
    """
    n = len(sorted_courses)
    course_credits = [credits_by_code.get(c, 0.0) for c in sorted_courses]
    # suffix_max[i] 表示从索引 i 到末尾所有课程学分之和（即剩余课程最多还能提供的学分）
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
        stack: list[tuple[int, list[str], float]] = [(0, [], 0.0)]

        # 为保持字典序与 itertools.combinations 一致，使用递归深度优先剪枝
        def _dfs(start_idx: int, current: list[str], current_credits: float, size_limit: int = target_size) -> None:
            nonlocal truncated, completed_this_size
            if truncated:
                return

            needed = size_limit - len(current)
            if needed == 0:
                # 达到目标课程数，再次确认学分上下限；不满足则不计入枚举数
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

            # 硬性上限剪枝：当前学分已超过上限，继续选课必然超出
            if max_credits is not None and current_credits > max_credits:
                return

            # 硬性下限剪枝：即便把剩余所有课程全选也无法达到下限，直接放弃整个分支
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

        del stack
        _dfs(0, [], 0.0)
        if completed_this_size and not truncated:
            size_completion[target_size] = True

    return generated, truncated, size_completion


def solve(
    request: PlanRequest,
    context: CurriculumContext,
    max_combinations: int = MAX_ENUMERATED_COMBINATIONS,
) -> PlanResult:
    """D4 真实候选枚举求解入口（支持硬性学分剪枝与目标学分中心优先枚举）。

    不会修改传入的 request 与 context。
    """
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
        c.course_code: c
        for c in context.courses
        if c.curriculum_id == target_cid
    }
    credits_by_code = {code: c.credits for code, c in catalog_by_code.items()}

    # 按课程代码排序后再枚举，保证同样输入得到完全相同的枚举顺序
    sorted_courses = sorted(validation.filtered_candidates)
    n = len(sorted_courses)
    hc = request.hard_constraints
    has_hard_credit_bounds = bool(
        hc.credit_bounds_is_hard and (hc.min_credits is not None or hc.max_credits is not None)
    )

    warnings = list(validation.warnings)
    combos_to_evaluate: list[list[str]] = []
    truncated = False
    size_completion: dict[int, bool] = {size: False for size in range(1, n + 1)}

    if has_hard_credit_bounds:
        enumeration_strategy = "HARD_CREDIT_PRUNED"
        enumeration_note = (
            "请求带有硬性学分上下限，已在枚举过程中按剩余最大可提供学分做剪枝，"
            "确定超出范围的组合不再生成且不计入枚举数量。"
        )
        combos_to_evaluate, truncated, size_completion = _enumerate_with_hard_credit_pruning(
            sorted_courses=sorted_courses,
            credits_by_code=credits_by_code,
            min_credits=hc.min_credits,
            max_credits=hc.max_credits,
            max_combinations=max_combinations,
        )
    elif request.soft_preferences.target_credits is not None:
        k_est = _estimate_target_course_count(
            sorted_courses,
            credits_by_code,
            request.soft_preferences.target_credits,
        )
        size_order = _build_size_order_from_center(n, k_est)
        enumeration_strategy = "TARGET_CREDIT_CENTERED"
        enumeration_note = (
            f"按目标学分（{request.soft_preferences.target_credits} 学分）与平均学分估算优先课程数 k={k_est}，"
            f"按课程数顺序 {size_order} 向两侧展开枚举。"
        )
        for size in size_order:
            if truncated:
                break
            completed_this_size = True
            for combo_tuple in itertools.combinations(sorted_courses, size):
                if len(combos_to_evaluate) >= max_combinations:
                    truncated = True
                    completed_this_size = False
                    break
                combos_to_evaluate.append(list(combo_tuple))
            if completed_this_size and not truncated:
                size_completion[size] = True
    else:
        enumeration_strategy = "SIZE_ASC"
        enumeration_note = (
            "请求既没有硬性学分上下限也没有目标学分，保持从 1 门到全部课程的升序枚举。"
        )
        for size in range(1, n + 1):
            if truncated:
                break
            completed_this_size = True
            for combo_tuple in itertools.combinations(sorted_courses, size):
                if len(combos_to_evaluate) >= max_combinations:
                    truncated = True
                    completed_this_size = False
                    break
                combos_to_evaluate.append(list(combo_tuple))
            if completed_this_size and not truncated:
                size_completion[size] = True

    enumerated_count = len(combos_to_evaluate)
    valid_candidates: list[PlanCandidate] = []

    for combo in combos_to_evaluate:
        # 若学生显式声明必选/排除课，快速跳过
        if hc.required_courses and any(c not in combo for c in hc.required_courses):
            continue
        if hc.excluded_courses and any(c in combo for c in hc.excluded_courses):
            continue

        total_credits = round(
            sum(credits_by_code.get(c, 0.0) for c in combo),
            2,
        )

        # 一门课有多个已核实教学班时，按 offering_id 升序尝试选择互不冲突的组合
        selected_offerings, _ = select_non_conflicting_offerings(combo, target_cid, context)
        hard_issues = check_hard_constraints(
            combo,
            request,
            context,
            selected_offerings=selected_offerings,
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

    # 按软约束总分降序、总学分降序、课程代码字典序稳定排序
    valid_candidates.sort(
        key=lambda cand: (
            -(cand.soft_score_detail.total_score if cand.soft_score_detail else 0.0),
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
            insufficiency_reason="没有找到任何满足已核实硬约束的有效候选方案。",
            is_simulated=is_sim,
        )
        infeasibility = explain_infeasible(
            empty_result,
            request,
            context,
            max_combinations=max_combinations,
        )
        return empty_result.model_copy(
            update={
                "status": "UNKNOWN" if infeasibility.status == "UNKNOWN" else "UNSAT",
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

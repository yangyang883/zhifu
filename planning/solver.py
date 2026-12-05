"""智辅（PathPilot）真实候选枚举求解器（D4）。

职责：
1. 先调用 validate_plan_input 校验输入与方案隔离，不通过直接返回带错误的 PlanResult；
2. 对过滤后的待选课程按课程代码排序后，从 1 门到全部课程枚举组合；
3. 枚举总数超过上限 MAX_ENUMERATED_COMBINATIONS 时停止枚举，显式标记 truncated=True 并记录实际枚举数量；
4. 按硬性学分上下限（仅当显式标为硬约束时）和四项硬约束过滤；对一课多教学班按 offering_id 依次尝试选取无冲突教学班；
5. 丢弃含 FAIL 的组合，保留无 FAIL 但含 UNKNOWN 的组合并标记 has_unknown=True；
6. 调用 D5 软约束评分排序（得分降序 -> 总学分降序 -> 课程代码字典序），选出差异化的 A/B 两个方案并附差异说明；
   不足两个有效候选时如实返回实际数量与原因，绝不拿 FAIL 组合凑数。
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


def solve(
    request: PlanRequest,
    context: CurriculumContext,
    max_combinations: int = MAX_ENUMERATED_COMBINATIONS,
) -> PlanResult:
    """D4 真实候选枚举求解入口。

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

    # 按课程代码排序后再枚举，保证同样输入得到完全相同的枚举顺序
    sorted_courses = sorted(validation.filtered_candidates)
    hc = request.hard_constraints

    enumerated_count = 0
    truncated = False
    valid_candidates: list[PlanCandidate] = []
    warnings = list(validation.warnings)

    for size in range(1, len(sorted_courses) + 1):
        if truncated:
            break
        for combo_tuple in itertools.combinations(sorted_courses, size):
            if enumerated_count >= max_combinations:
                truncated = True
                break
            enumerated_count += 1
            combo = list(combo_tuple)

            total_credits = round(
                sum(catalog_by_code[c].credits for c in combo if c in catalog_by_code),
                2,
            )

            # 若请求明确将学分上下限标为硬性限制，不符合直接跳过
            if hc.credit_bounds_is_hard:
                if hc.min_credits is not None and total_credits < hc.min_credits:
                    continue
                if hc.max_credits is not None and total_credits > hc.max_credits:
                    continue

            # 若学生显式声明必选/排除课，快速剪枝
            if hc.required_courses and any(c not in combo for c in hc.required_courses):
                continue
            if hc.excluded_courses and any(c in combo for c in hc.excluded_courses):
                continue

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
                # 含任意 FAIL 的组合直接丢弃，绝不进入候选列表
                continue

            evidence_refs = sorted(
                {issue.source_ref for issue in hard_issues if issue.source_ref}
            )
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

            # 计算 D5 软约束得分与未满足偏好说明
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

    # ISSUE-02：按总分降序 -> 无法判断的评分项数量升序 -> 总学分降序 -> 课程代码字典序稳定排序
    valid_candidates.sort(
        key=lambda cand: (
            -(cand.soft_score_detail.total_score if cand.soft_score_detail else 0.0),
            len(cand.soft_score_detail.unknown_items) if cand.soft_score_detail else 0,
            -cand.total_credits,
            tuple(cand.course_codes),
        )
    )

    total_valid = len(valid_candidates)
    is_sim = request.is_simulated or context.is_simulated

    if total_valid == 0:
        # 延迟导入避免与 relaxation.py 循环依赖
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
            insufficiency_reason="仅找到 1 个满足已核实硬约束的有效候选方案，不足 2 个（未使用含 FAIL 的组合凑数）。",
            is_simulated=is_sim,
        )

    # 选取 A（得分最高）和 B（得分次高且课程组合与 A 至少相差一门课）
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
        is_simulated=is_sim,
    )

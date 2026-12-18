"""智辅（PathPilot）只读情景模拟模块（D6）。

用于回答“如果暂时不修某门课 / 增加某门课 / 修改目标学分 / 切换偏好，会怎么样”：
- 先深拷贝 PlanRequest 与 CurriculumContext，在内存副本上应用假设改动并重新求解；
- 原始请求与上下文绝对不会被修改，且不写入任何方案版本或持久化存储；
- 对比基准方案与模拟方案的课程增减、总学分变化、硬约束变化（含去掉先修课导致下游课程先修检查改变）与评分变化。
"""

from __future__ import annotations

import copy

from planning.contracts import (
    CurriculumContext,
    PlanRequest,
    ScenarioChange,
    ScenarioDiff,
    ScenarioResult,
)
from planning.hard_rules import check_hard_constraints
from planning.solver import MAX_ENUMERATED_COMBINATIONS, solve


def _apply_change_to_copy(
    sim_request: PlanRequest,
    change: ScenarioChange,
) -> None:
    """仅在已深拷贝的请求副本上应用单条假设改动。"""
    if change.change_type == "REMOVE_CANDIDATE" and change.course_code:
        code = change.course_code
        sim_request.candidate_courses = [c for c in sim_request.candidate_courses if c != code]
        # 若该课程原本在已修列表中（例如假设“暂时未修某门先修课”），同样从副本已修列表移除
        sim_request.completed_courses = [
            comp for comp in sim_request.completed_courses if comp.course_code != code
        ]
        sim_request.hard_constraints.required_courses = [
            c for c in sim_request.hard_constraints.required_courses if c != code
        ]
    elif change.change_type == "ADD_CANDIDATE" and change.course_code:
        if change.course_code not in sim_request.candidate_courses:
            sim_request.candidate_courses.append(change.course_code)
    elif change.change_type == "UPDATE_TARGET_CREDITS":
        sim_request.soft_preferences.target_credits = change.target_credits
    elif change.change_type == "TOGGLE_PREFERENCE" and change.preference_name:
        current_val = getattr(sim_request.soft_preferences, change.preference_name)
        new_val = (not current_val) if change.preference_value is None else change.preference_value
        setattr(sim_request.soft_preferences, change.preference_name, new_val)

    sim_request.scenario_note = change.note or f"scenario:{change.change_type}"


def _detect_prerequisite_impacts(
    removed_course: str,
    baseline_req: PlanRequest,
    sim_req: PlanRequest,
    sim_ctx: CurriculumContext,
) -> list[str]:
    """检查去掉某门课程后，其他待选课程的先修检查状态是否发生变化。"""
    changes: list[str] = []
    target_cid = sim_req.curriculum.curriculum_id
    dependent_courses = sorted(
        {
            rule.course_code
            for rule in sim_ctx.prerequisites
            if rule.curriculum_id == target_cid
            and removed_course in rule.required_courses
            and rule.course_code in sim_req.candidate_courses
        }
    )

    for dep_code in dependent_courses:
        before_issues = check_hard_constraints([dep_code], baseline_req, sim_ctx)
        after_issues = check_hard_constraints([dep_code], sim_req, sim_ctx)
        before_prereq = next((i for i in before_issues if i.code == "PREREQUISITE_MET"), None)
        after_prereq = next((i for i in after_issues if i.code == "PREREQUISITE_MET"), None)
        if before_prereq and after_prereq and before_prereq.status != after_prereq.status:
            changes.append(
                f"因去掉先修课 {removed_course}，课程 {dep_code} 的先修检查（PREREQUISITE_MET）"
                f"由 {before_prereq.status} 变为 {after_prereq.status}"
            )
    return changes


def simulate_scenario(
    request: PlanRequest,
    context: CurriculumContext,
    change: ScenarioChange,
    max_combinations: int = MAX_ENUMERATED_COMBINATIONS,
    *, goal_order: tuple[str, ...] = (), gap_groups: frozenset[str] = frozenset(),
) -> ScenarioResult:
    """在内存副本上运行只读情景模拟并返回与基准方案的完整对比。"""
    # 先深拷贝基准请求与上下文，确保原始对象完全不被改动
    baseline_req = copy.deepcopy(request)
    baseline_ctx = copy.deepcopy(context)
    sim_req = copy.deepcopy(request)
    sim_ctx = copy.deepcopy(context)

    preferences = dict(goal_courses=frozenset(goal_order), goal_order=goal_order, gap_groups=gap_groups)
    baseline_result = solve(baseline_req, baseline_ctx, max_combinations=max_combinations, **preferences)

    _apply_change_to_copy(sim_req, change)
    raw_sim_result = solve(sim_req, sim_ctx, max_combinations=max_combinations, **preferences)

    # 为情景模拟结果打上 SCENARIO 标记，明确与正式方案区分
    labeled_candidates = [
        cand.model_copy(update={"label": "SCENARIO"})
        for cand in raw_sim_result.candidates
    ]
    simulated_result = raw_sim_result.model_copy(
        update={
            "solver_mode": "SCENARIO",
            "candidates": labeled_candidates,
        }
    )

    base_top = baseline_result.candidates[0] if baseline_result.candidates else None
    sim_top = simulated_result.candidates[0] if simulated_result.candidates else None

    base_courses = set(base_top.course_codes) if base_top else set()
    sim_courses = set(sim_top.course_codes) if sim_top else set()
    added_courses = sorted(sim_courses - base_courses)
    removed_courses = sorted(base_courses - sim_courses)

    base_credits = base_top.total_credits if base_top else 0.0
    sim_credits = sim_top.total_credits if sim_top else 0.0
    credit_delta = round(sim_credits - base_credits, 2)

    base_score = (
        base_top.soft_score_detail.total_score
        if (base_top and base_top.soft_score_detail)
        else None
    )
    sim_score = (
        sim_top.soft_score_detail.total_score
        if (sim_top and sim_top.soft_score_detail)
        else None
    )
    score_delta = (
        round(sim_score - base_score, 2)
        if (base_score is not None and sim_score is not None)
        else None
    )

    hard_constraint_changes: list[str] = []
    if baseline_result.status != simulated_result.status:
        hard_constraint_changes.append(
            f"求解状态由 {baseline_result.status} 变为 {simulated_result.status}"
        )

    if base_top and sim_top:
        base_issue_map = {i.code: i.status for i in base_top.hard_issues}
        sim_issue_map = {i.code: i.status for i in sim_top.hard_issues}
        for code in sorted(set(base_issue_map) | set(sim_issue_map)):
            b_st = base_issue_map.get(code, "N/A")
            s_st = sim_issue_map.get(code, "N/A")
            if b_st != s_st:
                hard_constraint_changes.append(f"首选方案硬约束 {code} 由 {b_st} 变为 {s_st}")

    # 若假设改动去掉了一门课，专门检查它是否是其他待选课程的先修课
    if change.change_type == "REMOVE_CANDIDATE" and change.course_code:
        hard_constraint_changes.extend(
            _detect_prerequisite_impacts(
                change.course_code,
                baseline_req,
                sim_req,
                sim_ctx,
            )
        )

    summary_parts: list[str] = []
    if added_courses:
        summary_parts.append(f"新增课程：{', '.join(added_courses)}")
    if removed_courses:
        summary_parts.append(f"减少课程：{', '.join(removed_courses)}")
    summary_parts.append(f"总学分变化：{credit_delta:+.2f}")
    if score_delta is not None:
        summary_parts.append(f"软约束总分变化：{score_delta:+.2f}")
    if hard_constraint_changes:
        summary_parts.append(f"硬约束变化：{'；'.join(hard_constraint_changes)}")

    diff = ScenarioDiff(
        added_courses=added_courses,
        removed_courses=removed_courses,
        credit_delta=credit_delta,
        hard_constraint_changes=hard_constraint_changes,
        score_delta=score_delta,
        summary="；".join(summary_parts) + "。",
    )

    return ScenarioResult(
        label="SCENARIO",
        persisted=False,
        change=change,
        baseline_result=baseline_result,
        simulated_result=simulated_result,
        diff=diff,
        is_simulated=request.is_simulated or context.is_simulated,
    )

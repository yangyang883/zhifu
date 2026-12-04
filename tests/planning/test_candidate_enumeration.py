"""D4/D7 候选枚举、多教学班选择、A/B 差异说明、硬性学分剪枝与截断顺序测试。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from planning.contracts import (
    CompletedCourse,
    Course,
    CurriculumContext,
    CurriculumKey,
    HardConstraints,
    Offering,
    PlanRequest,
    PrerequisiteRule,
    SoftPreferences,
    TimeSlot,
)
from planning.solver import MAX_ENUMERATED_COMBINATIONS, solve

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "planning" / "fixtures"


def _load_fixture(filename: str) -> tuple[PlanRequest, CurriculumContext]:
    """读取模拟方案 fixture。"""
    raw = json.loads((FIXTURES_DIR / filename).read_text(encoding="utf-8"))
    return (
        PlanRequest.model_validate(raw["sample_request"]),
        CurriculumContext.model_validate(raw["context"]),
    )


def _build_large_sim_context(num_courses: int, credits_each: float = 3.0) -> tuple[CurriculumKey, CurriculumContext]:
    """构造指定数量模拟课程的上下文（全部 SIM- 前缀且无冲突）。"""
    key = CurriculumKey(
        cohort=2024,
        major_code="SIM-LARGE",
        program_track="standard",
        curriculum_id="sim-large-2024",
        curriculum_version="sim-v1",
    )
    courses = [
        Course(
            course_code=f"SIM-L{i:03d}",
            course_name=f"模拟课程：规模测试{i}",
            credits=credits_each,
            course_group="专业选修",
            curriculum_id="sim-large-2024",
            evidence_state="VERIFIED",
            is_simulated=True,
        )
        for i in range(1, num_courses + 1)
    ]
    prereqs = [
        PrerequisiteRule(
            rule_id=f"sim-pr-{i:03d}",
            course_code=f"SIM-L{i:03d}",
            required_courses=[],
            curriculum_id="sim-large-2024",
            evidence_state="VERIFIED",
        )
        for i in range(1, num_courses + 1)
    ]
    ctx = CurriculumContext(
        curriculum=key,
        catalog_evidence_state="VERIFIED",
        courses=courses,
        prerequisites=prereqs,
        offerings=[],
        is_simulated=True,
    )
    return key, ctx


def test_solve_is_deterministic_and_free_of_fail_or_completed() -> None:
    """同一输入多次调用返回完全一致，且每个候选不含 FAIL、不含已修课程、不含其他方案课程。"""
    req, ctx = _load_fixture("plan_2024_cs.json")
    completed_codes = {c.course_code for c in req.completed_courses}
    catalog_codes = {c.course_code for c in ctx.courses}

    res1 = solve(req, ctx)
    res2 = solve(req, ctx)

    assert res1.model_dump() == res2.model_dump()
    assert res1.solver_mode == "ENUMERATE"
    assert res1.status == "OK"
    assert len(res1.candidates) == 2

    for cand in res1.candidates:
        assert cand.valid is True
        assert all(issue.status != "FAIL" for issue in cand.hard_issues)
        assert not (set(cand.course_codes) & completed_codes)
        assert set(cand.course_codes).issubset(catalog_codes)


def test_ab_candidates_are_distinct_and_diff_summary_matches() -> None:
    """A 和 B 的课程组合必须不同，且差异说明与实际的课程增减完全一致。"""
    req, ctx = _load_fixture("plan_2024_cs.json")
    res = solve(req, ctx)

    assert len(res.candidates) == 2
    cand_a, cand_b = res.candidates
    assert cand_a.label == "PLAN-A"
    assert cand_b.label == "PLAN-B"
    assert set(cand_a.course_codes) != set(cand_b.course_codes)

    added = sorted(set(cand_b.course_codes) - set(cand_a.course_codes))
    removed = sorted(set(cand_a.course_codes) - set(cand_b.course_codes))
    assert cand_a.diff_summary is not None
    assert cand_b.diff_summary == cand_a.diff_summary
    for code in added:
        assert code in cand_b.diff_summary
    for code in removed:
        assert code in cand_b.diff_summary


def test_insufficient_candidates_when_only_one_or_zero_valid() -> None:
    """可行组合只有一个或没有时，如实返回实际数量与原因，不拿含 FAIL 的组合凑数。"""
    req, ctx = _load_fixture("plan_2024_cs.json")

    req_one = req.model_copy(update={"candidate_courses": ["SIM-CS201", "SIM-CS301"]})
    res_one = solve(req_one, ctx)
    assert res_one.status == "INSUFFICIENT_CANDIDATES"
    assert len(res_one.candidates) == 1
    assert res_one.candidates[0].course_codes == ["SIM-CS201"]
    assert res_one.insufficiency_reason is not None

    req_zero = req.model_copy(update={"candidate_courses": ["SIM-CS301"]})
    res_zero = solve(req_zero, ctx)
    assert res_zero.status == "UNSAT"
    assert res_zero.candidates == []
    assert res_zero.infeasibility_reason is not None


def test_multi_offering_selects_non_conflicting_and_fails_when_all_conflict() -> None:
    """一门课有两个已核实教学班时应选中不冲突的那个并写入 offering_id；全部冲突时判为 FAIL。"""
    req, ctx = _load_fixture("plan_2024_cs.json")

    alt_offering = Offering(
        offering_id="SIM-OFF-CS203-02",
        course_code="SIM-CS203",
        curriculum_id="sim-cs-2024",
        time_slots=[TimeSlot(day_of_week=3, start_period=3, end_period=4)],
        evidence_state="VERIFIED",
        source_ref="sim-schedule:cs-2024-alt",
        is_simulated=True,
    )
    ctx_multi = ctx.model_copy(update={"offerings": [*ctx.offerings, alt_offering]})
    req_pair = req.model_copy(
        update={
            "candidate_courses": ["SIM-CS201", "SIM-CS203"],
            "hard_constraints": HardConstraints(
                min_credits=7.0,
                max_credits=7.0,
                credit_bounds_is_hard=True,
            ),
        }
    )

    res_ok = solve(req_pair, ctx_multi)
    assert len(res_ok.candidates) == 1
    cand = res_ok.candidates[0]
    assert cand.course_codes == ["SIM-CS201", "SIM-CS203"]
    assert cand.selected_offerings["SIM-CS201"] == "SIM-OFF-CS201-01"
    assert cand.selected_offerings["SIM-CS203"] == "SIM-OFF-CS203-02"

    conflict_offering = Offering(
        offering_id="SIM-OFF-CS203-03",
        course_code="SIM-CS203",
        curriculum_id="sim-cs-2024",
        time_slots=[TimeSlot(day_of_week=1, start_period=3, end_period=4)],
        evidence_state="VERIFIED",
        source_ref="sim-schedule:cs-2024-conflict",
        is_simulated=True,
    )
    ctx_all_conflict = ctx.model_copy(update={"offerings": [*ctx.offerings, conflict_offering]})
    res_fail = solve(req_pair, ctx_all_conflict)
    assert res_fail.status == "UNSAT"
    assert res_fail.candidates == []


def test_truncation_triggered_when_combinations_exceed_limit() -> None:
    """组合总数超过上限时应停止枚举、标记 truncated=True 并写明实际枚举数量。"""
    key, ctx = _build_large_sim_context(num_courses=15, credits_each=2.0)
    req = PlanRequest(
        request_id="req-trunc-001",
        student_id="sim-stu-trunc",
        curriculum=key,
        completed_courses=[],
        candidate_courses=[c.course_code for c in ctx.courses],
        soft_preferences=SoftPreferences(target_credits=6.0),
        is_simulated=True,
    )

    res = solve(req, ctx, max_combinations=500)
    assert res.truncated is True
    assert res.enumerated_count == 500
    assert any("500" in w and "上限" in w for w in res.warnings)
    assert len(res.candidates) == 2
    assert res.enumeration_strategy == "TARGET_CREDIT_CENTERED"
    assert 3 in res.size_completion


def test_sixteen_courses_hits_default_limit_and_prioritizes_target_credits() -> None:
    """16 门待选课（总组合 65535 > 20000）触发默认截断时，优先返回接近目标学分的组合而非 1-2 门组合。"""
    key, ctx = _build_large_sim_context(num_courses=16, credits_each=3.0)
    req = PlanRequest(
        request_id="req-trunc-16",
        student_id="sim-stu-16",
        curriculum=key,
        completed_courses=[],
        candidate_courses=[c.course_code for c in ctx.courses],
        soft_preferences=SoftPreferences(target_credits=18.0),
        is_simulated=True,
    )

    res = solve(req, ctx)
    assert res.truncated is True
    assert res.enumerated_count == MAX_ENUMERATED_COMBINATIONS
    assert res.enumeration_strategy == "TARGET_CREDIT_CENTERED"
    # 目标 18 学分（6 门 × 3 学分），优先枚举 k=6，首选与次选均应精准达到 18.0 学分（6 门课）
    assert len(res.candidates) == 2
    assert res.candidates[0].total_credits == 18.0
    assert len(res.candidates[0].course_codes) == 6
    assert res.size_completion[6] is True
    assert any(done is False for done in res.size_completion.values())


def test_hard_credit_pruning_excludes_out_of_range_from_enumerated_count() -> None:
    """带有硬性学分上下限时，确定超出范围的组合不生成也不计入枚举数量。"""
    # 10 门课每门 3 学分，总组合 2^10 - 1 = 1023；硬性限制 6-6 学分（仅 2 门课 C(10,2)=45 个组合符合）
    key, ctx = _build_large_sim_context(num_courses=10, credits_each=3.0)
    req = PlanRequest(
        request_id="req-prune-hard",
        student_id="sim-stu-prune",
        curriculum=key,
        completed_courses=[],
        candidate_courses=[c.course_code for c in ctx.courses],
        hard_constraints=HardConstraints(
            min_credits=6.0,
            max_credits=6.0,
            credit_bounds_is_hard=True,
        ),
        is_simulated=True,
    )

    res = solve(req, ctx)
    assert res.enumeration_strategy == "HARD_CREDIT_PRUNED"
    assert res.truncated is False
    # 仅 C(10,2) = 45 个落在 [6, 6] 范围内的组合被计入枚举数量，远小于 1023
    assert res.enumerated_count == 45
    assert res.valid_candidate_count == 45
    assert all(res.size_completion.values())


def test_no_hard_bounds_and_no_target_credits_keeps_size_asc_with_note() -> None:
    """既无硬性学分限制也无目标学分时，保持 1 门到全部的升序枚举并在结果中说明。"""
    req, ctx = _load_fixture("plan_2024_fin.json")
    res = solve(req, ctx)
    assert res.enumeration_strategy == "SIZE_ASC"
    assert res.enumeration_note is not None
    assert "1 门到全部" in res.enumeration_note
    assert all(res.size_completion.values())


def test_solve_does_not_mutate_request_or_context() -> None:
    """调用 solve 前后 PlanRequest 和 CurriculumContext 的内容必须完全一致。"""
    req, ctx = _load_fixture("plan_2025_ds.json")
    req_before = copy.deepcopy(req.model_dump())
    ctx_before = copy.deepcopy(ctx.model_dump())

    _ = solve(req, ctx)

    assert req.model_dump() == req_before
    assert ctx.model_dump() == ctx_before


def test_hard_credit_bounds_eliminates_out_of_range_candidates() -> None:
    """明确声明为硬性学分上下限时，仅保留满足上下限的组合，证据等级记为 USER_DECLARED。"""
    req, ctx = _load_fixture("plan_2024_cs.json")
    req_hard = req.model_copy(
        update={
            "completed_courses": [
                CompletedCourse(course_code="SIM-CS101", source_type="VERIFIED", confirmed=True)
            ],
            "candidate_courses": ["SIM-CS201", "SIM-CS202"],
            "hard_constraints": HardConstraints(
                min_credits=6.0,
                max_credits=8.0,
                credit_bounds_is_hard=True,
            ),
        }
    )
    res = solve(req_hard, ctx)
    assert len(res.candidates) == 1
    cand = res.candidates[0]
    assert cand.total_credits == 7.0
    credit_issue = next(i for i in cand.hard_issues if i.code == "CREDIT_BOUNDS")
    assert credit_issue.status == "PASS"
    assert credit_issue.evidence_level == "USER_DECLARED"

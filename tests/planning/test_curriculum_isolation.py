"""D4 跨方案隔离测试：验证枚举求解器绝不混用不同年级或不同专业的课程与规则。"""

from __future__ import annotations

import json
from pathlib import Path

from planning.contracts import CurriculumContext, PlanRequest
from planning.solver import solve

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "planning" / "fixtures"


def _load_fixture(filename: str) -> tuple[PlanRequest, CurriculumContext]:
    """加载模拟方案 fixture。"""
    raw = json.loads((FIXTURES_DIR / filename).read_text(encoding="utf-8"))
    return (
        PlanRequest.model_validate(raw["sample_request"]),
        CurriculumContext.model_validate(raw["context"]),
    )


def test_solve_rejects_cross_curriculum_course_and_mismatched_context() -> None:
    """请求携带其他方案课程或与上下文方案键不一致时，solve 必须直接拒绝且不进入枚举。"""
    req_2024, ctx_2024 = _load_fixture("plan_2024_cs.json")
    req_2025, ctx_2025 = _load_fixture("plan_2025_ds.json")

    # 1. 请求与上下文方案键不一致
    res_mismatch = solve(req_2024, ctx_2025)
    assert res_mismatch.status == "INVALID"
    assert res_mismatch.candidates == []
    assert res_mismatch.enumerated_count == 0
    assert any(err.code == "CURRICULUM_MISMATCH" for err in res_mismatch.errors)

    # 2. 2024 级请求混入 2025 级独有课程 SIM-DS301
    bad_req = req_2024.model_copy(
        update={"candidate_courses": ["SIM-CS201", "SIM-DS301"]}
    )
    res_cross = solve(bad_req, ctx_2024)
    assert res_cross.status == "INVALID"
    assert res_cross.candidates == []
    assert any("SIM-DS301" in err.message and "sim-cs-2024" in err.message for err in res_cross.errors)

    # 3. 2025 级请求混入 2024 级独有课程 SIM-CS201
    bad_req_2025 = req_2025.model_copy(
        update={"candidate_courses": ["SIM-DS201", "SIM-CS201"]}
    )
    res_cross_2025 = solve(bad_req_2025, ctx_2025)
    assert res_cross_2025.status == "INVALID"
    assert res_cross_2025.candidates == []
    assert any("SIM-CS201" in err.message and "sim-ds-2025" in err.message for err in res_cross_2025.errors)


def test_two_curricula_solve_independently_without_leakage() -> None:
    """两套不同年级/专业方案各自求解，返回的候选课程与规则证据严格隔离。"""
    req_2024, ctx_2024 = _load_fixture("plan_2024_cs.json")
    req_2025, ctx_2025 = _load_fixture("plan_2025_ds.json")

    res_2024 = solve(req_2024, ctx_2024)
    res_2025 = solve(req_2025, ctx_2025)

    assert res_2024.curriculum.curriculum_id == "sim-cs-2024"
    assert res_2025.curriculum.curriculum_id == "sim-ds-2025"

    codes_2024 = {c for cand in res_2024.candidates for c in cand.course_codes}
    codes_2025 = {c for cand in res_2025.candidates for c in cand.course_codes}
    assert codes_2024 and codes_2025
    assert codes_2024.isdisjoint(codes_2025)
    assert all(
        issue.curriculum_id == "sim-cs-2024"
        for cand in res_2024.candidates
        for issue in cand.hard_issues
    )
    assert all(
        issue.curriculum_id == "sim-ds-2025"
        for cand in res_2025.candidates
        for issue in cand.hard_issues
    )


def test_shared_course_code_across_two_curricula_isolated_by_curriculum_id() -> None:
    """ISSUE-07 补强：同一基础课代码同时存在于两套培养方案时，方案 A 可正常接受且不串用方案 B 的规则与教学班。"""
    from planning.contracts import Course, Offering, PrerequisiteRule, TimeSlot

    req_a, ctx_a = _load_fixture("plan_2024_cs.json")
    req_b, ctx_b = _load_fixture("plan_2025_ds.json")

    shared_code = "SIM-MATH101"
    course_a = Course(
        course_code=shared_code,
        course_name="模拟课程：高等数学（2024方案）",
        credits=4.0,
        course_group="公共基础",
        curriculum_id="sim-cs-2024",
        evidence_state="VERIFIED",
        is_simulated=True,
    )
    prereq_a = PrerequisiteRule(
        rule_id="pr-math-2024",
        course_code=shared_code,
        required_courses=[],
        curriculum_id="sim-cs-2024",
        evidence_state="VERIFIED",
    )
    off_a = Offering(
        offering_id="SIM-OFF-MATH-2024",
        course_code=shared_code,
        curriculum_id="sim-cs-2024",
        time_slots=[TimeSlot(day_of_week=3, start_period=3, end_period=4)],
        evidence_state="VERIFIED",
        is_simulated=True,
    )

    course_b = Course(
        course_code=shared_code,
        course_name="模拟课程：高等数学（2025方案）",
        credits=4.0,
        course_group="公共基础",
        curriculum_id="sim-ds-2025",
        evidence_state="VERIFIED",
        is_simulated=True,
    )
    prereq_b = PrerequisiteRule(
        rule_id="pr-math-2025",
        course_code=shared_code,
        required_courses=["SIM-DS999"],  # 方案 B 对同名课设置了不同先修
        curriculum_id="sim-ds-2025",
        evidence_state="VERIFIED",
    )
    off_b = Offering(
        offering_id="SIM-OFF-MATH-2025",
        course_code=shared_code,
        curriculum_id="sim-ds-2025",
        time_slots=[TimeSlot(day_of_week=1, start_period=3, end_period=4)],
        evidence_state="VERIFIED",
        is_simulated=True,
    )

    ctx_a_with_shared = ctx_a.model_copy(
        update={
            "courses": [*ctx_a.courses, course_a],
            "prerequisites": [*ctx_a.prerequisites, prereq_a],
            "offerings": [*ctx_a.offerings, off_a],
        }
    )
    req_a_shared = req_a.model_copy(update={"candidate_courses": [shared_code, "SIM-CS201"]})
    res_a = solve(req_a_shared, ctx_a_with_shared)
    assert res_a.status == "OK"
    assert any(shared_code in c.course_codes for c in res_a.candidates)
    # 方案 A 只使用方案 A 自己的教学班与规则
    for cand in res_a.candidates:
        if shared_code in cand.course_codes:
            assert cand.selected_offerings[shared_code] == "SIM-OFF-MATH-2024"

    # 若方案 B 的同名课程先修或教学班被混入方案 A 上下文，必须拒绝
    polluted_ctx = ctx_a_with_shared.model_copy(
        update={"prerequisites": [*ctx_a_with_shared.prerequisites, prereq_b]}
    )
    res_polluted = solve(req_a_shared, polluted_ctx)
    assert res_polluted.status == "INVALID"
    assert any(err.code == "CROSS_CURRICULUM" for err in res_polluted.errors)

    # 方案 B 单独运行时使用方案 B 自己的规则（因缺 SIM-DS999 先修而无法选修）
    ctx_b_with_shared = ctx_b.model_copy(
        update={
            "courses": [*ctx_b.courses, course_b],
            "prerequisites": [*ctx_b.prerequisites, prereq_b],
            "offerings": [*ctx_b.offerings, off_b],
        }
    )
    req_b_shared = req_b.model_copy(update={"candidate_courses": [shared_code]})
    res_b = solve(req_b_shared, ctx_b_with_shared)
    assert res_b.status == "UNSAT"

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

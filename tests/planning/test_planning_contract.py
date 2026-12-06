"""D1 规划契约、多方案模拟数据与 Mock 求解器测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.app.contracts.v3 import RuleIssue as V3RuleIssue
from planning.contracts import (
    CompletedCourse,
    CurriculumContext,
    CurriculumKey,
    PlanRequest,
    RuleIssue,
)
from planning.mock_solver import solve_mock

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "planning" / "fixtures"


def _load_multi_curriculum() -> dict:
    """读取多方案模拟 fixture 原始 JSON。"""
    return json.loads((FIXTURES_DIR / "multi_curriculum.json").read_text(encoding="utf-8"))


def test_multi_curriculum_fixture_structure_and_isolation() -> None:
    """两套不同年级、不同专业的模拟方案均应通过结构校验，且满足模拟标记与独有课程要求。"""
    raw = _load_multi_curriculum()
    assert raw["is_simulated"] is True
    assert len(raw["curricula"]) >= 2

    contexts = [CurriculumContext.model_validate(item) for item in raw["curricula"]]
    cohorts = {ctx.curriculum.cohort for ctx in contexts}
    majors = {ctx.curriculum.major_code for ctx in contexts}
    assert cohorts == {2024, 2025}
    assert len(majors) >= 2

    # 校验所有课程均为 SIM- 开头、带模拟名称与 simulated 标记
    for ctx in contexts:
        assert ctx.is_simulated is True
        for course in ctx.courses:
            assert course.course_code.startswith("SIM-")
            assert "模拟课程" in course.course_name
            assert course.is_simulated is True
            assert course.curriculum_id == ctx.curriculum.curriculum_id

    # 校验至少存在仅属于单一方案的独有课程
    codes_2024 = {c.course_code for c in contexts[0].courses}
    codes_2025 = {c.course_code for c in contexts[1].courses}
    assert len(codes_2024 - codes_2025) >= 1
    assert len(codes_2025 - codes_2024) >= 1


def test_missing_curriculum_id_fails_validation() -> None:
    """请求缺少 curriculum_id 时应在结构校验阶段失败。"""
    with pytest.raises(ValidationError):
        CurriculumKey.model_validate(
            {
                "cohort": 2024,
                "major_code": "SIM-CS",
                "program_track": "standard",
                "curriculum_version": "sim-v1",
            }
        )

    with pytest.raises(ValidationError):
        PlanRequest.model_validate(
            {
                "request_id": "req-missing-cid",
                "student_id": "sim-stu-1",
                "curriculum": {
                    "cohort": 2024,
                    "major_code": "SIM-CS",
                    "program_track": "standard",
                    "curriculum_id": "",
                    "curriculum_version": "sim-v1",
                },
                "candidate_courses": ["SIM-CS201"],
                "is_simulated": True,
            }
        )


def test_rule_issue_converts_to_v3_rule_issue() -> None:
    """规划模块 RuleIssue 可无损转换为仓库 contracts/v3 的最小 RuleIssue。"""
    issue = RuleIssue(
        rule_id="hard-time-conflict",
        code="TIME_CONFLICT",
        status="UNKNOWN",
        message="缺少已核实的上课时间。",
        course_codes=["SIM-CS204"],
        evidence_level="UNKNOWN",
        source_ref=None,
        curriculum_id="sim-cs-2024",
    )
    v3_issue = issue.to_v3_rule_issue()
    assert isinstance(v3_issue, V3RuleIssue)
    assert v3_issue.rule_id == issue.rule_id
    assert v3_issue.status == "UNKNOWN"
    assert v3_issue.message == issue.message
    assert v3_issue.unknown_reason == issue.message

    key = CurriculumKey(
        cohort=2024,
        major_code="SIM-CS",
        program_track="standard",
        curriculum_id="sim-cs-2024",
        curriculum_version="sim-v1",
    )
    scoped_issue = issue.model_copy(update={"source_ref": "sim-doc:cs-2024"}).to_v3_rule_issue(key)
    assert scoped_issue.curriculum == key
    assert scoped_issue.source_ref == "sim-doc:cs-2024"
    assert scoped_issue.unknown_reason == issue.message
    assert scoped_issue.verified_at is None


def test_rule_issue_to_v3_rejects_mismatched_curriculum_id() -> None:
    """RuleIssue.to_v3_rule_issue 传入的 curriculum_id 与规则自身不一致时应抛出 ValueError 拒绝转换。"""
    issue = RuleIssue(
        rule_id="hard-prereq-conflict",
        code="PREREQUISITE_MET",
        status="FAIL",
        message="先修课程未满足。",
        course_codes=["SIM-CS201"],
        evidence_level="SOURCE_BACKED",
        source_ref="sim-doc:cs-2024#prereq",
        curriculum_id="sim-cs-2024",
    )
    other_key = CurriculumKey(
        cohort=2025,
        major_code="SIM-DS",
        program_track="standard",
        curriculum_id="sim-ds-2025",
        curriculum_version="sim-v1",
    )
    with pytest.raises(ValueError, match=r"^Planning rule belongs to another curriculum$"):
        issue.to_v3_rule_issue(other_key)


def test_mock_solver_rejects_cross_curriculum_course() -> None:
    """请求引用了另一套方案的课程时，Mock 求解器应拒绝且不返回候选方案。"""
    raw = _load_multi_curriculum()
    ctx_2024 = CurriculumContext.model_validate(raw["curricula"][0])
    ctx_2025 = CurriculumContext.model_validate(raw["curricula"][1])
    only_in_2025 = next(
        c.course_code
        for c in ctx_2025.courses
        if c.course_code not in {x.course_code for x in ctx_2024.courses}
    )

    req = PlanRequest(
        request_id="req-cross-001",
        student_id="sim-stu-2024",
        curriculum=ctx_2024.curriculum,
        completed_courses=[CompletedCourse(course_code="SIM-CS101", source_type="VERIFIED", confirmed=True)],
        candidate_courses=["SIM-CS201", only_in_2025],
        is_simulated=True,
    )
    result = solve_mock(req, ctx_2024)
    assert result.status == "INVALID"
    assert result.candidates == []
    assert len(result.errors) >= 1
    assert any(only_in_2025 in err.message and ctx_2024.curriculum.curriculum_id in err.message for err in result.errors)


def test_mock_solver_returns_two_stable_distinct_candidates() -> None:
    """合法请求下 Mock 求解器应稳定返回两个明显不同的候选方案，且均带 MOCK 与证据状态。"""
    raw = _load_multi_curriculum()
    ctx_2024 = CurriculumContext.model_validate(raw["curricula"][0])

    req = PlanRequest(
        request_id="req-mock-stable-001",
        student_id="sim-stu-2024",
        curriculum=ctx_2024.curriculum,
        completed_courses=[CompletedCourse(course_code="SIM-CS101", source_type="VERIFIED", confirmed=True)],
        candidate_courses=["SIM-CS201", "SIM-CS202", "SIM-CS204"],
        is_simulated=True,
    )

    res_first = solve_mock(req, ctx_2024)
    res_second = solve_mock(req, ctx_2024)

    # 多次调用结果完全一致
    assert res_first.model_dump() == res_second.model_dump()
    assert res_first.errors == []
    assert res_first.is_simulated is True
    assert len(res_first.candidates) == 2

    cand_a, cand_b = res_first.candidates
    assert cand_a.course_codes != cand_b.course_codes
    for cand in (cand_a, cand_b):
        assert cand.label == "MOCK"
        assert cand.is_simulated is True
        assert cand.soft_score is None
        assert len(cand.hard_issues) == 4
        assert all(issue.evidence_level in {"COMPUTED", "SOURCE_BACKED", "USER_DECLARED", "UNKNOWN"} for issue in cand.hard_issues)

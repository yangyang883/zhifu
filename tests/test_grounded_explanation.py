"""D6 可解释规划：解释必须与工具结果逐字段一致，且不得杜撰课程代码与学分。

对应任务清单 D6 组员1 的验收判据：
- 模型解释字段与工具结果一致；
- 未知显示待核实；
- 引用均匹配当前 cohort 与方案。

这里的原则是"写错就报错"：解释生成后必须过 `verify_grounding()`，
外部模型润色过的文本过不了同一道闸门就不允许输出。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from ai import errors
from ai.errors import AIError
from ai.explain import (
    assert_grounded,
    explain_plan,
    explain_planning,
    render_text,
    verify_grounding,
)
from backend.app.contracts.v3 import CurriculumKey as V3CurriculumKey
from backend.app.contracts.v3 import PlanVersion
from planning.adapter import planning_payload
from planning.contracts import CurriculumContext, HardConstraints, PlanRequest
from planning.relaxation import suggest_relaxations
from planning.solver import solve

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "planning" / "fixtures"


def _load(filename: str) -> tuple[PlanRequest, CurriculumContext]:
    raw = json.loads((FIXTURES_DIR / filename).read_text(encoding="utf-8"))
    return (
        PlanRequest.model_validate(raw["sample_request"]),
        CurriculumContext.model_validate(raw["context"]),
    )


def _v3_key(request: PlanRequest) -> V3CurriculumKey:
    curriculum = request.curriculum
    return V3CurriculumKey(
        cohort=curriculum.cohort,
        major_code=curriculum.major_code,
        program_track=curriculum.program_track,
        curriculum_id=curriculum.curriculum_id,
        curriculum_version=curriculum.curriculum_version,
    )


def _version(request: PlanRequest, version: int = 3, status: str = "draft") -> PlanVersion:
    return PlanVersion(
        plan_id=f"plan-{request.request_id}",
        student_id=request.student_id,
        curriculum=_v3_key(request),
        version=version,
        status=status,  # type: ignore[arg-type]
        created_at=datetime(2026, 12, 9, tzinfo=timezone.utc),
    )


def _ok_case() -> tuple[PlanRequest, CurriculumContext]:
    """两个候选都无 FAIL；用于验证正常路径的字段一致性。"""
    req, ctx = _load("plan_2024_cs.json")
    return req, ctx


def test_explanation_fields_match_tool_results() -> None:
    """解释的归属、状态、引用清单必须与规划结果一一对应。"""
    req, ctx = _ok_case()
    result = solve(req, ctx)
    payload = planning_payload(result, req)
    explanation = explain_plan(result, req)

    assert explanation.curriculum_id == payload.curriculum.curriculum_id
    assert explanation.cohort == payload.curriculum.cohort
    assert explanation.major_code == payload.curriculum.major_code
    assert explanation.program_track == payload.curriculum.program_track
    assert explanation.planning_status == result.status
    assert explanation.is_simulated == result.is_simulated

    # 候选段与候选一一对应，引用不越界
    candidate_ids = [s.candidate_ids for s in explanation.sections if s.kind == "CANDIDATE"]
    assert [ids[0] for ids in candidate_ids] == [c.candidate_id for c in result.candidates]
    assert set(explanation.cited_candidate_ids) == {c.candidate_id for c in result.candidates}

    # 课程代码只来自候选
    expected_codes = {code for c in result.candidates for code in c.course_codes}
    assert set(explanation.cited_course_codes) == expected_codes

    # 学分数量只来自工具结果
    assert set(explanation.cited_credits) >= {c.total_credits for c in result.candidates}

    assert verify_grounding(explanation, payload) == []
    assert_grounded(explanation, payload)


def test_rendered_text_contains_scope_and_every_section_title() -> None:
    """整段文本必须带方案范围，并覆盖每一个结构段。"""
    req, _ = _ok_case()
    result = solve(req, _load("plan_2024_cs.json")[1])
    explanation = explain_plan(result, req)
    text = render_text(explanation)

    assert explanation.headline in text
    assert req.curriculum.curriculum_id in text
    for section in explanation.sections:
        assert section.title in text


def test_hallucinated_course_code_is_rejected() -> None:
    """文本里出现工具结果之外的课程代码，必须被拦下。"""
    req, _ = _ok_case()
    result = solve(req, _load("plan_2024_cs.json")[1])
    payload = planning_payload(result, req)
    explanation = explain_plan(result, req)

    tampered = explanation.model_copy(
        update={"text": explanation.text + " 另外建议加选 SIM-CS999。"}
    )
    problems = verify_grounding(tampered, payload)
    assert any("SIM-CS999" in item for item in problems)

    with pytest.raises(AIError) as exc:
        assert_grounded(tampered, payload)
    assert exc.value.code == errors.EXPLANATION_UNGROUNDED


def test_hallucinated_credit_amount_is_rejected() -> None:
    """文本里出现工具结果之外的学分数量，必须被拦下。"""
    req, _ = _ok_case()
    result = solve(req, _load("plan_2024_cs.json")[1])
    payload = planning_payload(result, req)
    explanation = explain_plan(result, req)

    tampered = explanation.model_copy(update={"text": explanation.text + " 合计 99 学分。"})
    problems = verify_grounding(tampered, payload)
    assert any("99" in item for item in problems)


def test_unknown_results_are_marked_pending_never_passed() -> None:
    """规则 UNKNOWN 时必须写"待核实"，且不得出现断言式通过结论。"""
    req, ctx = _load("plan_2024_cs.json")
    pending_ctx = ctx.model_copy(update={"catalog_evidence_state": "PENDING"})
    result = solve(req, pending_ctx)
    payload = planning_payload(result, req)
    explanation = explain_planning(payload)

    expected_unknown = {
        issue.rule_id
        for candidate in payload.plan_candidates
        for issue in candidate.hard_issues
        if issue.status == "UNKNOWN"
    }
    assert expected_unknown
    assert set(explanation.unknown_items) == expected_unknown

    unknown_section = next(s for s in explanation.sections if s.kind == "UNKNOWN")
    assert "待核实" in unknown_section.text
    assert "待核实" in explanation.text
    for phrase in ("全部通过", "完全满足", "无任何风险"):
        assert phrase not in explanation.text

    assert verify_grounding(explanation, payload) == []


def test_rule_section_only_lists_real_fail_and_unknown() -> None:
    """规则明细只写实际出现的问题，PASS 项不占篇幅。"""
    req, ctx = _load("plan_2024_cs.json")
    pending_ctx = ctx.model_copy(update={"catalog_evidence_state": "PENDING"})
    payload = planning_payload(solve(req, pending_ctx), req)
    explanation = explain_planning(payload)

    real_issue_ids = {
        issue.rule_id
        for candidate in payload.plan_candidates
        for issue in candidate.hard_issues
        if issue.status in ("FAIL", "UNKNOWN")
    }
    rule_sections = [s for s in explanation.sections if s.kind == "RULE"]
    cited = {rule_id for section in rule_sections for rule_id in section.rule_ids}
    assert cited == real_issue_ids


def test_unsat_explains_conflict_and_verified_relaxation() -> None:
    """无解时必须给出冲突原因与经重算验证的放宽建议，且课程引用不越界。"""
    req, ctx = _load("plan_2024_cs.json")
    unsat_req = req.model_copy(
        update={
            "candidate_courses": ["SIM-CS201", "SIM-CS203"],
            "hard_constraints": HardConstraints(
                min_credits=7.0,
                max_credits=10.0,
                credit_bounds_is_hard=True,
            ),
        }
    )
    result = solve(unsat_req, ctx)
    assert result.status == "UNSAT"
    relaxations = suggest_relaxations(unsat_req, ctx)
    assert relaxations

    payload = planning_payload(result, unsat_req, relaxations=relaxations)
    explanation = explain_planning(payload)

    kinds = {section.kind for section in explanation.sections}
    assert "INFEASIBILITY" in kinds
    assert "RELAXATION" in kinds

    infeasibility = next(s for s in explanation.sections if s.kind == "INFEASIBILITY")
    assert set(infeasibility.course_codes) <= set(
        payload.infeasibility.most_involved_courses if payload.infeasibility else []
    )

    relaxation_section = next(s for s in explanation.sections if s.kind == "RELAXATION")
    assert all(sid in relaxation_section.text for sid in (r.suggestion_id for r in relaxations))

    assert verify_grounding(explanation, payload) == []


def test_plan_version_is_bound_into_explanation() -> None:
    """解释必须写明它所依据的方案版本，不能只给一个"已生成"。"""
    req, ctx = _load("plan_2024_cs.json")
    result = solve(req, ctx)
    # 契约要求：模拟规划结果只能配 simulation 状态的版本
    version = _version(req, version=3, status="simulation")
    payload = planning_payload(result, req, version=version)
    explanation = explain_planning(payload)

    assert explanation.plan_version == 3
    assert explanation.plan_version_status == "simulation"
    assert "v3" in explanation.text
    assert verify_grounding(explanation, payload) == []

    # 版本号被改过（不是工具结果里的那个）也要被发现
    tampered = explanation.model_copy(update={"plan_version": 7})
    assert any("plan_version" in item for item in verify_grounding(tampered, payload))

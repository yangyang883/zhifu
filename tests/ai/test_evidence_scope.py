"""D6 / V3 归属校验：解释只能引用本方案的工具结果。

任务清单 D6 的 V3 附加要求是"解释文本绑定 curriculum_id、版本、实际 RuleIssue，
禁止跨学年推断通用规定"。这个文件专门测**越界**：另一套培养方案、另一个版本、
跨学年措辞，以及拿掉"待核实/模拟"标注后的文本，都必须被拦下。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai import errors
from ai.errors import AIError
from ai.explain import assert_grounded, explain_planning, verify_grounding
from backend.app.contracts.v3 import CreditAuditResult
from backend.app.contracts.v3 import CurriculumKey as V3CurriculumKey
from backend.app.contracts.v3 import RuleIssue as V3RuleIssue
from planning.adapter import planning_payload
from planning.contracts import CurriculumContext, PlanRequest
from planning.solver import solve

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "planning" / "fixtures"


def _load(filename: str = "plan_2024_cs.json") -> tuple[PlanRequest, CurriculumContext]:
    raw = json.loads((FIXTURES_DIR / filename).read_text(encoding="utf-8"))
    return (
        PlanRequest.model_validate(raw["sample_request"]),
        CurriculumContext.model_validate(raw["context"]),
    )


def _foreign_key() -> V3CurriculumKey:
    """另一届、另一专业的培养方案键：用于构造越界引用。"""
    return V3CurriculumKey(
        cohort=2025,
        major_code="SIM-DS",
        program_track="standard",
        curriculum_id="sim-ds-2025",
        curriculum_version="sim-v1",
    )


def _payload(pending: bool = False):
    req, ctx = _load()
    if pending:
        ctx = ctx.model_copy(update={"catalog_evidence_state": "PENDING"})
    result = solve(req, ctx)
    return req, planning_payload(result, req)


def _strip_marks(explanation):
    """去掉"模拟/未确认"标注，模拟外部模型把结果说成已确认。"""
    scrubbed = [s.model_copy(update={"text": s.text.replace("模拟", "").replace("未确认", "")})
                for s in explanation.sections]
    return explanation.model_copy(
        update={
            "headline": explanation.headline.replace("模拟", "").replace("未确认", ""),
            "sections": scrubbed,
            "text": explanation.text.replace("模拟", "").replace("未确认", ""),
        }
    )


def test_foreign_curriculum_rule_issue_is_rejected() -> None:
    """规划结果混入另一套培养方案的 RuleIssue 时，拒绝生成解释。"""
    _, payload = _payload()
    foreign = V3RuleIssue(
        rule_id="foreign-rule",
        status="UNKNOWN",
        message="另一套培养方案的规则结果",
        curriculum=_foreign_key(),
    )
    tampered = payload.model_copy(update={"errors": [foreign]})

    with pytest.raises(AIError) as exc:
        explain_planning(tampered)
    assert exc.value.code == errors.CROSS_CURRICULUM
    assert exc.value.detail["target_curriculum"] == payload.curriculum.curriculum_id


def test_audit_from_another_curriculum_is_rejected() -> None:
    """学分审计结果属于另一套培养方案时，不能并入本次解释。"""
    _, payload = _payload()
    audit = CreditAuditResult(
        curriculum=_foreign_key(),
        rule_issues=[],
        coverage="PENDING",
        unknown_reason="另一届数据未核实",
    )

    with pytest.raises(AIError) as exc:
        explain_planning(payload, audit=audit)
    assert exc.value.code == errors.CROSS_CURRICULUM


def test_plan_version_of_another_student_is_rejected() -> None:
    """方案版本不属于当前学生时，拒绝生成解释。"""
    from datetime import datetime, timezone

    from backend.app.contracts.v3 import PlanVersion

    req, payload = _payload()
    foreign_version = PlanVersion(
        plan_id="plan-foreign",
        student_id="someone-else",
        curriculum=payload.curriculum,
        version=2,
        status="simulation",
        created_at=datetime(2026, 12, 9, tzinfo=timezone.utc),
    )
    tampered = payload.model_copy(update={"plan_version": foreign_version})

    with pytest.raises(AIError) as exc:
        explain_planning(tampered)
    assert exc.value.code == errors.SCOPE_VIOLATION


def test_cross_cohort_wording_is_rejected() -> None:
    """不得把某一届的规则说成各年级通用规定。"""
    _, payload = _payload()
    explanation = explain_planning(payload)

    tampered = explanation.model_copy(
        update={"text": explanation.text + " 以上为各年级通用规定，历年一致。"}
    )
    problems = verify_grounding(tampered, payload)
    assert any("跨学年" in item for item in problems)

    with pytest.raises(AIError) as exc:
        assert_grounded(tampered, payload)
    assert exc.value.code == errors.EXPLANATION_CROSS_COHORT


def test_simulated_result_must_keep_its_label() -> None:
    """模拟结果去掉"模拟"标注即视为违规，不能冒充已确认方案。"""
    _, payload = _payload()
    assert payload.is_simulated is True
    explanation = explain_planning(payload)

    tampered = _strip_marks(explanation)
    problems = verify_grounding(tampered, payload)
    assert any("模拟" in item for item in problems)


def test_unknown_items_cannot_be_dropped() -> None:
    """UNKNOWN 结果被从 unknown_items 里抹掉时，校验必须报不一致。"""
    _, payload = _payload(pending=True)
    explanation = explain_planning(payload)
    assert explanation.unknown_items

    tampered = explanation.model_copy(update={"unknown_items": []})
    problems = verify_grounding(tampered, payload)
    assert any("待核实项" in item for item in problems)


def test_scope_fields_cannot_be_reused_across_curriculum() -> None:
    """解释归属字段被改写成另一套方案时，校验会发现。"""
    _, payload = _payload()
    explanation = explain_planning(payload)

    tampered = explanation.model_copy(update={"curriculum_id": "sim-ds-2025", "cohort": 2025})
    problems = verify_grounding(tampered, payload)
    assert any("curriculum_id" in item for item in problems)
    assert any("cohort" in item for item in problems)


def test_grounded_explanation_passes_all_scope_checks() -> None:
    """正常路径：本方案的解释通过全部归属校验。"""
    _, payload = _payload(pending=True)
    explanation = explain_planning(payload)

    assert explanation.curriculum_id == payload.curriculum.curriculum_id
    assert explanation.cohort == payload.curriculum.cohort
    assert verify_grounding(explanation, payload) == []
    assert_grounded(explanation, payload)

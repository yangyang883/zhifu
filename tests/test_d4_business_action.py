"""D4 验收：方案目标定位、BusinessAction 提案、C14 上下文修正与有损诊断。

对应 RC4 的四条新语义：
1. `BusinessAction` 是待确认提案：目标明确才生成，不得携带可执行 StateDelta；
2. 目标缺失 / 版本不符 / plan_id 不符 → 澄清并记 loss，不许"猜一个"；
3. C14：历史只要求可信身份（student + session），培养方案可空，AI 不造学生档案；
4. `losses` 是诊断通道：未映射字段必须被抓住，严格入口拒绝有损投影。
"""

from __future__ import annotations

import pytest

from ai.adapters import to_v3
from ai.adapters.to_v3 import (
    assert_v3_compatible,
    context_to_v3,
    project_to_v3,
    projection_signature,
    semantic_signature,
)
from ai.intent_parser import IntentParser
from ai.intent_schema import IntentOperation, IntentResult
from ai.prompts import pathpilot_v1_1
from ai.turn_context import TurnContext
from backend.app.contracts.v3 import CurriculumKey, PlanVersion

FIN = CurriculumKey(cohort=2024, major_code="DEMO-FIN", program_track="none",
                    curriculum_id="fin-2024", curriculum_version="mock-v1")
PLAN_ID = "plan-fin-2024"


def plan(version: int, status: str) -> PlanVersion:
    return PlanVersion(plan_id=PLAN_ID, student_id="stu-1", curriculum=FIN, version=version,
                       status=status, created_at="2026-12-01T00:00:00Z")


def make_context(**extra) -> TurnContext:
    base = {
        "request_id": "req-d4",
        "student_id": "stu-1",
        "session_id": "sess-1",
        "curriculum": FIN,
        "turn_index": extra.pop("turn_index", 4),
        "state_version": extra.pop("state_version", 2),
    }
    base.update(extra)
    return TurnContext.model_validate(base)


def intent(operation: IntentOperation | str, **extra) -> IntentResult:
    return IntentResult(
        request_id="req-d4",
        prompt_version=pathpilot_v1_1.PROMPT_VERSION,
        source="mock",
        operation=operation,
        **extra,
    )


# ---------------------------------------------------------------- 1. 目标明确→提案


def test_confirm_current_draft_produces_typed_action():
    context = make_context(current_plan=plan(2, "draft").model_dump(mode="json"))
    projection = project_to_v3(
        intent(IntentOperation.CONFIRM_PLAN, plan_version=2, plan_id=PLAN_ID, requires_confirmation=True),
        context=context_to_v3(context),
    )
    action = projection.payload["business_action"]
    assert action == {
        "action": "CONFIRM_PLAN", "target_id": PLAN_ID, "target_version": 2,
        "curriculum": FIN.model_dump(mode="json"), "requires_confirmation": True,
    }
    assert projection.losses == []


def test_rollback_uses_previous_plan_not_minus_one():
    context = make_context(
        current_plan=plan(3, "confirmed").model_dump(mode="json"),
        previous_plan=plan(1, "superseded").model_dump(mode="json"),
    )
    projection = project_to_v3(
        intent(IntentOperation.ROLLBACK_PLAN, plan_version=1, plan_id=PLAN_ID),
        context=context_to_v3(context),
    )
    assert projection.payload["business_action"]["target_version"] == 1
    assert projection.payload["business_action"]["target_id"] == PLAN_ID
    assert projection.losses == []


def test_action_is_proposal_not_execution():
    context = make_context(current_plan=plan(2, "draft").model_dump(mode="json"))
    projection = project_to_v3(
        intent(IntentOperation.CONFIRM_PLAN, plan_version=2, plan_id=PLAN_ID),
        context=context_to_v3(context),
    )
    payload = projection.payload
    assert payload["business_action"] is not None
    assert payload["state_delta"] == []
    assert payload["business_action"]["requires_confirmation"] is True
    assert payload["read_only"] is False


# ---------------------------------------------------------------- 2. 目标缺失/错位→澄清


def test_version_only_without_plan_object_is_lossy():
    """D3 兼容入参：只有整数版本号，拿不到 plan_id，必须澄清而不是编一个。"""
    context = make_context(current_plan_version=2)
    projection = project_to_v3(
        intent(IntentOperation.CONFIRM_PLAN, plan_version=2), context=context_to_v3(context)
    )
    assert projection.payload["business_action"] is None
    assert projection.payload["needs_clarification"] is True
    assert "PLAN_TARGET_UNRESOLVED" in projection.losses


def test_wrong_version_is_rejected_not_silently_retargeted():
    context = make_context(current_plan=plan(2, "draft").model_dump(mode="json"))
    projection = project_to_v3(
        intent(IntentOperation.CONFIRM_PLAN, plan_version=1), context=context_to_v3(context)
    )
    assert projection.payload["business_action"] is None
    assert "PLAN_TARGET_MISMATCH" in projection.losses
    assert projection.payload["clarification_info"]["reason"] == "TARGET_CONFIRMATION_REQUIRED"


def test_wrong_plan_id_is_rejected():
    context = make_context(current_plan=plan(2, "draft").model_dump(mode="json"))
    projection = project_to_v3(
        intent(IntentOperation.CONFIRM_PLAN, plan_version=2, plan_id="other-plan"),
        context=context_to_v3(context),
    )
    assert projection.payload["business_action"] is None
    assert "PLAN_TARGET_MISMATCH" in projection.losses


def test_rollback_without_previous_is_lossy():
    context = make_context(current_plan=plan(2, "confirmed").model_dump(mode="json"))
    projection = project_to_v3(
        intent(IntentOperation.ROLLBACK_PLAN, plan_version=1), context=context_to_v3(context)
    )
    assert projection.payload["business_action"] is None
    assert "PLAN_TARGET_UNRESOLVED" in projection.losses


def test_switch_curriculum_never_self_locks():
    context = make_context(curriculum=FIN)
    result = intent(IntentOperation.SWITCH_CURRICULUM,
                    identity={"cohort": 2025, "major_name": "数据科学与大数据技术"})
    projection = project_to_v3(result, context=context_to_v3(context))
    assert projection.payload["business_action"] is None
    assert projection.payload["needs_clarification"] is True
    assert "CURRICULUM_TARGET_UNRESOLVED" in projection.losses


def test_memory_requires_target_id():
    context = make_context()
    without_id = project_to_v3(
        intent(IntentOperation.CONFIRM_MEMORY, requires_confirmation=True,
               memory={"key": "avoid_early_class", "value": "长期避开早八",
                       "scope": "long_term", "confirm_required": True}),
        context=context_to_v3(context),
    )
    assert without_id.payload["business_action"] is None
    assert "MEMORY_TARGET_UNRESOLVED" in without_id.losses

    with_id = project_to_v3(
        intent(IntentOperation.CONFIRM_MEMORY, requires_confirmation=True, memory_id="mem-1",
               memory={"key": "avoid_early_class", "value": "长期避开早八",
                       "scope": "long_term", "confirm_required": True}),
        context=context_to_v3(context),
    )
    assert with_id.payload["business_action"] == {
        "action": "CONFIRM_MEMORY", "target_id": "mem-1",
        "target_version": None, "curriculum": None, "requires_confirmation": True,
    }
    assert with_id.losses == []


# ---------------------------------------------------------------- 3. C14：不造档案


def test_history_without_curriculum_is_allowed():
    """学生尚未绑定培养方案时，历史以空方案作用域记录，不再强制 profile。"""
    context = make_context(
        curriculum=None,
        student_id="stu-1",
        recent_turns=[{"role": "user", "text": "我是2025级人工智能", "turn_index": 1}],
    )
    chat = context_to_v3(context)
    assert chat.student_id == "stu-1"
    assert chat.profile is None, "AI 不得构造学生档案"
    assert chat.curriculum is None
    assert chat.recent_turns[0].curriculum is None


def test_history_without_identity_is_rejected():
    with pytest.raises(ValueError):
        TurnContext.model_validate({
            "request_id": "req-d4", "session_id": "sess-1", "turn_index": 3,
            "recent_turns": [{"role": "user", "text": "刚才说的", "turn_index": 1}],
        })


def test_plan_reference_must_belong_to_student_and_curriculum():
    other_student = PlanVersion(plan_id=PLAN_ID, student_id="stu-9", curriculum=FIN, version=2,
                                status="draft", created_at="2026-12-01T00:00:00Z")
    with pytest.raises(ValueError, match="必须属于当前学生"):
        make_context(current_plan=other_student.model_dump(mode="json"))


# ---------------------------------------------------------------- 4. 有损诊断与语义等价


def test_unmapped_field_is_reported(monkeypatch):
    """新增字段没被投影时必须报 UNMAPPED_FIELD，而不是静默丢。"""
    monkeypatch.setattr(to_v3, "PROJECTED_FIELDS", to_v3.PROJECTED_FIELDS - {"plan_id"})
    projection = project_to_v3(
        intent(IntentOperation.CONFIRM_PLAN, plan_version=2, plan_id=PLAN_ID), context=None
    )
    assert "UNMAPPED_FIELD:plan_id" in projection.losses


def test_strict_entry_rejects_lossy_projection():
    with pytest.raises(ValueError, match="PLAN_TARGET_UNRESOLVED"):
        assert_v3_compatible(intent(IntentOperation.CONFIRM_PLAN, plan_version=2))


def test_semantic_signature_matches_projection():
    context = make_context(current_plan=plan(2, "draft").model_dump(mode="json"))
    result = intent(IntentOperation.CONFIRM_PLAN, plan_version=2, plan_id=PLAN_ID)
    projection = project_to_v3(result, context=context_to_v3(context))
    internal = semantic_signature(result)
    public = projection_signature(projection.payload)
    assert internal[:1] + internal[2:] == public[:1] + public[2:]
    assert internal[1] == public[1]


# ---------------------------------------------------------------- 5. 端到端：解析器 + 投影


def test_parser_resolves_plan_reference_from_context():
    parser = IntentParser(mode="mock")
    context = make_context(
        current_plan=plan(3, "confirmed").model_dump(mode="json"),
        previous_plan=plan(2, "superseded").model_dump(mode="json"),
    )
    result = parser.parse("改回去", context)
    assert result.operation is IntentOperation.ROLLBACK_PLAN
    assert result.plan_version == 2
    assert result.plan_id == PLAN_ID
    projection = project_to_v3(result, context=context_to_v3(context))
    assert projection.payload["business_action"]["target_version"] == 2
    assert projection.losses == []


def test_parser_confirm_uses_current_plan():
    parser = IntentParser(mode="mock")
    context = make_context(current_plan=plan(4, "draft").model_dump(mode="json"))
    result = parser.parse("就按刚才那个方案吧", context)
    assert result.operation is IntentOperation.CONFIRM_PLAN
    assert (result.plan_id, result.plan_version) == (PLAN_ID, 4)
    projection = project_to_v3(result, context=context_to_v3(context))
    assert projection.payload["business_action"]["target_id"] == PLAN_ID

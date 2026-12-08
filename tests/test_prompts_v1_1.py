"""D4 验收：Prompt v1.1 的 14 类规格、作用域判定、方案指代与提案规则。

判据（对应组员3 的 D4 要求）：
1. Prompt 明确教了 scope 四值的判定规则，且"无时间词默认本轮"；
2. 方案指代只能取上下文 current_plan / previous_plan，不许用版本号推算；
3. 业务动作只填目标字段，`business_action` 由投影生成；
4. 版本可追踪：v1.1 与 schema 同源、指纹可复算、v1 冻结不漂。
"""

from __future__ import annotations

import pytest

from ai.intent_schema import (
    PROMPT_VERSION as SCHEMA_PROMPT_VERSION,
    ClarifyReason,
    IntentOperation,
    IntentResult,
    Scope,
)
from ai.prompts import pathpilot_v1, pathpilot_v1_1
from ai.prompts.pathpilot_v1_1 import (
    CLARIFICATION_TEMPLATES,
    OPERATION_SPECS,
    PROMPT_FINGERPRINT,
    SYSTEM_PROMPT,
    assert_operation_payload,
    build_messages,
    compute_fingerprint,
    describe,
    render_clarification,
    render_turn_context,
)
from ai.turn_context import TurnContext
from backend.app.contracts.v3 import CurriculumKey, PlanVersion

FIN = CurriculumKey(cohort=2024, major_code="DEMO-FIN", program_track="none",
                    curriculum_id="fin-2024", curriculum_version="mock-v1")


# ---------------------------------------------------------------- 1. 覆盖与版本


def test_all_fourteen_operations_have_specs():
    assert set(OPERATION_SPECS) == set(IntentOperation)
    assert len(OPERATION_SPECS) == 14


def test_version_is_frozen_and_latest_follows_schema():
    """v1.1 是 D4 的冻结证据：版本号写死；当前最新版才跟随 schema。"""

    from ai.prompts import LATEST

    assert pathpilot_v1_1.PROMPT_VERSION == "pathpilot-intent-v1.1.0"
    assert LATEST.PROMPT_VERSION is SCHEMA_PROMPT_VERSION
    assert PROMPT_FINGERPRINT == compute_fingerprint()
    assert len(PROMPT_FINGERPRINT) == 12
    int(PROMPT_FINGERPRINT, 16)


def test_v1_stays_frozen():
    assert pathpilot_v1.PROMPT_VERSION == "pathpilot-intent-v1.0.0"
    assert pathpilot_v1.PROMPT_FINGERPRINT != PROMPT_FINGERPRINT


def test_fingerprint_changes_with_content(monkeypatch):
    original = compute_fingerprint()
    monkeypatch.setattr(pathpilot_v1_1, "SYSTEM_PROMPT", SYSTEM_PROMPT + "\n（注入）")
    assert compute_fingerprint() != original


def test_describe_reports_fourteen_operations_and_six_clarifications():
    info = describe()
    assert info["prompt_version"] == pathpilot_v1_1.PROMPT_VERSION
    assert set(info["operations"]) == {op.value for op in IntentOperation}
    assert set(info["clarifications"]) >= {
        ClarifyReason.TARGET_CONFIRMATION_REQUIRED.value,
        ClarifyReason.SCOPE_REQUIRED.value,
    }


# ---------------------------------------------------------------- 2. 作用域规则


def test_prompt_teaches_all_four_scopes():
    for scope in Scope:
        assert scope.value in SYSTEM_PROMPT, scope.value
    assert "作用域判定" in SYSTEM_PROMPT
    assert "默认本轮" in SYSTEM_PROMPT
    assert "scope_required" in SYSTEM_PROMPT


def test_scope_required_has_clarification_template():
    text = render_clarification(ClarifyReason.SCOPE_REQUIRED)
    assert "长期" in text and "这次" in text


# ---------------------------------------------------------------- 3. 方案指代与提案


def test_prompt_forbids_version_arithmetic():
    assert "current_plan" in SYSTEM_PROMPT
    assert "previous_plan" in SYSTEM_PROMPT
    assert "减一" in SYSTEM_PROMPT and "不许" in SYSTEM_PROMPT
    assert "business_action" in SYSTEM_PROMPT  # 明确说明"你不输出"


def test_target_confirmation_template_says_no_guessing():
    text = render_clarification(ClarifyReason.TARGET_CONFIRMATION_REQUIRED, target_kind="方案")
    assert "版本号减一" in text or "不会" in text


def test_confirm_plan_requires_plan_id():
    result = IntentResult(
        request_id="r", prompt_version=pathpilot_v1_1.PROMPT_VERSION, source="mock",
        operation=IntentOperation.CONFIRM_PLAN, plan_version=2,
    )
    with pytest.raises(ValueError, match="plan_id"):
        assert_operation_payload(result)


def test_rollback_forbids_curriculum_self_lock():
    result = IntentResult(
        request_id="r", prompt_version=pathpilot_v1_1.PROMPT_VERSION, source="mock",
        operation=IntentOperation.ROLLBACK_PLAN, plan_version=1, plan_id="p",
        curriculum=FIN.model_dump(mode="json"),
    )
    with pytest.raises(ValueError, match="不得超过|curriculum"):
        assert_operation_payload(result)


def test_switch_curriculum_spec_forbids_curriculum():
    spec = OPERATION_SPECS[IntentOperation.SWITCH_CURRICULUM]
    assert "curriculum" in spec.forbidden


def test_simulation_requires_simulation_scope():
    result = IntentResult(
        request_id="r", prompt_version=pathpilot_v1_1.PROMPT_VERSION, source="mock",
        operation=IntentOperation.SIMULATE_CHANGE, read_only=True,
        constraints=[{"key": "avoid_early_class", "action": "add", "scope": "current_plan"}],
    )
    with pytest.raises(ValueError, match="simulation"):
        assert_operation_payload(result)


# ---------------------------------------------------------------- 4. 上下文渲染


def test_render_turn_context_includes_plan_references():
    plan = PlanVersion(plan_id="plan-1", student_id="stu-1", curriculum=FIN, version=3,
                       status="confirmed", created_at="2026-12-01T00:00:00Z")
    previous = PlanVersion(plan_id="plan-1", student_id="stu-1", curriculum=FIN, version=2,
                           status="superseded", created_at="2026-11-01T00:00:00Z")
    context = TurnContext(
        request_id="r", student_id="stu-1", session_id="s", curriculum=FIN, turn_index=3,
        current_plan=plan, previous_plan=previous,
    )
    text = render_turn_context(context)
    assert "plan_id=plan-1" in text
    assert "version=3" in text and "version=2" in text
    assert "确认" not in text  # 只渲染事实，不替模型下结论


def test_render_turn_context_empty_is_explicit():
    context = TurnContext(request_id="r")
    assert render_turn_context(context) == "（首轮，无历史）"


def test_build_messages_uses_latest_prompt():
    messages = build_messages("改回去", context=None)
    assert messages[0]["content"] == SYSTEM_PROMPT
    assert "只输出 JSON" in messages[1]["content"]


def test_templates_cover_all_new_reasons():
    for reason in (ClarifyReason.TARGET_CONFIRMATION_REQUIRED, ClarifyReason.SCOPE_REQUIRED):
        assert reason in CLARIFICATION_TEMPLATES

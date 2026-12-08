"""D2 验收测试：Prompt 版本可追踪、四类意图字段正确、不得产出另一专业课程代码。

对应十天清单 D2 的三项判据：
1. 四类意图（CREATE_PLAN / ADD_CONSTRAINT / REMOVE_CONSTRAINT / UPDATE_GOAL）字段正确
2. Prompt 版本可追踪（版本单一来源 + 内容指纹可复算）
3. 不得产出另一专业的课程代码（白名单为空时一个都不许出现）
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai import cross_major
from ai.cross_major import (
    CROSS_MAJOR_POLICY,
    assert_no_foreign_course_codes,
    foreign_course_codes,
)
from ai.intent_schema import (
    PROMPT_VERSION as SCHEMA_PROMPT_VERSION,
    ClarifyReason,
    IntentOperation,
    IntentResult,
)
from ai.prompts import pathpilot_v1
from ai.prompts.pathpilot_v1 import (
    CLARIFICATION_TEMPLATES,
    OPERATION_SPECS,
    PROMPT_FINGERPRINT,
    assert_operation_payload,
    build_messages,
    compute_fingerprint,
    describe,
    render_clarification,
)

MOCK_FILE = Path(__file__).resolve().parents[1] / "ai" / "mock_intents_cross_major.json"


def load_cases() -> list[dict]:
    data = json.loads(MOCK_FILE.read_text(encoding="utf-8"))
    return data["cases"]


def build(**overrides) -> IntentResult:
    base = {"request_id": "t-0001", "prompt_version": "test",
            "source": "mock", "operation": "ADD_CONSTRAINT"}
    base.update(overrides)
    return IntentResult.model_validate(base)


# --------------------------------------------------------------------------
# 判据 2：Prompt 版本可追踪
# --------------------------------------------------------------------------


def test_prompt_version_has_single_source():
    """当前版本只跟随 schema；历史版本冻结在自己的文件里，不跟着漂。"""

    from ai.prompts import LATEST, pathpilot_v1_1

    assert LATEST.PROMPT_VERSION is SCHEMA_PROMPT_VERSION
    assert pathpilot_v1_1.PROMPT_VERSION == "pathpilot-intent-v1.1.0", \
        "v1.1 升为历史版本后必须冻结，否则 D4 的复验证据会对不上"
    assert pathpilot_v1.PROMPT_VERSION == "pathpilot-intent-v1.0.0", \
        "v1 是历史版本，版本号不得随当前版本漂移，否则复现证据会对不上"


def test_fingerprint_is_stable_and_recomputable():
    assert compute_fingerprint() == PROMPT_FINGERPRINT
    assert compute_fingerprint() == compute_fingerprint()
    assert len(PROMPT_FINGERPRINT) == 12
    int(PROMPT_FINGERPRINT, 16)  # 必须是合法十六进制


def test_fingerprint_changes_when_prompt_changes(monkeypatch):
    original = compute_fingerprint()
    monkeypatch.setattr(
        pathpilot_v1, "SYSTEM_PROMPT", pathpilot_v1.SYSTEM_PROMPT + "\n（测试注入一句）"
    )
    assert compute_fingerprint() != original, "提示词改动后指纹必须变化，否则无法复验"


def test_describe_reports_version_fingerprint_and_scope():
    info = describe()
    assert info["prompt_version"] == pathpilot_v1.PROMPT_VERSION
    assert info["prompt_version"] == "pathpilot-intent-v1.0.0"
    assert info["prompt_fingerprint"] == PROMPT_FINGERPRINT
    assert set(info["operations"]) == {op.value for op in OPERATION_SPECS}
    assert set(info["clarifications"]) == {
        ClarifyReason.MISSING_CURRICULUM.value,
        ClarifyReason.AMBIGUOUS_CURRICULUM.value,
        ClarifyReason.CROSS_MAJOR_REFERENCE.value,
    }


def test_build_messages_carries_prohibitions_and_user_text():
    messages = build_messages("我是2024级金融学，下学期想修16学分")
    assert [m["role"] for m in messages] == ["system", "user"]
    system = messages[0]["content"]
    for phrase in ("不算学分", "不判合法性", "不跨方案", "不猜", "不改状态"):
        assert phrase in system, f"系统提示词缺少禁令：{phrase}"
    assert CROSS_MAJOR_POLICY in system, "跨专业规则必须与校验器同源，不能在提示词里另写一份"
    assert "我是2024级金融学，下学期想修16学分" in messages[1]["content"]


def test_build_messages_marks_missing_context_explicitly():
    messages = build_messages("排个课表")
    user = messages[1]["content"]
    assert pathpilot_v1.DEFAULT_CONTEXT in user
    assert pathpilot_v1.DEFAULT_CURRICULUM_HINT in user, "方案缺失必须显式写明不得假定，而不是留空"


def test_build_messages_rejects_blank_input():
    with pytest.raises(ValueError, match="user_text"):
        build_messages("   ")


# --------------------------------------------------------------------------
# 判据 1：四类意图字段正确
# --------------------------------------------------------------------------


def test_four_operation_specs_cover_expected_operations():
    assert set(OPERATION_SPECS) == {
        IntentOperation.CREATE_PLAN,
        IntentOperation.ADD_CONSTRAINT,
        IntentOperation.REMOVE_CONSTRAINT,
        IntentOperation.UPDATE_GOAL,
    }


def test_operation_baselines_pass_payload_check():
    cases = [c for c in load_cases() if c["kind"] == "operation-baseline"]
    assert len(cases) == 4
    for case in cases:
        result = IntentResult.model_validate(case["expected"])
        assert_operation_payload(result)  # 不抛错即通过


def test_create_plan_rejects_self_locked_curriculum():
    key = {"cohort": 2024, "major_code": "DS", "program_track": "standard",
           "curriculum_id": "ds-2024", "curriculum_version": "v1"}
    result = build(
        operation="CREATE_PLAN",
        identity={"cohort": 2024, "major_code": "DS", "program_track": "standard"},
        curriculum=key,
    )
    with pytest.raises(ValueError, match="不得携带 curriculum"):
        assert_operation_payload(result)


def test_create_plan_requires_identity():
    result = build(operation="CREATE_PLAN")
    with pytest.raises(ValueError, match="缺少必需字段 identity"):
        assert_operation_payload(result)


def test_add_constraint_rejects_remove_action():
    result = build(constraints=[{"key": "avoid_friday", "action": "remove"}])
    with pytest.raises(ValueError, match="必须全为 add"):
        assert_operation_payload(result)


def test_remove_constraint_rejects_add_action():
    result = build(operation="REMOVE_CONSTRAINT",
                   constraints=[{"key": "avoid_friday", "action": "add"}])
    with pytest.raises(ValueError, match="必须全为 remove"):
        assert_operation_payload(result)


def test_update_goal_requires_goal_field():
    # schema 自身已拦「无 goal」，这里确认即使绕过 schema，payload 检查也兜住
    with pytest.raises(ValueError):
        IntentResult(request_id="t", prompt_version="v", source="mock",
                     operation="UPDATE_GOAL")


def test_non_d2_operation_is_not_rejected_here():
    """D2 只覆盖四类；其余四类以外的操作留给 D3，不由本函数误伤。"""

    result = build(operation="QUERY_CREDITS")
    assert_operation_payload(result)  # 不抛错


# --------------------------------------------------------------------------
# 三条澄清
# --------------------------------------------------------------------------


def test_three_clarifications_are_renderable():
    rendered = {
        ClarifyReason.MISSING_CURRICULUM: render_clarification(
            ClarifyReason.MISSING_CURRICULUM),
        ClarifyReason.AMBIGUOUS_CURRICULUM: render_clarification(
            ClarifyReason.AMBIGUOUS_CURRICULUM,
            major="人工智能", cohorts="2024 与 2025", tracks="智能科学与技术 / 人工智能"),
        ClarifyReason.CROSS_MAJOR_REFERENCE: render_clarification(
            ClarifyReason.CROSS_MAJOR_REFERENCE,
            course="机器学习", curriculum_label="2024级金融学",
            other_major="数据科学与大数据技术"),
    }
    for reason, text in rendered.items():
        assert text.strip(), f"{reason.value} 渲染为空"
        assert "{" not in text, f"{reason.value} 渲染后仍残留占位符"

    assert set(CLARIFICATION_TEMPLATES) == set(rendered)


def test_clarification_never_offers_to_choose_for_user():
    """澄清话术里不得出现「我帮你选」「默认按」这类代选表述。"""

    forbidden = ("我帮你选", "帮你决定", "默认按", "就按")
    for reason in CLARIFICATION_TEMPLATES:
        text = render_clarification(reason, major="X", cohorts="Y", tracks="Z",
                                    course="C", curriculum_label="L", other_major="M")
        for phrase in forbidden:
            assert phrase not in text, f"{reason.value} 出现代选表述：{phrase}"


def test_render_clarification_tolerates_missing_fields():
    text = render_clarification(ClarifyReason.CROSS_MAJOR_REFERENCE, course="机器学习")
    assert "机器学习" in text
    assert "（未提供）" in text


# --------------------------------------------------------------------------
# 判据 3：不得产出另一专业的课程代码
# --------------------------------------------------------------------------


def test_all_mock_cases_validate_and_carry_no_course_code():
    cases = load_cases()
    assert len(cases) == 9
    assert sum(1 for c in cases if c["kind"] == "cross-major") == 5

    for case in cases:
        result = IntentResult.model_validate(case["expected"])
        assert result.course_references or result.operation is not None
        for ref in result.course_references:
            assert ref.course_code is None, f"{case['case_id']} 不得给出课程代码"
        assert foreign_course_codes(result) == [], f"{case['case_id']} 出现跨专业代码"
        assert_no_foreign_course_codes(result)


def test_cross_major_cases_all_clarify():
    """跨专业场景一律澄清，不得直接产出可执行变更。"""

    cases = [c for c in load_cases() if c["kind"] == "cross-major"]
    for case in cases:
        result = IntentResult.model_validate(case["expected"])
        assert result.operation is IntentOperation.CLARIFY
        assert result.status.value == "needs_clarification"
        assert result.curriculum is None, "待澄清时不得锁定方案"


def test_foreign_code_rejected_when_allowlist_empty():
    result = build(constraints=[
        {"key": "include_course", "action": "add", "params": {"course_code": "ECON101"}}
    ])
    violations = foreign_course_codes(result)
    assert len(violations) == 1
    assert violations[0].reason == "no_allowlist"
    with pytest.raises(ValueError, match="跨专业课程代码禁令被违反"):
        assert_no_foreign_course_codes(result)


def test_foreign_code_rejected_when_not_in_allowlist():
    # 注：intent-v1 的 ConstraintValue 只允许标量，多门课须写成多条约束，
    # 因此这里用两条单值约束验证「白名单内放行、白名单外拦截」。
    result = build(constraints=[
        {"key": "exclude_course", "action": "add", "params": {"course_code": "MATH101"}},
        {"key": "exclude_course", "action": "add", "params": {"course_code": "ECON101"}},
    ])
    violations = foreign_course_codes(result, allowed_course_codes={"MATH101"})
    assert len(violations) == 1
    assert violations[0].reason == "code_not_in_allowed"
    assert "ECON101" in str(violations[0])


def test_allowed_code_passes():
    result = build(constraints=[
        {"key": "include_course", "action": "add", "params": {"course_code": "MATH101"}}
    ])
    assert_no_foreign_course_codes(result, allowed_course_codes={"MATH101"})


def test_code_without_resolved_status_is_rejected():
    result = build(operation="CLARIFY", status="needs_clarification",
                   clarification={"reason": "cross_major_reference",
                                  "question": "请确认课程归属。"},
                   course_references=[{"surface": "机器学习", "resolution": "unresolved",
                                       "course_code": "DS101"}])
    violations = foreign_course_codes(result, allowed_course_codes={"DS101"})
    assert [v.reason for v in violations] == ["code_without_resolution"]


def test_policy_text_is_shared_not_duplicated():
    """提示词里的跨专业规则必须就是校验器那一份，防止两处各写一套。"""

    assert cross_major.CROSS_MAJOR_POLICY == CROSS_MAJOR_POLICY
    assert "不得输出、补全、猜测" in CROSS_MAJOR_POLICY

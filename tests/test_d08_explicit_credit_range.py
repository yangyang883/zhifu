"""D08：显式学分区间不得被软硬分流误撤。

真实缺陷来源：`artifacts/member1-agent-model/d08-memory-multiturn.jsonl` 第 4 轮。
用户说「按我刚确认的偏好，规划下学期 12 到 16 学分的方案。」
真实 qwen-plus 正确产出 `goal.credit_range = [12, 16]`，但 D07 的软硬兜底只认
「必须/上限/区间」这类硬性措辞，把这句判成软目标，把区间撤成 null——
规划因此丢掉用户明确给出的学分边界。修法：两端都说了就是硬边界。
"""

from __future__ import annotations

import pytest

from ai.intent_schema import IntentOperation, IntentStatus, Scope
from ai.resolution import _EXPLICIT_CREDIT_RANGE, apply
from ai.turn_context import TurnContext
from backend.app.contracts.v3 import CurriculumKey

CURRICULUM = CurriculumKey(cohort=2025, major_code="080910T", program_track="none",
                           curriculum_id="uibe-2025-080910T-none", curriculum_version="1")


def context() -> TurnContext:
    return TurnContext(request_id="d08", student_id="workflow-demo", session_id="sess-d08",
                       curriculum=CURRICULUM, turn_index=4, state_version=4)


def plan_intent(**goal) -> dict:
    return {
        "request_id": "d08", "prompt_version": "pathpilot-intent-v1.2.9", "source": "qwen",
        "model": "qwen-plus", "operation": IntentOperation.CREATE_PLAN.value,
        "status": IntentStatus.OK.value, "confidence": 0.98, "read_only": False,
        "requires_confirmation": False, "constraints": [], "goal": goal,
    }


@pytest.mark.parametrize("text", [
    "规划下学期 12 到 16 学分的方案。",
    "下学期想修 12-16 学分。",
    "12 至 16 个学分都行。",
    "帮我做个 12~16 学分 的安排。",
])
def test_explicit_two_ended_range_is_detected(text):
    assert _EXPLICIT_CREDIT_RANGE.search(text)


def test_explicit_range_survives_soft_filter():
    result = apply(plan_intent(credit_range=[12, 16], target_credits=None, partial=True),
                   "按我刚确认的偏好，规划下学期 12 到 16 学分的方案。", context())

    assert result.payload["goal"]["credit_range"] == [12, 16]
    assert any("显式区间" in note for note in result.notes)
    assert not any("撤销 credit_range" in note for note in result.notes)


def test_soft_point_target_is_still_stripped():
    """回归 D07 的原始动机：模型把软目标塞成 [15,15] 时仍要撤掉。"""
    result = apply(plan_intent(credit_range=[15, 15], target_credits=15, partial=True),
                   "希望目标学分是 15 学分。", context())

    assert result.payload["goal"]["credit_range"] is None
    assert result.payload["goal"]["target_credits"] == 15
    assert any("撤销 credit_range" in note for note in result.notes)


def test_single_end_modification_keeps_range_by_marker():
    result = apply(plan_intent(credit_range=[None, 22], partial=True),
                   "把上限改成 22 学分。", context())

    assert result.payload["goal"]["credit_range"] == [None, 22]


def test_must_wording_keeps_range_without_explicit_range():
    result = apply(plan_intent(credit_range=[18, 18], partial=True),
                   "必须修 18 学分。", context())

    assert result.payload["goal"]["credit_range"] == [18, 18]

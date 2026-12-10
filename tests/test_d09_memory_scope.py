"""D09 决策 4：长期记忆作用域只按用户原话定。

判据
====
1. 「下学期想……」「这学期……」默认属于当前规划，不生成长期记忆候选；
2. 只有明确长期表达（以后 / 每学期 / 一直 …）或明确要求记忆（记住 / 记一下）才给 long_term；
3. 降级只改模型输出的作用域字段，不改用户原话、不新增问句模板；
4. 确认/删除记忆是生命周期动作，`memory` 承载的是"目标是哪一条"，不得降级。
"""

from __future__ import annotations

import json

import pytest

from ai.intent_parser import IntentParser
from ai.intent_schema import Scope
from ai.memory_keys import (
    has_long_term_cue,
    is_current_term_scoped,
    memory_scope_for,
)
from ai.provider import ModelResponse
from ai.turn_context import TurnContext

FIN_2024 = {"cohort": 2024, "major_code": "DEMO-FIN", "program_track": "none",
            "curriculum_id": "fin-2024", "curriculum_version": "mock-v1"}


def make_context(**extra) -> TurnContext:
    base = {"request_id": "req-d9", "student_id": "stu-1", "session_id": "sess-1",
            "curriculum": FIN_2024, "turn_index": 2, "state_version": 1}
    base.update(extra)
    return TurnContext.model_validate(base)


class _Stub:
    """只回放固定 JSON，用来验证 qwen 路径上的作用域闸门。"""

    def __init__(self, payload: dict) -> None:
        self.content = json.dumps(payload, ensure_ascii=False)
        self.config = type("Cfg", (), {"model": "qwen-plus"})()

    def chat_json(self, messages, *, source="qwen", request_id=None, **kwargs):
        return ModelResponse(content=self.content, request_id=request_id or "r",
                             model=self.config.model, source=source, raw_snippet="")


def parse(text: str, payload: dict) -> tuple:
    parser = IntentParser(mode="qwen", provider=_Stub(payload))
    return parser.parse(text, make_context()), parser


def long_term_payload() -> dict:
    """把「下学期想……」误写成长期偏好的典型模型输出。"""
    return {
        "operation": "ADD_CONSTRAINT",
        "constraints": [{"key": "avoid_early_class", "action": "add", "scope": "long_term"}],
        "memory": {"key": "avoid_early_class", "value": "true",
                   "scope": "long_term", "confirm_required": True},
        "requires_confirmation": True,
    }


# ---------------------------------------------------------------- 词表判据


@pytest.mark.parametrize("text", [
    "下学期想修 12 到 16 学分",
    "这学期别给我排早八",
    "本轮先按 16 学分排",
    "今年想早点修完",
])
def test_term_scoped_text_has_no_long_term_cue(text):
    assert has_long_term_cue(text) is False
    assert memory_scope_for(text) is Scope.CURRENT_PLAN


def test_current_term_scoped_helper():
    assert is_current_term_scoped("下学期想修 12 学分") is True
    assert is_current_term_scoped("以后下学期也别排早八") is False


@pytest.mark.parametrize("text", [
    "以后都别给我排早八",
    "我每学期都不想上周五的课",
    "一直不喜欢上午第一二节",
    "记住我不喜欢早八",
    "记一下：下午别给我排课",
])
def test_explicit_long_term_text_is_recognised(text):
    assert has_long_term_cue(text) is True
    assert memory_scope_for(text) is Scope.LONG_TERM


# ---------------------------------------------------------------- 闸门本体


def test_scope_gate_downgrades_long_term_constraint_and_drops_memory():
    payload = long_term_payload()
    notes = IntentParser.apply_memory_scope(payload, "下学期想修 12 到 16 学分，别排早八")
    assert "memory" not in payload
    assert payload["constraints"][0]["scope"] == "current_plan"
    assert any("memory" in note for note in notes)
    assert any("current_plan" in note for note in notes)


def test_scope_gate_keeps_explicit_long_term():
    payload = long_term_payload()
    assert IntentParser.apply_memory_scope(payload, "以后都别给我排早八") == []
    assert payload["constraints"][0]["scope"] == "long_term"
    assert payload["memory"]["scope"] == "long_term"


def test_scope_gate_leaves_memory_lifecycle_actions_alone():
    payload = {"operation": "CONFIRM_MEMORY", "memory_id": "mem-1",
               "memory": {"key": "avoid_early_class", "value": "true",
                          "scope": "long_term", "confirm_required": True}}
    assert IntentParser.apply_memory_scope(payload, "确认这条早八偏好") == []
    assert payload["memory"]["key"] == "avoid_early_class"


# ---------------------------------------------------------------- 端到端（qwen 路径）


def test_qwen_casual_term_request_produces_no_memory_candidate():
    result, parser = parse("下学期想修 12 到 16 学分，最好别排早八", long_term_payload())
    assert result.memory is None
    assert all(item.scope is Scope.CURRENT_PLAN for item in result.constraints)
    assert any("current_plan" in note for note in parser.last_resolution_notes)


def test_qwen_explicit_long_term_request_keeps_candidate():
    result, _ = parse("以后每学期都别给我排早八", long_term_payload())
    assert result.memory is not None
    assert result.memory.scope is Scope.LONG_TERM
    assert result.requires_confirmation is True
    assert result.constraints[0].scope is Scope.LONG_TERM


def test_qwen_remember_request_keeps_candidate():
    result, _ = parse("记住我不喜欢早八", long_term_payload())
    assert result.memory is not None
    assert result.memory.scope is Scope.LONG_TERM

"""把写成正文的工具请求还原成结构化调用（真实 qwen-plus 会偶发这种输出）。

回收的边界必须窄：整体就是一次调用、工具已注册、参数过同一套 schema。
否则 `recommend_courses({"goal":"就业"})` 会被当成回答念给用户——这正是
D10 真实探针里第一次失败的原因。
"""

import json

import pytest

from ai import errors
from ai.agent_protocol import parse_agent_message, tool_validators

TOOLS = [{"type": "function", "function": {
    "name": "recommend_courses", "description": "recommend",
    "parameters": {"type": "object", "properties": {
        "goal": {"type": "string"}, "queries": {"type": "array", "items": {"type": "string"}},
    }, "required": ["goal", "queries"], "additionalProperties": False},
}}]


def validators():
    return tool_validators(TOOLS)


def message(content, *, finish_reason="stop", calls=None):
    body = {"role": "assistant", "content": content}
    if calls is not None:
        body["tool_calls"] = calls
    return body


def test_textual_call_is_recovered_not_shown_as_answer():
    call = 'recommend_courses({"goal": "就业", "queries": ["数据岗", "SQL"]})'
    content, calls = parse_agent_message(message(call), "stop", validators(), frozenset())
    assert content is None, "写成正文的调用不能被当成回答"
    assert len(calls) == 1 and calls[0].name == "recommend_courses"
    assert calls[0].arguments == {"goal": "就业", "queries": ["数据岗", "SQL"]}
    assert calls[0].call_id.startswith("textual-")


def test_json_style_textual_call_is_recovered():
    content = json.dumps({"name": "recommend_courses",
                          "arguments": {"goal": "保研", "queries": ["数据库"]}}, ensure_ascii=False)
    _, calls = parse_agent_message(message(content), "stop", validators(), frozenset())
    assert calls and calls[0].name == "recommend_courses"


def test_unregistered_tool_in_prose_is_a_protocol_error():
    with pytest.raises(errors.AIError) as caught:
        parse_agent_message(message('drop_tables({"all": true})'), "stop", validators(), frozenset())
    assert caught.value.code == errors.SCHEMA_INVALID


def test_invalid_arguments_in_prose_are_rejected():
    with pytest.raises(errors.AIError) as caught:
        parse_agent_message(message('recommend_courses({"goal": "就业"})'), "stop", validators(), frozenset())
    assert caught.value.code == errors.SCHEMA_INVALID


def test_ordinary_answer_with_parentheses_is_left_alone():
    text = "数据库系统（CMP252）是 3 学分，建议先看大纲。"
    content, calls = parse_agent_message(message(text), "stop", validators(), frozenset())
    assert content == text and calls == ()


def test_structured_call_still_wins_over_recovery():
    structured = [{"id": "c1", "type": "function", "function": {
        "name": "recommend_courses", "arguments": '{"goal":"保研","queries":["数据库"]}'}}]
    content, calls = parse_agent_message(message("顺便说一句", calls=structured), "tool_calls",
                                         validators(), frozenset())
    assert content == "顺便说一句" and [call.call_id for call in calls] == ["c1"]


def test_recovered_call_does_not_bypass_evidence_check():
    """回收只影响"形状"，不放松证据：正文里的非法编号仍然要报错。"""
    with pytest.raises(errors.AIError) as caught:
        parse_agent_message(message("答案见 [[9]]。"), "stop", validators(), frozenset())
    assert caught.value.code == errors.SCHEMA_INVALID


def test_short_numeric_marker_is_bound_to_this_turn_evidence():
    """模型常把 `request:3` 写成 `[[3]]`：必须绑回本轮真实 ID，而不是当成新编号。"""
    content, _ = parse_agent_message(message("目录第 3 页写了要求 [[3]]。"), "stop",
                                     validators(), frozenset({"req-1:3", "req-1:4"}))
    assert "[[req-1:3]]" in content


def test_short_marker_without_matching_evidence_is_rejected():
    import pytest as _pytest

    with _pytest.raises(errors.AIError):
        parse_agent_message(message("要求见 [[9]]。"), "stop", validators(), frozenset({"req-1:3"}))


def test_ambiguous_suffix_is_not_guessed():
    """两个不同请求的 3 号证据同时出现时，简写有歧义，必须报错而不是随便挑一个。"""
    import pytest as _pytest

    with _pytest.raises(errors.AIError):
        parse_agent_message(message("见 [[3]]。"), "stop", validators(),
                            frozenset({"req-1:3", "req-2:3"}))


def test_python_keyword_style_call_is_recovered():
    content = 'recommend_courses(goal="就业", queries=["数据库", "SQL"])'
    recovered_content, calls = parse_agent_message(message(content), "stop", validators(), frozenset())
    assert recovered_content is None
    assert calls[0].arguments == {"goal": "就业", "queries": ["数据库", "SQL"]}


def test_english_sentence_with_parentheses_stays_a_normal_answer():
    text = "See (appendix) for details."
    content, calls = parse_agent_message(message(text), "stop", validators(), frozenset())
    assert content == text and calls == ()

def test_textual_recovery_never_creates_a_business_proposal():
    registered = tool_validators([{"type": "function", "function": {
        "name": "propose_action", "description": "Propose a formal action", "parameters": {"type": "object"},
    }}])
    with pytest.raises(errors.AIError) as caught:
        parse_agent_message(message('propose_action({"kind":"CONFIRM_PLAN"})'), "stop", registered, frozenset())
    assert caught.value.code == errors.SCHEMA_INVALID

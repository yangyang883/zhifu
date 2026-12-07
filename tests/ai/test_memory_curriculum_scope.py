"""D5 验收（AI 侧）：记忆的作用域隔离与跨会话行为。

清单 V3 附加项：「换专业不删除长期偏好，但不得把旧专业已修课程迁移为认证事实」。
AI 侧能证明的是三件事：
1. 换会话（session_id 变化）不改变解析结果——AI 只依赖上下文，不靠进程内状态；
2. 长期偏好由上下文携带，AI 不重复提案、也不因换专业产出删除；
3. 旧方案的课程名/学分不被写成 `scope=fact` 的约束，也不被换算成事实。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai.adapters.to_v3 import context_to_v3, project_to_v3
from ai.intent_parser import IntentParser
from ai.intent_schema import IntentOperation, Scope
from ai.memory_keys import canonical_content, canonical_memory_key
from ai.turn_context import TurnContext
from backend.app.contracts.v3 import CurriculumKey

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = json.loads((ROOT / "ai" / "fixtures" / "d05_memory.json").read_text(encoding="utf-8"))["scripts"][0]

FIN = CurriculumKey(cohort=2024, major_code="DEMO-FIN", program_track="none",
                    curriculum_id="fin-2024", curriculum_version="mock-v1")
LONG_TERM = {"key": "avoid_early_class", "action": "add", "scope": "long_term"}
#: 组员3 的 MemoryGuard 在建候选后下发；AI 只指认，不生成
PENDING_EARLY = {"memory_id": "mem-avoid-early-001", "key": "avoid_early_class",
                 "value": "true", "scope": "long_term", "source": "user",
                 "status": "pending", "curriculum_id": "fin-2024"}


def context(session: str, *, turn: int = 1, **extra) -> TurnContext:
    base = {"request_id": f"req-{session}-{turn}", "student_id": "stu-1",
            "session_id": session, "curriculum": FIN, "turn_index": turn, "state_version": 1}
    base.update(extra)
    return TurnContext.model_validate(base)


def parse(text: str, ctx: TurnContext):
    return IntentParser(mode="mock").parse(text, ctx)


# ---------------------------------------------------------------- 1. 跨会话脚本


def test_cross_session_script_matches_expectations():
    """会话 A 记偏好 → 确认 → 会话 B 恢复：逐轮断言意图、作用域与待确认标志。

    每一轮的上下文都有**真实来源**，不再用一个 `index > 1` 的开关假装"偏好已生效"：
    - 第 2 轮"确认"：ID 来自后端建完候选后下发的 `pending_memory`；
    - 第 3~6 轮（会话 B）：已确认的偏好由后端恢复进 `effective_state`；
    - 第 6 轮删除：`effective_state` 里没有记忆 ID，所以必须澄清——这正是不许拿
      `key` 当身份的证据。
    """

    parser = IntentParser(mode="mock")
    for index, turn in enumerate(SCRIPT["turns"], start=1):
        extra: dict = {}
        if index == 2:
            extra["pending_memory"] = PENDING_EARLY
        if turn["session"] == "sess-b":
            extra["effective_state"] = [LONG_TERM]
        ctx = context(turn["session"], turn=index, **extra)
        result = parser.parse(turn["user"], ctx)
        expect = turn["expect"]
        where = f"{SCRIPT['script_id']} #{index} {turn['user']}"
        if "operation" in expect:
            assert result.operation.value == expect["operation"], where
        if "scope" in expect:
            assert [item.scope.value for item in result.constraints] == [expect["scope"]], where
        if "requires_confirmation" in expect:
            assert result.requires_confirmation is expect["requires_confirmation"], where
        if "clarify_reason" in expect:
            assert result.clarification is not None, where
            assert result.clarification.reason.value == expect["clarify_reason"], where


def test_same_utterance_across_sessions_is_identical():
    """换个 session_id 解析同一句话，结果必须一致；AI 不得依赖进程内记忆。"""

    text = "这周先别排早八"
    a = parse(text, context("sess-a"))
    b = parse(text, context("sess-b", turn=9))
    assert (a.operation, a.requires_confirmation) == (b.operation, b.requires_confirmation)
    assert [item.scope for item in a.constraints] == [item.scope for item in b.constraints]


def test_confirmed_long_term_is_not_re_proposed_by_ai():
    """上下文已带长期偏好时，普通排课请求不得再产出一条重复的长期提案。"""

    result = parse("帮我排一份2024级金融学下学期的课",
                   context("sess-b", effective_state=[LONG_TERM]))
    assert result.operation is IntentOperation.CREATE_PLAN
    assert result.constraints == []
    assert result.memory is None
    assert result.requires_confirmation is False


# ---------------------------------------------------------------- 2. 换专业的作用域隔离


def test_switch_keeps_long_term_and_moves_no_fact():
    result = parse("换成2025级数据科学，以前修的学分还算吗",
                   context("sess-a", effective_state=[LONG_TERM]))
    assert result.operation is IntentOperation.SWITCH_CURRICULUM
    assert result.constraints == []          # 不因换专业发出 remove
    assert result.memory is None             # 不产生记忆删除提案
    assert result.requires_confirmation is False


def test_switch_never_emits_fact_scoped_constraint():
    result = parse("换成2025级数据科学，以前修的学分还算吗", context("sess-a"))
    assert all(item.scope is not Scope.FACT for item in result.constraints)


def test_old_major_course_name_stays_unresolved_after_switch():
    """换方案后旧专业课程名仍然不给代码：跨专业禁令不因上下文里有旧状态而放宽。"""

    ctx = context("sess-a", effective_state=[
        {"key": "include_course", "action": "add", "scope": "current_plan",
         "params": {"course_code": "SIM-101"}},
    ])
    result = IntentParser(mode="mock").parse("「国际贸易实务」能算我的专业选修吗", ctx)
    assert result.course_references
    assert all(item.resolution == "unresolved" for item in result.course_references)
    assert all(item.course_code is None for item in result.course_references)


# ---------------------------------------------------------------- 3. C14 复核（记忆路径同样不造档案）


def test_memory_context_without_profile_still_projects():
    """D4 的 C14：身份可信即可，profile 可空。记忆类意图同样适用。"""

    result = parse("以后都尽量别给我排早八", context("sess-a"))
    projection = project_to_v3(result, context=context_to_v3(context("sess-a")))
    assert projection.losses == []
    assert projection.payload["entities"].get("profile") is None


def test_memory_context_without_curriculum_is_rejected_by_backend():
    """未绑定培养方案时长期偏好可存、事实不可存——AI 侧只保证不伪造，判定归 MemoryGuard。"""

    result = parse("以后都尽量别给我排早八", context("sess-a"))
    assert result.curriculum is None
    projection = project_to_v3(result, context=context_to_v3(context("sess-a")))
    assert projection.payload["constraints"][0]["scope"] == "long_term"


# ---------------------------------------------------------------- 4. 去重前提


def test_canonical_content_does_not_depend_on_session_or_request():
    """去重用的内容串不能含 session / request：否则跨会话又被当成新记忆。"""

    key = canonical_memory_key("以后都尽量别给我排早八")
    first = canonical_content(key)
    second = canonical_content(canonical_memory_key("这学期先别排早八"))
    assert first == second == "avoid_early_class=true"
    assert "req-" not in first and "sess-" not in first

"""真实调用接线（集成阶段）：这两处修好了才能跑组员3 的第 2、5 项任务。

背景：`IntentParser._from_qwen` 此前只把用户原话发给模型，`render_turn_context`
也不渲染 `pending_memory`。mock 路径靠 `apply_resolution` 兜住了指代与作用域，
真实模式没有这一层兜底，于是：

- 「确认那条早八偏好」在真实模型下无从指认目标（模型看不到后端下发的 ID）；
- 多轮局部修改没有上文（模型看不到当前方案、生效偏好、上一轮待澄清）。

两条断言都指向"发给模型的内容"，不是内部结果，所以用 spy 抓 messages 而不是断言最终 payload。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from ai.intent_parser import IntentParser
from ai.intent_schema import ClarifyReason, IntentOperation
from ai.prompts import build_messages, render_turn_context
from ai.provider import ModelResponse
from ai.turn_context import PendingMemory, TurnContext

CURRICULUM = {
    "cohort": 2024, "major_code": "DEMO-FIN", "program_track": "none",
    "curriculum_id": "fin-2024", "curriculum_version": "mock-v1",
}

CLARIFY_PAYLOAD = {
    "operation": "CLARIFY",
    "status": "needs_clarification",
    "clarification": {
        "reason": "target_confirmation_required",
        "question": "要确认哪一条长期偏好？",
        "missing_fields": ["memory_id"],
    },
}


class _SpyProvider:
    """只记录发出去的 messages，不联网。"""

    def __init__(self) -> None:
        self.config = SimpleNamespace(model="spy-qwen", base_url="http://spy", timeout=1.0)
        self.sent: list[list[dict[str, str]]] = []

    def chat_json(self, messages, *, source="qwen", request_id=None, **kwargs):
        self.sent.append(messages)
        return ModelResponse(
            content=json.dumps(CLARIFY_PAYLOAD, ensure_ascii=False),
            request_id=request_id or "",
            model=self.config.model,
            source="qwen",
            raw_snippet="[SPY]",
            latency_ms=1.0,
        )


def _context(**extra) -> TurnContext:
    return TurnContext.model_validate({
        "request_id": "r1", "student_id": "S1", "session_id": "s1",
        "curriculum": CURRICULUM, "turn_index": 2, "state_version": 2, **extra,
    })


# ---------------------------------------------------------------- 上下文渲染


def test_render_turn_context_includes_pending_memory():
    """后端下发过候选却不渲染，模型只能编 ID——这是集成阶段最危险的一种"猜"。"""

    context = _context(pending_memory={
        "memory_id": "mem-abc12345", "key": "avoid_early_class", "value": "true",
        "scope": "long_term", "source": "user",
    })
    rendered = render_turn_context(context)
    assert "mem-abc12345" in rendered
    # 条目与 ID 分开写：模型此前把两者混成 `{id, value}`，缺了 key
    assert "key=avoid_early_class" in rendered
    assert 'value="true"' in rendered
    assert "待确认记忆" in rendered


def test_render_turn_context_without_pending_memory_stays_quiet():
    """没有待确认记忆时不许凭空出现一行，否则模型会去找不存在的 ID。"""

    assert "待确认记忆" not in render_turn_context(_context())


def test_render_turn_context_carries_curriculum_and_state():
    """多轮局部修改依赖这些行；少了它们，真实模式退化成单轮。"""

    context = _context(effective_state=[{"key": "avoid_early_class", "action": "add",
                                        "scope": "current_plan"}])
    rendered = render_turn_context(context)
    assert "2024 级 DEMO-FIN" in rendered
    assert "生效中的偏好" in rendered


# ---------------------------------------------------------------- 真实路径接线


def test_qwen_path_sends_rendered_context_to_model():
    """mock 有 apply_resolution 兜底，真实调用没有；必须真的把上下文发出去。"""

    provider = _SpyProvider()
    parser = IntentParser(mode="qwen", provider=provider)
    context = _context(pending_memory={
        "memory_id": "mem-abc12345", "key": "avoid_early_class", "value": "true",
        "scope": "long_term", "source": "user",
    })

    parser.parse("确认这条早八偏好", context)

    assert len(provider.sent) == 1
    user_message = provider.sent[0][-1]["content"]
    assert "mem-abc12345" in user_message
    assert "2024 级 DEMO-FIN" in user_message


def test_qwen_messages_equal_public_builder_output():
    """脚本记录的"脱敏请求"必须与真实发出去的一致，否则证据失真。"""

    provider = _SpyProvider()
    parser = IntentParser(mode="qwen", provider=provider)
    context = _context()
    parser.parse("这周先别排早八", context)

    assert provider.sent[0] == build_messages("这周先别排早八",
                                              context=render_turn_context(context),
                                              curriculum=context.curriculum)


def test_curriculum_hint_does_not_contradict_the_context():
    """上下文已写 "2024 级 DEMO-FIN"，提示却写"未确定"——真模型因此追问了年级专业。"""

    context = _context()
    rendered = render_turn_context(context)
    messages = build_messages("我们专业大二下要修哪些课", context=rendered,
                              curriculum=context.curriculum)
    user_message = messages[-1]["content"]
    assert "2024 级 DEMO-FIN" in rendered
    assert "（已确定：2024 级 DEMO-FIN" in user_message
    assert "未确定" not in user_message


def test_missing_curriculum_keeps_the_explicit_placeholder():
    """没有方案时仍要显式说"未确定"，不能装作已知。"""

    context = TurnContext.model_validate({
        "request_id": "r2", "student_id": "S1", "session_id": "s1", "turn_index": 1,
    })
    user_message = build_messages("排个课表", context=render_turn_context(context),
                                  curriculum=context.curriculum)[-1]["content"]
    assert "未确定" in user_message


def test_pending_memory_id_is_carried_not_invented():
    """模型原样带出 ID 时，结果里必须就是这个 ID；投影要靠它生成 business_action。"""

    provider = _SpyProvider()
    provider_sent_id = "mem-abc12345"

    class _EchoProvider(_SpyProvider):
        def chat_json(self, messages, *, source="qwen", request_id=None, **kwargs):
            self.sent.append(messages)
            payload = dict(CLARIFY_PAYLOAD)
            payload["operation"] = IntentOperation.CONFIRM_MEMORY.value
            payload["status"] = "ok"
            payload["clarification"] = None
            payload["memory_id"] = provider_sent_id
            # 提出长期记忆时 schema 硬校验要求顶层也标记待确认（D5 判据 1）
            payload["requires_confirmation"] = True
            payload["memory"] = {"key": "avoid_early_class", "value": "true",
                                 "scope": "long_term", "confirm_required": True}
            return ModelResponse(content=json.dumps(payload, ensure_ascii=False),
                                 request_id=request_id or "", model="spy-qwen",
                                 source="qwen", raw_snippet="[SPY]", latency_ms=1.0)

    parser = IntentParser(mode="qwen", provider=_EchoProvider())
    result = parser.parse("确认这条早八偏好", _context(
        pending_memory=PendingMemory(memory_id=provider_sent_id, key="avoid_early_class",
                                     value="true", scope="long_term", source="user"),
    ))

    assert result.operation is IntentOperation.CONFIRM_MEMORY
    assert result.memory_id == provider_sent_id


# ---------------------------------------------------------------- 模型方言（真实联调发现）

import pytest  # noqa: E402

from ai import errors  # noqa: E402
from ai.intent_schema import normalize_model_payload  # noqa: E402


class _PayloadProvider(_SpyProvider):
    """按给定 payload 回话，用来复现真实模型的方言。"""

    def __init__(self, payload: dict) -> None:
        super().__init__()
        self.payload = payload

    def chat_json(self, messages, *, source="qwen", request_id=None, **kwargs):
        self.sent.append(messages)
        return ModelResponse(content=json.dumps(self.payload, ensure_ascii=False),
                             request_id=request_id or "", model="spy-qwen",
                             source="qwen", raw_snippet="[SPY]", latency_ms=1.0)


def test_projected_operation_names_are_normalized():
    """模型读的是 v3 契约，会说 PREFERENCE_UPDATE；不归一就等于 4 类操作全部不可达。"""

    payload = {"operation": "PLAN_UPDATE", "status": "ok"}
    notes = normalize_model_payload(payload)
    assert payload["operation"] == "UPDATE_GOAL"
    assert notes and "PLAN_UPDATE -> UPDATE_GOAL" in notes[0]

    for projected, internal in (("CREDIT_AUDIT", "QUERY_CREDITS"),
                                ("SCENARIO_SIMULATION", "SIMULATE_CHANGE")):
        item = {"operation": projected}
        normalize_model_payload(item)
        assert item["operation"] == internal, projected


def test_simulation_scope_is_redundant_only_for_read_only_simulation():
    readonly = {"operation": "SIMULATE_CHANGE", "read_only": True, "scope": "simulation"}
    writable = readonly | {"read_only": False}
    normalize_model_payload(readonly)
    normalize_model_payload(writable)
    assert "scope" not in readonly
    assert writable["scope"] == "simulation"


def test_preference_update_splits_by_action():
    """PREFERENCE_UPDATE 是投影名，方向只在 action 里；拆错方向等于执行相反的操作。"""

    add = {"operation": "PREFERENCE_UPDATE",
           "constraints": [{"key": "avoid_early_class", "action": "add"}]}
    normalize_model_payload(add)
    assert add["operation"] == "ADD_CONSTRAINT"

    remove = {"operation": "PREFERENCE_UPDATE",
              "constraints": [{"key": "avoid_early_class", "action": "remove"}]}
    normalize_model_payload(remove)
    assert remove["operation"] == "REMOVE_CONSTRAINT"


def test_mixed_direction_is_rejected_not_guessed():
    """add/remove 混在一起说明模型没分清要执行哪一类，猜一个比报错危险。"""

    payload = {"operation": "PREFERENCE_UPDATE",
               "constraints": [{"key": "avoid_early_class", "action": "add"},
                               {"key": "avoid_early_class", "action": "remove"}]}
    with pytest.raises(ValueError):
        normalize_model_payload(payload)


def test_qwen_preference_update_reaches_add_constraint():
    """端到端：真实模型最常见的说法必须落到 ADD_CONSTRAINT，而不是报未知操作。"""

    payload = {
        "schema_version": "intent-v1", "operation": "PREFERENCE_UPDATE", "status": "ok",
        "constraints": [{"key": "avoid_early_class", "action": "add", "params": {},
                         "scope": "long_term"}],
        "goal": None, "memory": None, "clarification": None,
        "requires_confirmation": True, "read_only": True,
    }
    parser = IntentParser(mode="qwen", provider=_PayloadProvider(payload))
    result = parser.parse("以后都尽量别给我排早八", _context())

    assert result.operation is IntentOperation.ADD_CONSTRAINT
    assert result.memory is not None and result.memory.key == "avoid_early_class"


def test_null_lists_are_not_a_crash():
    """模型把没填的列表写成 null；消解层按列表消费，曾直接 TypeError 裸崩。"""

    payload = {
        "operation": "SWITCH_CURRICULUM", "status": "ok",
        "constraints": None, "course_references": None, "identity_candidates": None,
        "identity": {"cohort": 2025, "major_name": "数据科学"},
    }
    parser = IntentParser(mode="qwen", provider=_PayloadProvider(payload))
    result = parser.parse("换成2025级数据科学", _context())

    assert result.operation is IntentOperation.SWITCH_CURRICULUM


def test_mixed_direction_surfaces_as_ambiguous_input():
    """归一层的 ValueError 必须转成可映射的错误码，不能漏成 500。"""

    payload = {"operation": "PREFERENCE_UPDATE", "status": "ok",
               "constraints": [{"key": "avoid_early_class", "action": "add"},
                               {"key": "friday_off", "action": "remove"}]}
    parser = IntentParser(mode="qwen", provider=_PayloadProvider(payload))
    with pytest.raises(errors.AIError) as caught:
        parser.parse("早八加上、周五去掉", _context())
    assert caught.value.code == errors.AMBIGUOUS_INPUT


def test_prompt_teaches_internal_operation_names():
    """根因在 prompt：它此前用投影名当操作名，模型照抄才被判非法。"""

    system = build_messages("x", context=render_turn_context(_context()))[0]["content"]
    assert "- ADD_CONSTRAINT：" in system
    assert "- REMOVE_CONSTRAINT：" in system
    assert "- QUERY_CREDITS：" in system
    assert "- UPDATE_GOAL：" in system
    assert "- SIMULATE_CHANGE：" in system
    # 投影名只许出现在"不要填"的说明里，不许再作为操作条目出现
    assert "- PREFERENCE_UPDATE：" not in system
    assert "不要写后端契约的投影名" in system


def test_bound_semester_planning_recovers_from_over_clarification():
    payload = json.loads(json.dumps(CLARIFY_PAYLOAD))
    payload["clarification"]["reason"] = "ambiguous_course_reference"
    parser = IntentParser(mode="qwen", provider=_PayloadProvider(payload))

    result = parser.parse("我们专业大二下要修哪些课", _context())

    assert result.operation is IntentOperation.CREATE_PLAN
    assert result.status.value == "ok"
    assert result.identity.major_code == "DEMO-FIN"
    assert result.identity.program_track == "none"


def test_pending_memory_recovers_from_over_clarification():
    payload = json.loads(json.dumps(CLARIFY_PAYLOAD))
    payload["clarification"]["reason"] = "missing_field"
    provider = _PayloadProvider(payload)
    context = _context(pending_memory={
        "memory_id": "mem-real-target", "key": "avoid_early_class", "value": "true",
        "scope": "long_term", "source": "user", "status": "pending",
    })

    result = IntentParser(mode="qwen", provider=provider).parse("确认刚才的长期偏好", context)

    assert result.operation is IntentOperation.CONFIRM_MEMORY
    assert result.memory_id == "mem-real-target"
    assert "mem-real-target" in provider.sent[0][-1]["content"]


def test_current_plan_is_sent_and_recovers_from_over_clarification():
    from backend.app.contracts.v3 import CurriculumKey, PlanVersion

    plan = PlanVersion(plan_id="plan-real-target", student_id="S1",
                       curriculum=CurriculumKey.model_validate(CURRICULUM), version=4,
                       status="draft", created_at="2026-12-08T00:00:00Z")
    provider = _PayloadProvider(json.loads(json.dumps(CLARIFY_PAYLOAD)))
    context = _context(current_plan=plan.model_dump(mode="json"))

    result = IntentParser(mode="qwen", provider=provider).parse("请正式确认刚才那个规划", context)

    assert result.operation is IntentOperation.CONFIRM_PLAN
    assert (result.plan_id, result.plan_version) == ("plan-real-target", 4)
    assert "plan-real-target" in provider.sent[0][-1]["content"]

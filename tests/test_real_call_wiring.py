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
    assert "avoid_early_class=true" in rendered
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
                                              context=render_turn_context(context))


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

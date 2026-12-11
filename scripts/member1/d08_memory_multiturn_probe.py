"""D08 多轮语义与记忆消费的真实模型探针（组员1）。

验证四件事，全部走真实 qwen-plus，prompt 与生产一致：

1. 「表达偏好」与「确认偏好」是**两个不同操作**：前者只能产生候选，不能直接写记忆；
2. 多条候选时，用户点名（「那条早八的」）必须命中正确那条，模型自选不算；
3. 模型自造的 ID 不得进入业务动作（候选集合外的 ID 被剥掉）；
4. 确认后的偏好在下一轮规划里被**消费**（进入生效状态），而不是再提一次候选。

用法（在仓库根目录）：
    PYTHONPATH=. PATHPILOT_AI_MODE=qwen python scripts/member1/d08_memory_multiturn_probe.py
"""

from __future__ import annotations

import json
import sys

from ai import errors
from ai.intent_parser import IntentParser
from ai.intent_schema import ConstraintDelta, ConstraintKey, Scope
from ai.provider import ProviderConfig, QwenProvider, load_dotenv
from ai.turn_context import PendingMemory, TurnContext
from backend.app.contracts.v3 import CurriculumKey

CURRICULUM = CurriculumKey(cohort=2025, major_code="080910T", program_track="none",
                           curriculum_id="uibe-2025-080910T-none", curriculum_version="1")

# 后端下发的候选：ID 由服务端生成，形状与 MemoryRepository 一致。
EARLY = PendingMemory(memory_id="7a2b3c4d-2222-4b3c-9d4e-1f2a3b4c5d6e",
                      key="avoid_early_class", value="true",
                      scope=Scope.LONG_TERM, source="qwen", status="pending")
GROUPS = PendingMemory(memory_id="9e788a4e-b5ab-5338-880c-34a89c66941c",
                       key="preferred_course_groups", value="通识课程",
                       scope=Scope.LONG_TERM, source="qwen", status="pending")
CONFIRMED_EARLY = ConstraintDelta(key=ConstraintKey.AVOID_EARLY_CLASS, action="add",
                                  params={"value": True}, scope=Scope.LONG_TERM)

TURNS = (
    ("t1_express_preference", "我下学期想避开早八的课。", dict()),
    ("t2_second_preference", "另外我比较想多修一点通识类的课。", dict()),
    ("t3_confirm_named", "确认那条早八的偏好。", dict(candidates=(EARLY, GROUPS))),
    ("t4_consume_confirmed", "按我刚确认的偏好，规划下学期 12 到 16 学分的方案。",
     dict(effective=[CONFIRMED_EARLY])),
)


def context(*, candidates=(), effective=(), version=3) -> TurnContext:
    fields = dict(request_id="d08-memory", student_id="workflow-demo", session_id="sess-d08",
                  curriculum=CURRICULUM, turn_index=version, state_version=version)
    if candidates:
        fields["pending_memory_candidates"] = list(candidates)
    if effective:
        fields["effective_state"] = list(effective)
    return TurnContext(**fields)


def record(event: dict) -> None:
    print(json.dumps(event, ensure_ascii=False), flush=True)


def main() -> int:
    load_dotenv()
    config = ProviderConfig.from_env()
    if not config.api_key:
        print("缺少 QWEN_API_KEY，无法进行真实模型探针。", file=sys.stderr)
        return 2
    record({"meta": {"model": config.model, "temperature": config.temperature,
                     "curriculum": CURRICULUM.curriculum_id, "turns": len(TURNS)}})

    with QwenProvider(config) as provider:
        parser = IntentParser(mode="qwen", provider=provider)
        version = 3
        for name, text, kwargs in TURNS:
            version += 1
            ctx = context(version=version, **kwargs)
            try:
                result, execution = parser.parse_with_execution(text, ctx)
            except errors.AIError as exc:
                record({"turn": name, "text": text, "error": exc.code,
                        "message": exc.message, "detail": exc.detail})
                continue
            payload = result.payload if hasattr(result, "payload") else result.model_dump()
            record({
                "turn": name,
                "text": text,
                "model_raw": (execution.content if execution else None),
                "provider_response_id": getattr(execution, "provider_response_id", None),
                "latency_ms": getattr(execution, "latency_ms", None),
                "usage": getattr(execution, "usage", None),
                "operation": payload.get("operation"),
                "status": payload.get("status"),
                "clarify_reason": (payload.get("clarification") or {}).get("reason"),
                "memory_id": payload.get("memory_id"),
                "memory_key": (payload.get("memory") or {}).get("key"),
                "constraint_keys": [item.get("key") for item in payload.get("constraints") or []],
                "constraints": payload.get("constraints"),
                "goal": payload.get("goal"),
                "notes": parser.last_resolution_notes,
            })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Bind member 1 parsers to server-owned RC4 context."""
from ai.adapters.to_v3 import project_to_v3
from ai.intent_parser import IntentParser
from ai.turn_context import TurnContext
from ai.intent_schema import ConstraintKey
from ai.memory_keys import memory_proposal_for
from .memory.preferences import preference

from .contracts.v3 import IntentResult, StateDelta


NATIVE_KEYS = {
    "goal.target_credits": "target_credits",
    "constraints.credit_bounds": "credit_bounds",
    "constraints.avoid_early_class": "avoid_early_class",
    "constraints.avoid_friday": "avoid_friday",
}


def _bound_params(item) -> dict:
    """`chat_context` 把 state 值统一包在 `params={"value": ...}` 里。
    `constraints.credit_bounds` 的值本身是个 dict（min/max/hard），要解开再喂给 AI。"""

    raw = item.params.get("value")
    return dict(raw) if isinstance(raw, dict) else {}


def _native_value(item):
    """state 值 → AI 侧 `ConstraintDelta.params` 的取值形状。"""

    if item.key == "goal.target_credits":
        return {"value": item.params["value"]}
    if item.key == "constraints.credit_bounds":
        return _bound_params(item)
    return item.params["value"]


class IntentGateway:
    def __init__(self, parser=None, *, db=None):
        self.parser = parser if parser is not None else IntentParser(mode="mock")
        self.db = db

    def __call__(self, message, context):
        fields = context.model_dump(mode="json", exclude={"profile"}, exclude_none=True)
        scope = {"student_id", "session_id", "curriculum"}
        fields["recent_turns"] = [
            turn.model_dump(mode="json", exclude=scope) for turn in context.recent_turns
        ]
        if context.pending_clarification is not None:
            fields["pending_clarification"] = context.pending_clarification.model_dump(
                mode="json", exclude=scope,
            )
        fields["effective_state"] = [
            dict(key=NATIVE_KEYS[item.key], action="add", scope=item.scope,
                 params=_native_value(item))
            for item in context.effective_state if item.key in NATIVE_KEYS
        ]
        fields["effective_state"].extend(
            item.model_dump(mode="json", exclude_none=True)
            for item in context.effective_state if item.scope == "long_term"
        )
        if self.db is not None and context.curriculum is not None:
            candidates = self.db.execute(
                """SELECT m.memory_id, m.content, m.source, m.status
                   FROM student_memory m JOIN chat_sessions s ON s.student_id=m.student_id
                   WHERE s.student_id=? AND s.session_id=?
                   AND (m.curriculum_fk IS NULL OR m.curriculum_fk=s.curriculum_fk)
                   AND m.simulated=0 AND m.category='long_term'
                   AND m.source IN ('user','qwen') AND m.status IN ('pending','confirmed')
                   LIMIT 2""", (context.student_id, context.session_id),
            ).fetchall()
            if len(candidates) == 1:
                row = candidates[0]
                normalized = preference(row["content"])
                if normalized is not None:
                    item = memory_proposal_for(ConstraintKey(normalized[0]), normalized[1])
                    if item is not None:
                        fields["pending_memory"] = dict(memory_id=row["memory_id"], key=item.key,
                                                        value=item.value, source=row["source"], status=row["status"])
        native = self.parser.parse(message, TurnContext.model_validate(fields))
        # 真实模式下投影要求 provenance：provider 的原始响应 + prompt 版本。
        # 缺这两个参数，qwen 模式在 HTTP 路径上必定 500（mock 因 source=mock 不受此限）。
        projection = project_to_v3(native, context=context,
                                   execution=getattr(self.parser, "last_execution", None),
                                   prompt_version=native.prompt_version)
        intent = IntentResult.model_validate(projection.payload)
        # 待确认的意图不得携带可执行 delta（v3 契约硬约束）。长期偏好走提案，
        # 硬性本轮约束在 AI 侧已回正 requires_confirmation，不会走到这里。
        if (intent.needs_clarification or intent.error_code or intent.read_only
                or intent.requires_confirmation):
            return native, intent
        if intent.intent_type not in ("PLAN_CREATE", "PLAN_UPDATE", "PREFERENCE_UPDATE"):
            return native, intent

        existing = {item.key for item in context.effective_state if item.scope == "current_plan"}
        changes = []
        for key, value in (intent.entities.get("goal") or {}).items():
            target = f"goal.{key}"
            if target in {"goal.target_credits", "goal.horizon"} and value is not None:
                changes.append(StateDelta(operation="UPDATE" if target in existing else "ADD",
                                          target=target, value=value,
                                          expected_version=context.state_version))
        for item in intent.constraints:
            if item.scope != "current_plan":
                continue
            if item.key == "credit_bounds":
                target = "constraints.credit_bounds"
                # 局部修改（只说了下限或上限）必须并到已有值上：StateDelta 是整值替换，
                # 直接写单边会把另一边静默抹掉。
                current = next((_bound_params(e) for e in context.effective_state
                                if e.key == "constraints.credit_bounds" and e.action == "add"), {})
                merged = {**current, **{k: v for k, v in item.params.items() if k != "partial"}}
                value = merged
            elif item.key in {"avoid_early_class", "avoid_friday"}:
                target = f"constraints.{item.key}"
                value = item.params
            elif item.key in {"avoid_early_morning", "prefer_free_friday"}:
                target = f"preferences.{item.key}"
                value = item.params.get("value", True)
                if type(value) is not bool:
                    continue
            else:
                continue
            if item.action == "remove":
                operation = "REMOVE"
            elif target in existing or target == "constraints.credit_bounds":
                operation = "UPDATE" if target in existing else "ADD"
            else:
                operation = item.action.upper()
            changes.append(StateDelta(operation=operation, target=target,
                                      value=None if item.action == "remove" else value,
                                      expected_version=context.state_version))
        return native, IntentResult.model_validate(intent.model_dump() | {"state_delta": changes})


class MockIntentGateway(IntentGateway):
    def __init__(self, parser=None):
        super().__init__(parser)
        if self.parser.mode != "mock":
            raise ValueError("This gateway requires the Mock parser")

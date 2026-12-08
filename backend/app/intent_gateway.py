"""Bind member 1 parsers to server-owned RC4 context."""
from ai.adapters.to_v3 import project_to_v3
from ai.intent_parser import IntentParser
from ai.turn_context import TurnContext
from ai.intent_schema import ConstraintKey
from ai.memory_keys import memory_proposal_for
from .memory.preferences import preference
from .credit_limits import credit_limit_intent

from .contracts.v3 import IntentResult, StateDelta


NATIVE_KEYS = {
    "goal.target_credits": "target_credits",
    "constraints.avoid_early_class": "avoid_early_class",
    "constraints.avoid_friday": "avoid_friday",
}


class IntentGateway:
    def __init__(self, parser=None, *, db=None):
        self.parser = parser if parser is not None else IntentParser(mode="mock")
        self.db = db

    def __call__(self, message, context):
        limits = credit_limit_intent(message, context, "mock") if self.parser.mode == "mock" else None
        if limits is not None:
            return None, limits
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
                 params={"value": item.params["value"]} if item.key == "goal.target_credits"
                 else item.params["value"])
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
        native, execution = self.parser.parse_with_execution(message, TurnContext.model_validate(fields))
        projection = project_to_v3(native, context=context, execution=execution, prompt_version=native.prompt_version)
        intent = IntentResult.model_validate(projection.payload)
        if execution is not None and intent.business_action is None and not intent.error_code:
            limits = credit_limit_intent(message, context, "qwen", model=execution.model,
                                         prompt_version=native.prompt_version)
            if limits is not None:
                return None, limits
        if intent.needs_clarification or intent.error_code or intent.read_only or intent.requires_confirmation:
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
            if item.key in {"avoid_early_class", "avoid_friday"}:
                target = f"constraints.{item.key}"
                value = item.params
            elif item.key in {"avoid_early_morning", "prefer_free_friday"}:
                target = f"preferences.{item.key}"
                value = item.params.get("value", True)
                if type(value) is not bool:
                    continue
            else:
                continue
            changes.append(StateDelta(operation=item.action.upper(), target=target,
                                      value=None if item.action == "remove" else value,
                                      expected_version=context.state_version))
        return native, IntentResult.model_validate(intent.model_dump() | {"state_delta": changes})


class MockIntentGateway(IntentGateway):
    def __init__(self, parser=None):
        super().__init__(parser)
        if self.parser.mode != "mock":
            raise ValueError("This gateway requires the Mock parser")

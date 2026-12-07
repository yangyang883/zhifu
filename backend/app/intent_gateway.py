"""Bind the member 1 Mock parser to server-owned RC4 context."""
from ai.adapters.to_v3 import project_to_v3
from ai.intent_parser import IntentParser
from ai.turn_context import TurnContext

from .contracts.v3 import IntentResult, StateDelta


NATIVE_KEYS = {
    "goal.target_credits": "target_credits",
    "constraints.avoid_early_class": "avoid_early_class",
    "constraints.avoid_friday": "avoid_friday",
}


class MockIntentGateway:
    def __init__(self, parser=None):
        self.parser = parser if parser is not None else IntentParser(mode="mock")
        if self.parser.mode != "mock":
            raise ValueError("This gateway requires the Mock parser")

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
                 params={"value": item.params["value"]} if item.key == "goal.target_credits"
                 else item.params["value"])
            for item in context.effective_state if item.key in NATIVE_KEYS
        ]
        fields["effective_state"].extend(
            item.model_dump(mode="json", exclude_none=True)
            for item in context.effective_state if item.scope == "long_term"
        )
        native = self.parser.parse(message, TurnContext.model_validate(fields))
        projection = project_to_v3(native, context=context)
        intent = IntentResult.model_validate(projection.payload)
        if intent.needs_clarification or intent.error_code or intent.read_only:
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

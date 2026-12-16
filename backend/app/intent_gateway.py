"""Bind member 1 parsers to server-owned RC4 context."""
import re
from ai.adapters.to_v3 import project_to_v3
from ai.intent_parser import IntentParser
from ai.turn_context import TurnContext
from ai.intent_schema import ConstraintDelta, ConstraintKey, IntentOperation, Scope
from ai.intent_schema import IntentResult as NativeIntent
from ai.memory_keys import memory_proposal_for
from ai.resolution import HARD_CREDIT_MARKERS, credit_interval, scope_from_text
from .memory.preferences import preference
from .credit_limits import credit_limit_intent
from .decision_state import memory_operation
from ai.resolution import normalize_credits

from .contracts.v3 import BusinessAction, IntentClarification, IntentResult, StateDelta
from .db.repository import MemoryRepository, StagedCurriculumRepository


NATIVE_KEYS = {
    "goal.target_credits": "target_credits",
    "constraints.avoid_early_class": "avoid_early_class",
    "constraints.avoid_friday": "avoid_friday",
}


def credit_preference_intent(message, context, provenance):
    """Validate the user's durable soft-credit preference independently of the model."""
    if memory_operation(message) not in {"set","update"}:
        return None
    message = normalize_credits(message)
    if scope_from_text(message) is not Scope.LONG_TERM or credit_interval(message):
        return None
    if any(marker in message for marker in (*HARD_CREDIT_MARKERS, "如果", "假设", "不要记", "别保存")):
        return None
    if not re.search(r"倾向|偏好|目标|左右|大约|大概|希望|尽量|控制在", message):
        return None
    values = re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:左右\s*)?学分", message)
    if len(values) != 1 or not 0 < (value := float(values[0])) <= 40:
        return None
    key = ConstraintKey.TARGET_CREDITS
    delta = ConstraintDelta(key=key, action="add", scope=Scope.LONG_TERM, params={"value": value})
    native = NativeIntent(request_id=context.request_id, model=provenance.model, source="qwen",
                          prompt_version=provenance.prompt_version, operation=IntentOperation.ADD_CONSTRAINT,
                          constraints=[delta], requires_confirmation=True)
    return native, provenance.model_copy(update={"intent_type": "PREFERENCE_UPDATE", "requires_confirmation": True})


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
        text = message.strip().rstrip("。！")
        confirmation = re.fullmatch(r"确认(?:偏好|记忆)\s+([a-f0-9-]{36})", text)
        confirm = bool(confirmation or re.match(r"^(?:请|帮我|请帮我)?确认.*(?:偏好|记忆|这条|那条)", text))
        explicit_deletion = re.fullmatch(r"删除(?:偏好|记忆)\s+([a-f0-9-]{36})", text)
        deletion = bool(explicit_deletion or (
            any(word in text for word in ("删除", "删掉", "忘掉", "别记着"))
            and any(word in text for word in ("偏好", "记忆", "这条", "那条"))
        ))
        target_id = explicit_deletion or confirmation
        candidates = []
        if self.db is not None and context.curriculum is not None:
            candidates = MemoryRepository(self.db).action_targets(
                context.student_id, context.session_id, status="confirmed" if deletion else "pending",
                memory_id=target_id[1] if target_id else None,
            )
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
        if execution is not None and not intent.error_code and (confirm or deletion):
            target = fields.get("pending_memory")
            provenance = dict(source="qwen", model=execution.model, request_id=context.request_id,
                              prompt_version=native.prompt_version)
            if target is not None:
                operation = "DELETE_MEMORY" if deletion else "CONFIRM_MEMORY"
                return None, IntentResult(**provenance, intent_type=operation, requires_confirmation=True,
                    business_action=BusinessAction(action=operation, target_id=target["memory_id"],
                                                   curriculum=context.curriculum))
            question = "请明确指定一条当前可操作的长期记忆。"
            return None, IntentResult(**provenance, intent_type="CLARIFY", needs_clarification=True,
                clarification_question=question,
                clarification_info=IntentClarification(reason="missing_field", question=question))
        if execution is not None and intent.business_action is None and not intent.error_code:
            limits = credit_limit_intent(message, context, "qwen", model=execution.model,
                                         prompt_version=native.prompt_version,
                                         credit_range=native.goal.credit_range if native.goal else None)
            if limits is not None:
                return None, limits
        if execution is not None and not intent.error_code:
            text = message.strip().rstrip("。！")
            requested_groups = [group for c in native.constraints if c.key.value == "preferred_course_groups"
                                for group in (c.params.get("value") if isinstance(c.params.get("value"), list) else [""])]
            staged = StagedCurriculumRepository(self.db).payload(context.curriculum) if (
                requested_groups and self.db is not None and context.curriculum is not None) else None
            groups = {row["category"] for row in (staged or {}).get("courses", [])}
            if any(
                group not in groups or group not in text for group in requested_groups
            ):
                question = "请说明你想查询学分、规划课程，还是修改一项明确的规划条件。"
                return None, IntentResult(intent_type="CLARIFY", source="qwen", model=execution.model,
                    prompt_version=native.prompt_version, request_id=context.request_id,
                    needs_clarification=True, clarification_question=question,
                    clarification_info=IntentClarification(reason="missing_field", question=question))
            known_goal = next((item for item in context.effective_state if item.key == "goal.target_credits"), None)
            if text == "取消目标学分要求":
                changes = [] if known_goal is None else [StateDelta(operation="REMOVE",
                    target="goal.target_credits", expected_version=context.state_version)]
                return None, IntentResult(intent_type="PLAN_UPDATE", source="qwen", model=execution.model,
                    prompt_version=native.prompt_version, request_id=context.request_id, state_delta=changes)
            if (intent.intent_type in {"PLAN_CREATE", "PLAN_UPDATE"} and not intent.needs_clarification
                    and not intent.read_only and intent.business_action is None and not intent.constraints
                    and native.goal and native.goal.target_credits is not None
                    and str(native.goal.target_credits) in text):
                intent = IntentResult.model_validate(intent.model_dump() | {"requires_confirmation": False})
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

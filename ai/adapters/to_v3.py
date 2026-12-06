"""Project typed AI proposals without granting authority to apply changes."""

from dataclasses import dataclass, field

from ai.intent_schema import IntentOperation, IntentResult, IntentStatus
from ai.provider import ModelResponse
from backend.app.contracts.v3 import ACTION_TYPES, ChatContext, IntentResult as PublicIntent

OPERATION_TO_V3 = {
    IntentOperation.CREATE_PLAN: "PLAN_CREATE",
    IntentOperation.ADD_CONSTRAINT: "PREFERENCE_UPDATE",
    IntentOperation.REMOVE_CONSTRAINT: "PREFERENCE_UPDATE",
    IntentOperation.UPDATE_GOAL: "PLAN_UPDATE",
    IntentOperation.QUERY_CREDITS: "CREDIT_AUDIT",
    IntentOperation.SIMULATE_CHANGE: "SCENARIO_SIMULATION",
    IntentOperation.CLARIFY: "CLARIFY",
    **{operation: operation.value for operation in IntentOperation if operation.value in ACTION_TYPES | {"PROFILE_SETUP", "COURSE_QUERY"}},
}


@dataclass(frozen=True)
class V3Projection:
    payload: dict
    losses: list[str] = field(default_factory=list)

    @property
    def lossless(self) -> bool:
        return not self.losses


def project_to_v3(
    result: IntentResult, *, context: ChatContext | None = None,
    execution: ModelResponse | None = None, prompt_version: str | None = None,
) -> V3Projection:
    request_id = context.request_id if context else result.request_id
    if request_id != result.request_id:
        raise ValueError("Intent request does not match the server context")
    if execution is not None and (
        execution.request_id != request_id or execution.source != result.source
    ):
        raise ValueError("Provider execution provenance does not match intent")
    if result.source == "qwen" and (execution is None or context is None or not prompt_version):
        raise ValueError("Qwen projection requires provider execution, server context and prompt version")

    native = result.model_dump(mode="json", exclude_none=True)
    entities = dict(native.get("identity", {}))
    for name in ("identity_candidates", "goal", "course_references", "plan_version", "curriculum", "memory"):
        if name in native:
            entities[name] = native[name]
    kind = OPERATION_TO_V3[result.operation]
    losses = []
    mapped = {
        "schema_version", "operation", "status", "identity", "clarification", "constraints",
        "source", "model", "request_id", "prompt_version", "confidence",
        "read_only", "requires_confirmation", "error_code",
        "identity_candidates", "goal", "course_references", "plan_version", "curriculum", "memory",
    }
    losses.extend(f"UNMAPPED_FIELD:{name}" for name in sorted((native.keys() | vars(result).keys()) - mapped))
    business_action = None
    clarification = native.get("clarification")
    if clarification is None and kind in ACTION_TYPES and result.status is IntentStatus.OK:
        target = None
        if context and kind in ("CONFIRM_PLAN", "ROLLBACK_PLAN"):
            target = context.current_plan if kind == "CONFIRM_PLAN" else context.previous_plan
        if (target is not None and not result.read_only and target.version == result.plan_version
                and (result.curriculum is None or result.curriculum.model_dump() == target.curriculum.model_dump())):
            business_action = {
                "action": kind, "target_id": target.plan_id,
                "target_version": target.version, "curriculum": target.curriculum,
            }
        else:
            clarification = {"reason": "TARGET_CONFIRMATION_REQUIRED", "question": "请确认操作对象及其版本。"}
            if kind in ("CONFIRM_PLAN", "ROLLBACK_PLAN"):
                losses.append("PLAN_TARGET_UNRESOLVED")
    constraints = native["constraints"]
    if clarification is None and result.status is IntentStatus.OK and any(
        "scope" not in delta.model_fields_set for delta in result.constraints
    ):
        business_action = None
        losses.append("SCOPE_REQUIRED")
        clarification = {"reason": "SCOPE_REQUIRED", "question": "请确认约束的适用范围。"}
    if kind == "SCENARIO_SIMULATION":
        constraints = [{**item, "original_scope": item["scope"], "scope": "simulation"}
                       for item in constraints]
    public = PublicIntent(
        intent_type=kind, request_id=request_id, source=result.source,
        prompt_version=prompt_version or result.prompt_version,
        model=execution.model if execution is not None and result.source == "qwen" else None,
        confidence=result.confidence if "confidence" in result.model_fields_set else None,
        entities=entities, constraints=constraints, business_action=business_action,
        needs_clarification=clarification is not None,
        clarification_question=clarification["question"] if clarification else None,
        clarification_info=clarification, error_code=result.error_code,
        read_only=result.read_only, requires_confirmation=result.requires_confirmation,
    )
    return V3Projection(payload=public.model_dump(mode="json"), losses=losses)


def assert_v3_compatible(result: IntentResult, **kwargs) -> V3Projection:
    projection = project_to_v3(result, **kwargs)
    if projection.losses:
        raise ValueError(", ".join(projection.losses))
    return projection

"""Project typed AI proposals without granting authority to apply changes."""

from dataclasses import dataclass, field

from ai.intent_schema import IntentOperation, IntentResult, IntentStatus
from ai.provider import ModelResponse
from ai.turn_context import TurnContext
from backend.app.contracts.v3 import (ACTION_TYPES, ChatContext, IntentConstraint,
                                      IntentResult as PublicIntent)

OPERATION_TO_V3 = {
    # D3 补齐：身份声明与课程查询在 v3 中独立存在，不能并入 CREATE_PLAN / QUERY_CREDITS
    IntentOperation.PROFILE_SETUP: "PROFILE_SETUP",
    IntentOperation.CREATE_PLAN: "PLAN_CREATE",
    IntentOperation.ADD_CONSTRAINT: "PREFERENCE_UPDATE",
    IntentOperation.REMOVE_CONSTRAINT: "PREFERENCE_UPDATE",
    IntentOperation.UPDATE_GOAL: "PLAN_UPDATE",
    IntentOperation.QUERY_CREDITS: "CREDIT_AUDIT",
    IntentOperation.COURSE_QUERY: "COURSE_QUERY",
    IntentOperation.SIMULATE_CHANGE: "SCENARIO_SIMULATION",
    IntentOperation.CLARIFY: "CLARIFY",
    **{operation: operation.value for operation in IntentOperation if operation.value in ACTION_TYPES},
}

# 14 类内部操作必须全部有 v3 落点（ADD/REMOVE 合并为 PREFERENCE_UPDATE，其余一一对应）
assert set(OPERATION_TO_V3) == set(IntentOperation), "存在未映射的意图操作"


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
    clarification = native.get("clarification")
    if clarification is None and kind in ACTION_TYPES and result.status is IntentStatus.OK:
        clarification = {"reason": "TARGET_CONFIRMATION_REQUIRED", "question": "请确认操作对象及其版本。"}
    constraints = native["constraints"]
    if clarification is None and result.status is IntentStatus.OK and any(
        "scope" not in delta.model_fields_set for delta in result.constraints
    ):
        clarification = {"reason": "SCOPE_REQUIRED", "question": "请确认约束的适用范围。"}
    if kind == "SCENARIO_SIMULATION":
        constraints = [{**item, "original_scope": item["scope"], "scope": "simulation"}
                       for item in constraints]
    public = PublicIntent(
        intent_type=kind, request_id=request_id, source=result.source,
        prompt_version=prompt_version or result.prompt_version,
        model=execution.model if execution is not None and result.source == "qwen" else None,
        confidence=result.confidence if "confidence" in result.model_fields_set else None,
        entities=entities, constraints=constraints,
        needs_clarification=clarification is not None,
        clarification_question=clarification["question"] if clarification else None,
        clarification_info=clarification, error_code=result.error_code,
        read_only=result.read_only, requires_confirmation=result.requires_confirmation,
    )
    return V3Projection(payload=public.model_dump(mode="json"))


def assert_v3_compatible(result: IntentResult, **kwargs) -> V3Projection:
    return project_to_v3(result, **kwargs)


def context_to_v3(context: TurnContext) -> ChatContext:
    """内部 TurnContext → 公共 ChatContext（C5 形状）。

    内部只存一份作用域，投影时注入到每条历史与待澄清上——v3 要求历史与当前轮
    的作用域完全一致，逐个字段赋值比让调用方各写一遍更难出错。

    注意（C14，新提）：v3 的 `ChatContext.match_profile_scope` 以 `profile.student_id`
    为基准比对历史，`profile` 为空时基准是 None，于是**任何带历史或待澄清的上下文
    都必须同时给 profile**，否则必然报 "History requires a matching older ... scope"。
    这里按 student_id + curriculum 构造最小 profile；curriculum 缺失时无法构造，
    内部模型已在入口拒绝该组合。
    """
    from backend.app.contracts.v3 import PendingClarification, RecentTurn, StudentProfile

    curriculum = context.curriculum
    profile = None
    if context.student_id is not None and curriculum is not None:
        profile = StudentProfile(
            student_id=context.student_id,
            cohort=curriculum.cohort,
            major_code=curriculum.major_code,
            program_track=curriculum.program_track,
            curriculum=curriculum,
        )
    scope = dict(student_id=context.student_id, session_id=context.session_id,
                 curriculum=curriculum)
    reconciled: list[RecentTurn] = []
    if context.recent_turns:
        if not context.scope_bound:
            raise ValueError("带历史的上下文必须绑定 student/session/curriculum")
        reconciled = [
            RecentTurn(role=turn.role, text=turn.text, turn_index=turn.turn_index, **scope)
            for turn in context.recent_turns
        ]
    pending = None
    if context.pending_clarification is not None:
        if not context.scope_bound:
            raise ValueError("带待澄清的上下文必须绑定 student/session/curriculum")
        pending = PendingClarification(
            field=context.pending_clarification.field,
            question=context.pending_clarification.question,
            turn_index=context.pending_clarification.turn_index,
            **scope,
        )
    return ChatContext(
        request_id=context.request_id,
        session_id=context.session_id,
        profile=profile,
        curriculum=curriculum,
        recent_turns=reconciled,
        pending_clarification=pending,
        turn_index=context.turn_index,
        effective_state=[
            IntentConstraint(key=item.key.value, action=item.action,
                             params=dict(item.params), scope=item.scope.value)
            for item in context.effective_state
        ],
        state_version=context.state_version,
    )

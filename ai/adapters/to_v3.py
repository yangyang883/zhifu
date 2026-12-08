"""Project typed AI proposals without granting authority to apply changes.

D4 / RC4 合并说明
================
RC4 的 `to_v3.py` 增加了两件事：① 生命周期意图在目标明确时生成 `BusinessAction`
（只提案，不执行）；② `losses` 从"恒为空"变成真实诊断通道，`assert_v3_compatible`
在有损时直接拒绝。本文件以 RC4 版为主干，保留这两点，并补回 D3 的 `context_to_v3()`。

三类有损情形必须显式记账，不能静默通过：
- `UNMAPPED_FIELD:<name>`：`IntentResult` 新增了字段但投影没处理；
- `PLAN_TARGET_UNRESOLVED` / `PLAN_TARGET_MISMATCH`：方案目标缺失或与上下文不符；
- `MEMORY_TARGET_UNRESOLVED`：记忆确认/删除没有目标 ID。
"""

from dataclasses import dataclass, field

from ai.intent_schema import IntentOperation, IntentResult, IntentStatus
from ai.provider import ModelResponse
from ai.turn_context import TurnContext
from backend.app.contracts.v3 import (ACTION_TYPES, ChatContext, IntentConstraint,
                                      IntentResult as PublicIntent,
                                      PendingClarification, RecentTurn)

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

# 已投影字段的白名单。用模型字段全集求差，而不是 `vars(result)`——后者会带出
# pydantic 的内部属性，把"未映射"变成永远为真。
PROJECTED_FIELDS = {
    "schema_version", "operation", "status", "identity", "clarification", "constraints",
    "source", "model", "request_id", "prompt_version", "confidence",
    "read_only", "requires_confirmation", "error_code",
    "identity_candidates", "goal", "course_references", "plan_version", "plan_id",
    "curriculum", "memory", "memory_id",
    # D5：`fact_claims` 不投影到 v3 的 entities（v3 没有事实键位），但它已被显式处理：
    # 有候选时记 FACT_CHANNEL_PENDING，而不是含糊的 UNMAPPED_FIELD。
    "fact_claims",
}
# plan_id / memory_id 只用于生成 business_action，不作为 entities 键
ENTITY_FIELDS = ("identity_candidates", "goal", "course_references", "plan_version",
                 "curriculum", "memory")


@dataclass(frozen=True)
class V3Projection:
    payload: dict
    losses: list[str] = field(default_factory=list)

    @property
    def lossless(self) -> bool:
        return not self.losses


def _clarify(reason: str, question: str) -> dict:
    return {"reason": reason, "question": question}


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
    for name in ENTITY_FIELDS:
        if name in native:
            entities[name] = native[name]
    kind = OPERATION_TO_V3[result.operation]

    losses: list[str] = [
        f"UNMAPPED_FIELD:{name}"
        for name in sorted(set(IntentResult.model_fields) - PROJECTED_FIELDS)
    ]

    business_action = None
    clarification = native.get("clarification")
    if clarification is None and kind in ACTION_TYPES and result.status is IntentStatus.OK:
        if kind in ("CONFIRM_PLAN", "ROLLBACK_PLAN"):
            target = None
            if context is not None:
                target = context.current_plan if kind == "CONFIRM_PLAN" else context.previous_plan
            if target is None:
                clarification = _clarify("TARGET_CONFIRMATION_REQUIRED", "请确认操作对象及其版本。")
                losses.append("PLAN_TARGET_UNRESOLVED")
            elif target.version != result.plan_version:
                clarification = _clarify("TARGET_CONFIRMATION_REQUIRED", "请确认操作对象及其版本。")
                losses.append("PLAN_TARGET_MISMATCH")
            elif result.plan_id is not None and result.plan_id != target.plan_id:
                clarification = _clarify("TARGET_CONFIRMATION_REQUIRED", "请确认操作对象及其版本。")
                losses.append("PLAN_TARGET_MISMATCH")
            elif (result.curriculum is not None
                  and result.curriculum.model_dump() != target.curriculum.model_dump()):
                clarification = _clarify("TARGET_CONFIRMATION_REQUIRED", "请确认操作对象及其版本。")
                losses.append("PLAN_TARGET_MISMATCH")
            else:
                business_action = {
                    "action": kind, "target_id": target.plan_id,
                    "target_version": target.version, "curriculum": target.curriculum,
                }
        elif kind in ("CONFIRM_MEMORY", "DELETE_MEMORY"):
            if result.memory_id is None:
                clarification = _clarify("TARGET_CONFIRMATION_REQUIRED", "请确认要操作的记忆条目。")
                losses.append("MEMORY_TARGET_UNRESOLVED")
            else:
                business_action = {"action": kind, "target_id": result.memory_id}
        else:
            # SWITCH_CURRICULUM：内部契约禁止 AI 自锁方案键，目标必须由 Resolver 解析后由
            # 后端补全；AI 侧只能给身份线索，因此这里一律转澄清。
            clarification = _clarify("TARGET_CONFIRMATION_REQUIRED", "请确认要切换到的培养方案。")
            losses.append("CURRICULUM_TARGET_UNRESOLVED")

    constraints = native["constraints"]
    if clarification is None and result.status is IntentStatus.OK and any(
        "scope" not in delta.model_fields_set for delta in result.constraints
    ):
        business_action = None
        losses.append("SCOPE_REQUIRED")
        clarification = _clarify("SCOPE_REQUIRED", "请确认约束的适用范围。")
    if kind == "SCENARIO_SIMULATION":
        constraints = [{**item, "original_scope": item["scope"], "scope": "simulation"}
                       for item in constraints]
    if result.fact_claims:
        # 学业事实候选已抽好并定位，但 v3 的 entities 没有对应键、也没有事实通道。
        # 明确记账而不是静默丢弃：下游看到这条 loss 就知道"有事实没进去"，
        # 等组员3 接好链路后，这里才会变成一条真实的 entities 投影。
        losses.append("FACT_CHANNEL_PENDING")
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
    """严格入口：有任何 loss 就拒绝，避免"投影成功"掩盖语义丢失。"""
    projection = project_to_v3(result, **kwargs)
    if projection.losses:
        raise ValueError(", ".join(projection.losses))
    return projection


def semantic_signature(result: IntentResult) -> tuple:
    """内部意图的可比较语义指纹（不含 id、时间等噪声）。

    用途：证明投影前后"意思一样"，而不是只证明 `losses == []`。测试拿它和
    `projection_signature(payload)` 逐项比较。
    """
    constraints = tuple(sorted(
        (item.key.value, item.action, item.scope.value,
         tuple(sorted((k, str(v)) for k, v in item.params.items())))
        for item in result.constraints
    ))
    courses = tuple(sorted(
        (item.surface, item.course_code, item.resolution)
        for item in result.course_references
    ))
    target_id = (result.plan_id if result.operation in (
        IntentOperation.CONFIRM_PLAN, IntentOperation.ROLLBACK_PLAN) else result.memory_id)
    return (
        OPERATION_TO_V3[result.operation],
        "ok" if result.status is IntentStatus.OK else "not_ok",
        result.source,
        constraints,
        courses,
        result.plan_version,
        target_id,
    )


def projection_signature(payload: dict) -> tuple:
    """公共投影的语义指纹，与 `semantic_signature` 对齐。"""
    constraints = tuple(sorted(
        (item["key"], item["action"], item["scope"],
         tuple(sorted((k, str(v)) for k, v in (item.get("params") or {}).items())))
        for item in payload["constraints"]
    ))
    courses = tuple(sorted(
        (item.get("surface"), item.get("course_code"), item.get("resolution"))
        for item in (payload["entities"].get("course_references") or [])
    ))
    action = payload.get("business_action") or {}
    return (
        payload["intent_type"],
        "ok" if not payload["needs_clarification"] and not payload["error_code"] else "not_ok",
        payload["source"],
        constraints,
        courses,
        action.get("target_version") if action else payload["entities"].get("plan_version"),
        action.get("target_id"),
    )


def context_to_v3(context: TurnContext) -> ChatContext:
    """内部 TurnContext → 公共 ChatContext（RC4 形状）。

    C14 修正：RC4 允许"有身份、未绑定培养方案"的会话。因此这里**不再构造 StudentProfile**
    ——AI 不能伪造档案；直接把后端给的 `student_id` 透传，`profile` 保持 None，由
    Orchestrator 在需要时提供真实档案。历史与待澄清只要求 student + session，
    `curriculum` 可以为 None。
    """
    if context.recent_turns or context.pending_clarification is not None:
        if not context.identity_bound:
            raise ValueError("带历史或待澄清的上下文必须绑定 student_id 与 session_id")

    scope = dict(student_id=context.student_id, session_id=context.session_id,
                 curriculum=context.curriculum)
    reconciled: list[RecentTurn] = [
        RecentTurn(role=turn.role, text=turn.text, turn_index=turn.turn_index, **scope)
        for turn in context.recent_turns
    ]
    pending = None
    if context.pending_clarification is not None:
        pending = PendingClarification(
            field=context.pending_clarification.field,
            question=context.pending_clarification.question,
            turn_index=context.pending_clarification.turn_index,
            **scope,
        )
    return ChatContext(
        request_id=context.request_id,
        student_id=context.student_id,
        session_id=context.session_id,
        curriculum=context.curriculum,
        current_plan=context.current_plan,
        previous_plan=context.previous_plan,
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

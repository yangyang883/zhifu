"""intent-v1 → contracts.v3 单向投影（组员1 · D1）。

存在理由：`backend/app/contracts/v3.py` 的 `IntentResult` 是跨组已发布契约，组员1 无权
直接修改；但该模型不足以承载 D1–D5 的意图表达（详见审阅分支 C1–C6）。本模块把内部
`intent-v1` 投影成 v3 可接受的形状，并**把投影不了的部分逐条登记为 losses**。

losses 不是异常，而是可执行证据：每一条都对应一个契约异议编号，便于组员3 直接看到
"采纳建议前，这些信息会被丢弃"。D3 起真实 Provider 接入后，若 losses 非空，调用方
必须在响应中降级为澄清或标注能力缺口，不得静默丢字段。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from ai.intent_schema import IntentOperation, IntentResult, IntentStatus, Scope

# 12 类操作 → v3 八类枚举；None 表示 v3 没有对应值（C1 异议）
# 注：v3 另有 COURSE_QUERY，intent-v1 不单列该操作——课程学分与规则查询并入
# QUERY_CREDITS（项目书 M4 把必修组、先修、已修与证据关联统一归到学分与规则查询）。
OPERATION_TO_V3: dict[IntentOperation, str | None] = {
    IntentOperation.CREATE_PLAN: "PLAN_CREATE",
    IntentOperation.ADD_CONSTRAINT: "PREFERENCE_UPDATE",
    IntentOperation.REMOVE_CONSTRAINT: "PREFERENCE_UPDATE",
    IntentOperation.UPDATE_GOAL: "PLAN_UPDATE",
    IntentOperation.QUERY_CREDITS: "CREDIT_AUDIT",
    IntentOperation.SIMULATE_CHANGE: "SCENARIO_SIMULATION",
    IntentOperation.CLARIFY: "CLARIFY",
    IntentOperation.CONFIRM_PLAN: None,
    IntentOperation.ROLLBACK_PLAN: None,
    IntentOperation.CONFIRM_MEMORY: None,
    IntentOperation.DELETE_MEMORY: None,
    IntentOperation.SWITCH_CURRICULUM: None,
}


@dataclass(frozen=True)
class V3Projection:
    """v3 载荷 + 投影损失清单。payload 为 None 表示该意图在 v3 中完全不可表达。"""

    payload: dict[str, Any] | None
    losses: list[str] = field(default_factory=list)

    @property
    def lossless(self) -> bool:
        return not self.losses


def _flatten_identity(result: IntentResult) -> dict[str, str]:
    """v3 的 entities 只收字符串（C2），结构化身份必须降维成文本。"""
    entities: dict[str, str] = {}
    ident = result.identity
    if ident is not None:
        for name in ("cohort", "major_code", "major_name", "program_track",
                     "curriculum_id", "curriculum_version"):
            value = getattr(ident, name)
            if value is not None:
                entities[name] = str(value)
    if result.identity_candidates:
        entities["identity_candidates"] = json.dumps(
            [c.model_dump(exclude_none=True) for c in result.identity_candidates],
            ensure_ascii=False,
        )
    if result.goal is not None:
        goal = result.goal.model_dump(exclude_none=True)
        entities["goal"] = json.dumps(goal, ensure_ascii=False)
    if result.course_references:
        entities["course_references"] = json.dumps(
            [c.model_dump(exclude_none=True) for c in result.course_references],
            ensure_ascii=False,
        )
    if result.plan_version is not None:
        entities["plan_version"] = str(result.plan_version)
    return entities


def project_to_v3(result: IntentResult) -> V3Projection:
    """把 intent-v1 投影成 contracts.v3.IntentResult 可接受的字段。"""
    losses: list[str] = []

    v3_intent_type = OPERATION_TO_V3[result.operation]
    if v3_intent_type is None:
        losses.append(
            f"[C1] operation={result.operation.value} 在 v3 八类枚举中无对应值，"
            "该意图无法下发；需契约补齐枚举"
        )
        return V3Projection(payload=None, losses=losses)

    # C3：约束退化成裸字符串，key/action/params/scope 丢失
    v3_constraints: list[str] = []
    for delta in result.constraints:
        v3_constraints.append(
            f"{delta.key.value}:{delta.action}"
            + (":" + json.dumps(delta.params, ensure_ascii=False) if delta.params else "")
        )
        losses.append(
            f"[C3] 约束 {delta.key.value} 的 scope={delta.scope.value} 与 params 结构"
            "在 v3 constraints(list[str]) 中不可表达"
        )

    # C6：state_delta 路径白名单只含 constraints./preferences.，goal 与 memory 无路可走
    v3_state_delta: list[dict[str, Any]] = []
    for delta in result.constraints:
        prefix = "preferences" if delta.scope is Scope.LONG_TERM else "constraints"
        target = f"{prefix}.{delta.key.value}"
        if delta.action == "remove":
            v3_state_delta.append({"operation": "REMOVE", "target": target})
        else:
            v3_state_delta.append(
                {
                    "operation": "ADD",
                    "target": target,
                    "value": delta.params if delta.params else True,
                }
            )
    if result.goal is not None:
        losses.append(
            "[C6] goal 变更（学分目标）在 v3 StateDelta 的路径白名单"
            "（constraints./preferences.）之外，无法表达"
        )
    if result.memory is not None:
        losses.append(
            "[C6] memory 提案在 v3 StateDelta 中无 memory.* 路径，且缺 CONFIRM/DELETE 操作"
        )
    if result.plan_version is not None:
        losses.append("[C6] plan_version（乐观版本号）在 v3 IntentResult 中无字段")

    # C5：v3 ChatContext 无多轮上下文，指代解析结果无处传递
    if result.course_references:
        losses.append(
            "[C5] course_references（这门课/刚才那门）只能塞进 entities 字符串，"
            "v3 无结构化指代字段"
        )

    payload: dict[str, Any] = {
        "intent_type": v3_intent_type,
        "source": result.source,
        "prompt_version": result.prompt_version,
        "entities": _flatten_identity(result),
        "constraints": v3_constraints,
        "state_delta": v3_state_delta,
        "needs_clarification": result.status is IntentStatus.NEEDS_CLARIFICATION,
        "clarification_question": (
            result.clarification.question if result.clarification is not None else None
        ),
        "error_code": result.error_code,
    }

    # C4：request_id / model / confidence / status 在 v3 IntentResult 中不存在
    losses.append("[C4] request_id、model、confidence、status 在 v3 IntentResult 中无字段，无法回带")

    return V3Projection(payload=payload, losses=losses)


def assert_v3_compatible(result: IntentResult) -> V3Projection:
    """投影并就地校验 v3 能否接受；不能接受时抛出 v3 的原始校验错误。"""
    from backend.app.contracts.v3 import IntentResult as V3IntentResult

    projection = project_to_v3(result)
    if projection.payload is not None:
        V3IntentResult(**projection.payload)
    return projection

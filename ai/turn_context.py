"""多轮上下文（组员1 · D4，对齐 RC4）。

存在理由
========
"这门课 / 刚才那个方案 / 改回去"要能解析，前提是**上下文有真实入参**。RC4 的
`ChatContext` 已含 `recent_turns`、`pending_clarification`、`turn_index`、
`effective_state`、`state_version`，并新增 `student_id`、`current_plan`、`previous_plan`。
本模块按该形状定义 AI 侧输入，并通过 `adapters/to_v3.context_to_v3()` 一一投影。

RC4 的三条硬约束
================
1. **身份必须可信**：`student_id` 由后端会话给出，AI 不得构造学生档案。历史轮次与
   待澄清都要求 `student_id + session_id`；`curriculum` 允许为空（学生尚未绑定培养方案）。
2. **方案目标必须是真实引用**：`CONFIRM_PLAN` / `ROLLBACK_PLAN` 需要 `plan_id`、`version`
   和完整方案键。`state_version` 是学生状态并发版本，不能代替 `plan_version`，更不能
   "当前版本减一"推回滚目标。缺目标一律澄清。
3. **兼容旧入参**：D3 的用例与外部复验脚本只给 `current_plan_version`（整数）。本模块
   保留这两个字段：只有版本号、没有 `PlanVersion` 时仍可解析意图，但投影时无法生成
   `BusinessAction`（缺 `target_id`），按 C6 转澄清并记 `PLAN_TARGET_UNRESOLVED`。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.app.contracts.v3 import CurriculumKey, PlanVersion

from .intent_schema import ConstraintDelta, Scope

MAX_RECENT_TURNS = 8
#: 后端 `MemoryRepository.action_targets(...)` 的 `LIMIT 2`：同一轮最多给两条候选。
MAX_PENDING_MEMORIES = 8


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TurnRecord(_Strict):
    """一条历史发言；turn_index 必须早于本轮，避免把本轮当成历史。"""

    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=4000)
    turn_index: int = Field(strict=True, ge=0)


class PendingClarification(_Strict):
    """上一轮没答完的问题：续接澄清的唯一依据。"""

    field: str = Field(min_length=1)
    question: str = Field(min_length=1)
    turn_index: int = Field(strict=True, ge=0)


class PendingMemory(_Strict):
    """后端已入库、尚未确认（或已确认）的一条长期记忆。

    为什么必须由上下文提供 `memory_id`
    ----------------------------------
    "确认那条早八偏好"这句话里没有任何 ID，模型无从猜起。D5 早期样例表把
    `memory_id` 写死在 Mock 条目里（`mem-avoid-early-001`），等于把"身份来自后端"
    这条要求掩盖掉了——真实链路里模型永远给不出这个值。因此 ID 只能由后端在
    建立候选后随上下文下发，AI 只负责**指认**（key/value 与记忆内容对上就用它）。
    """

    memory_id: str = Field(min_length=1)
    key: str = Field(min_length=1)
    value: str = Field(min_length=1)
    scope: Scope = Scope.LONG_TERM
    #: 证据来源：`user` 表示用户在受信任入口显式声明，可跨会话生效；
    #: `mock` 仅供联调，不得确认为生效偏好。
    source: Literal["user", "mock", "qwen"] = "mock"
    status: Literal["pending", "confirmed"] = "pending"
    curriculum_id: str | None = None


class TurnContext(_Strict):
    """一轮对话的输入上下文。

    作用域分两级：
    - `identity_bound`：student + session。带历史或待澄清时必须成立（C14）。
    - `scope_bound`：student + session + curriculum。生效状态（effective_state）必须成立，
      因为 v3 要求生效约束落在具体方案作用域内。

    只给 curriculum 不给身份，或只给身份不给 session，都在入口拒绝——宁可让调用方补
    参数，也不要到 v3 校验器才报 "History requires a matching older ... scope"。
    """

    request_id: str = Field(min_length=1)
    student_id: str | None = Field(default=None, min_length=1)
    session_id: str | None = Field(default=None, min_length=1)
    curriculum: CurriculumKey | None = None
    turn_index: int = Field(default=0, strict=True, ge=0)
    recent_turns: list[TurnRecord] = Field(default_factory=list, max_length=MAX_RECENT_TURNS)
    pending_clarification: PendingClarification | None = None
    #: D5：后端已建候选、等待用户确认的长期记忆。AI 据此指认目标，不凭 key 猜 ID。
    pending_memory: PendingMemory | None = None
    #: D07：后端按"当前动作合法目标集合"下发的候选。单条走 `pending_memory`（旧形状），
    #: 多条走这里——**AI 不自己挑**，只能在其中指认，指认不到就澄清。
    pending_memory_candidates: list[PendingMemory] = Field(
        default_factory=list, max_length=MAX_PENDING_MEMORIES)
    effective_state: list[ConstraintDelta] = Field(default_factory=list)
    state_version: int | None = Field(default=None, strict=True, ge=0)

    # C13（RC4 已落地）：真实方案引用，由后端 PlanRepository 提供
    current_plan: PlanVersion | None = None
    previous_plan: PlanVersion | None = None
    # 兼容 D3 入参：只有版本号时仍可解析意图，但无法生成业务动作提案
    current_plan_version: int | None = Field(default=None, ge=1)
    previous_plan_version: int | None = Field(default=None, ge=1)

    @property
    def identity_bound(self) -> bool:
        """C14：历史只要求可信身份，不要求已绑定培养方案。"""
        return bool(self.student_id and self.session_id)

    @property
    def scope_bound(self) -> bool:
        return bool(self.student_id and self.session_id and self.curriculum)

    @property
    def effective_current_version(self) -> int | None:
        """当前方案版本：真实引用优先，其次兼容字段。"""
        if self.current_plan is not None:
            return self.current_plan.version
        return self.current_plan_version

    @property
    def effective_previous_version(self) -> int | None:
        """上一方案版本：真实引用优先，其次兼容字段。"""
        if self.previous_plan is not None:
            return self.previous_plan.version
        return self.previous_plan_version

    @model_validator(mode="after")
    def check_scope_and_history(self) -> "TurnContext":
        if self.recent_turns or self.pending_clarification is not None:
            if not self.identity_bound:
                raise ValueError("带历史或待澄清时必须同时给出 student_id 与 session_id")
            if any(turn.turn_index >= self.turn_index for turn in self.recent_turns):
                raise ValueError("历史轮次必须早于本轮 turn_index")
            if (self.pending_clarification is not None
                    and self.pending_clarification.turn_index >= self.turn_index):
                raise ValueError("待澄清必须来自更早的轮次")
        if self.effective_state:
            if not self.scope_bound:
                raise ValueError("给出生效状态时必须同时给出 student/session/curriculum")
            if self.state_version is None:
                raise ValueError("给出生效状态时必须同时给出 state_version")
            if any(item.scope not in (Scope.LONG_TERM, Scope.CURRENT_PLAN)
                   or item.action == "remove" for item in self.effective_state):
                raise ValueError("生效状态只收当前有效的长期/本轮约束")

        for plan, name in ((self.current_plan, "current_plan"), (self.previous_plan, "previous_plan")):
            if plan is None:
                continue
            if self.student_id is not None and plan.student_id != self.student_id:
                raise ValueError(f"{name} 必须属于当前学生")
            if self.curriculum is not None and plan.curriculum != self.curriculum:
                raise ValueError(f"{name} 必须属于当前培养方案")
        if (self.current_plan is not None and self.current_plan_version is not None
                and self.current_plan.version != self.current_plan_version):
            raise ValueError("current_plan 与 current_plan_version 不一致")
        if (self.previous_plan is not None and self.previous_plan_version is not None
                and self.previous_plan.version != self.previous_plan_version):
            raise ValueError("previous_plan 与 previous_plan_version 不一致")

        current = self.effective_current_version
        previous = self.effective_previous_version
        if current is not None and previous is not None and previous >= current:
            raise ValueError("上一版本必须早于当前版本")
        if self.previous_plan is not None and self.current_plan is not None:
            if self.previous_plan.plan_id != self.current_plan.plan_id:
                raise ValueError("上一版本必须与当前版本属于同一方案")
        return self

    # ---------------------------------------------------------------- 读取便捷方法

    def recent(self, role: Literal["user", "assistant"] | None = None) -> list[TurnRecord]:
        if role is None:
            return list(self.recent_turns)
        return [turn for turn in self.recent_turns if turn.role == role]

    # ---------------------------------------------------------------- 记忆目标

    def memory_pool(self) -> list[PendingMemory]:
        """后端在本轮下发的全部记忆候选（`pending_memory` 并入，按 ID 去重）。"""
        pool = list(self.pending_memory_candidates)
        single = self.pending_memory
        if single is not None and all(item.memory_id != single.memory_id for item in pool):
            pool.insert(0, single)
        return pool

    def memory_candidates(self, action: Literal["confirm", "delete"]) -> list[PendingMemory]:
        """本轮动作的**合法目标集合**。

        与后端 `MemoryRepository.action_targets(status=...)` 一一对应：
        确认只收 `pending`，删除只收 `confirmed`。这里放宽等于把拒绝留给后端（实测 403），
        所以 AI 侧先按同一口径过滤，指认不到就澄清。
        """
        wanted = "pending" if action == "confirm" else "confirmed"
        return [item for item in self.memory_pool() if item.status == wanted]

    def legal_memory_ids(self, action: Literal["confirm", "delete"]) -> set[str]:
        return {item.memory_id for item in self.memory_candidates(action)}

    @property
    def last_user_text(self) -> str | None:
        turns = self.recent(role="user")
        return turns[-1].text if turns else None

    @property
    def last_assistant_text(self) -> str | None:
        turns = self.recent(role="assistant")
        return turns[-1].text if turns else None

    @property
    def has_history(self) -> bool:
        return bool(self.recent_turns)


__all__ = ["MAX_PENDING_MEMORIES", "MAX_RECENT_TURNS", "PendingClarification",
           "PendingMemory", "TurnContext", "TurnRecord"]

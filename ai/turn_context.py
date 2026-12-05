"""多轮上下文（组员1 · D3）。

存在理由
========
D3 要跑通"这门课 / 刚才方案 / 改回去"，前提是**上下文有真实入参**。候选契约
`contracts-v3.0-rc3` 的 `ChatContext` 已采纳 C5，含 `recent_turns`、`pending_clarification`、
`turn_index`、`effective_state`、`state_version`。本模块按该形状定义 AI 侧输入，并与
`adapters/to_v3.context_to_v3()` 一一对应，保证投影无损。

与 v3 的唯一差别
================
- v3 的 `RecentTurn` 继承 `TurnScope`，每条历史都带 student_id/session_id/curriculum；
  内部只保存一份作用域（同一会话同一方案），投影时由适配器注入，避免历史里出现
  三个互相矛盾的身份。
- **C13（新提异议）**：v3 的 `ChatContext` 没有"当前方案版本 / 上一方案版本"。
  `CONFIRM_PLAN` 要精确版本、`ROLLBACK_PLAN` 要回退目标版本，没有这两个值就只能猜。
  内部先承载 `current_plan_version` / `previous_plan_version`，缺值时一律澄清，
  不自行推断；投影时它们不进 `IntentResult`（属于上下文而非意图），故不产生 loss。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.app.contracts.v3 import CurriculumKey

from .intent_schema import ConstraintDelta, Scope

MAX_RECENT_TURNS = 8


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


class TurnContext(_Strict):
    """一轮对话的输入上下文。

    作用域（student/session/curriculum）要么全给、要么全空；只给一部分时投影必然失败，
    所以在内部就先拒绝——宁可让调用方补参数，也不要到 v3 校验器才报错。
    """

    request_id: str = Field(min_length=1)
    student_id: str | None = Field(default=None, min_length=1)
    session_id: str | None = Field(default=None, min_length=1)
    curriculum: CurriculumKey | None = None
    turn_index: int = Field(default=0, strict=True, ge=0)
    recent_turns: list[TurnRecord] = Field(default_factory=list, max_length=MAX_RECENT_TURNS)
    pending_clarification: PendingClarification | None = None
    effective_state: list[ConstraintDelta] = Field(default_factory=list)
    state_version: int | None = Field(default=None, strict=True, ge=0)
    # C13：撤销/确认的目标版本，v3 ChatContext 目前没有，需 Orchestrator 供数
    current_plan_version: int | None = Field(default=None, ge=1)
    previous_plan_version: int | None = Field(default=None, ge=1)

    @property
    def scope_bound(self) -> bool:
        return all((self.student_id, self.session_id, self.curriculum))

    @model_validator(mode="after")
    def check_scope_and_history(self) -> "TurnContext":
        if self.recent_turns or self.pending_clarification is not None:
            if not self.scope_bound:
                raise ValueError("带历史或待澄清时必须同时给出 student/session/curriculum")
            if any(turn.turn_index >= self.turn_index for turn in self.recent_turns):
                raise ValueError("历史轮次必须早于本轮 turn_index")
            if (self.pending_clarification is not None
                    and self.pending_clarification.turn_index >= self.turn_index):
                raise ValueError("待澄清必须来自更早的轮次")
        if self.effective_state:
            if self.state_version is None:
                raise ValueError("给出生效状态时必须同时给出 state_version")
            if any(item.scope not in (Scope.LONG_TERM, Scope.CURRENT_PLAN)
                   or item.action == "remove" for item in self.effective_state):
                raise ValueError("生效状态只收当前有效的长期/本轮约束")
        if (self.current_plan_version is not None and self.previous_plan_version is not None
                and self.previous_plan_version >= self.current_plan_version):
            raise ValueError("上一版本必须早于当前版本")
        return self

    # ---------------------------------------------------------------- 读取便捷方法

    def recent(self, role: Literal["user", "assistant"] | None = None) -> list[TurnRecord]:
        if role is None:
            return list(self.recent_turns)
        return [turn for turn in self.recent_turns if turn.role == role]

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


__all__ = ["MAX_RECENT_TURNS", "PendingClarification", "TurnContext", "TurnRecord"]

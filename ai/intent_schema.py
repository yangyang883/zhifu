"""PathPilot 意图契约 intent-v1（组员1 · D1）。

职责边界（项目书第六节「职责分离」）
====================================
本模块只回答"用户这句话想做什么"，产出结构化 `IntentResult`：

- 不查培养方案目录、不判断方案是否适用 → CurriculumResolver（组员3）
- 不合并状态、不写库、不做事务 → StateDeltaValidator / MemoryGuard（组员3）
- 不算学分、不判规则 → CreditAudit / RuleEngine（组员2）
- 不选课、不排时间 → CoursePlanner（组员4）

四条设计约束
============
1. **双届绑定**：凡涉及身份都用 `ProgramIdentity` 承载 cohort(2024/2025) + 专业 + 方向；
   只有用户明确给出完整键时才填 `curriculum`；身份不全时一律 CLARIFY 并保留
   `identity_candidates`，**不替用户挑培养方向、不用另一届方案顶替**（任务清单 D1 附加判据）。
2. **作用域隔离**：本轮约束（current_plan）、长期记忆（long_term）、学业事实（fact）
   分字段承载，模型不得把本轮临时条件升级成长期偏好（项目书 M3）。
3. **只提议不落盘**：长期偏好以 `MemoryProposal` 提出且 `confirm_required=True`，
   真正写入由组员3 在用户确认后执行。
4. **模拟只读**：`SIMULATE_CHANGE` 强制 `read_only=True` 且禁止携带 memory，
   保证"如果不修这门课"不会污染活跃方案与长期记忆。

与公共契约的关系
================
`backend/app/contracts/v3.py` 的 `IntentResult` 是**跨组已发布契约**，本模块不修改它。
本模块的模型经 `ai/adapters/to_v3.py` 单向投影到 v3。

D3 起按候选 `contracts-v3.0-rc3`（`1cdbe9b`）对齐：v3 已采纳 C1（扩枚举）、C2（结构化
entities）、C3（结构化约束与作用域）、C4（request_id/model/confidence）、C5（多轮上下文）、
C6（生命周期走 BusinessAction），本模块随之补齐到 14 类内部操作，使**每个内部操作都有 v3 落点**
v3 对应值**，投影不再登记 losses。C6 采用折中方案：`identity.*`/`memory.*` 不进
`StateDelta`，由后端按 `BusinessAction` 执行，AI 只提议不落库。

14 类 = 项目书第五节 11 类 + `SWITCH_CURRICULUM`（V3 双届切换）+ `PROFILE_SETUP`
（身份声明/更正）+ `COURSE_QUERY`（课程信息只读查询）。v3 的 `intent_type` 为 13 个：
本模块的 `ADD_CONSTRAINT` 与 `REMOVE_CONSTRAINT` 都投影为 `PREFERENCE_UPDATE`（方向由
`constraints[].action` 承载），其余一一对应。`PROFILE_SETUP`、`COURSE_QUERY` 在 v3 中独立，
不并入 `CREATE_PLAN` / `QUERY_CREDITS`——`CreditAudit` 与 `COURSE_QUERY` 走不同下游。
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.app.contracts.v3 import CurriculumKey

INTENT_SCHEMA_VERSION = "intent-v1"
PROMPT_VERSION = "pathpilot-intent-v1.2.9"

Cohort = Literal[2024, 2025]
# C2 已采纳结构化实体：约束参数同样要能承载真实类型，不能一律字符串化。
# 课程列表必须保持数组（下游按 list 判定多门课），否则 "DS201,DS202" 会被当成一个代码。
ConstraintValue = str | int | float | bool | list[str]


class _Strict(BaseModel):
    """意图对象一律拒绝未知字段：模型多输出一个字都要报错，便于定位幻觉。"""

    model_config = ConfigDict(extra="forbid")


class IntentOperation(str, Enum):
    """可识别的操作类型（14 类内部操作，投影到 contracts-v3.0-rc3 的 13 个 intent_type）。"""

    # 身份：声明或更正年级/专业/方向，只产出身份候选，不替用户挑方向
    PROFILE_SETUP = "PROFILE_SETUP"
    CREATE_PLAN = "CREATE_PLAN"
    ADD_CONSTRAINT = "ADD_CONSTRAINT"
    REMOVE_CONSTRAINT = "REMOVE_CONSTRAINT"
    UPDATE_GOAL = "UPDATE_GOAL"
    # 只读：学分核算与课程信息查询走不同下游，v3 分开枚举，内部不合并
    QUERY_CREDITS = "QUERY_CREDITS"
    COURSE_QUERY = "COURSE_QUERY"
    SIMULATE_CHANGE = "SIMULATE_CHANGE"
    CONFIRM_PLAN = "CONFIRM_PLAN"
    ROLLBACK_PLAN = "ROLLBACK_PLAN"
    CONFIRM_MEMORY = "CONFIRM_MEMORY"
    DELETE_MEMORY = "DELETE_MEMORY"
    # V3 新增：切换年级/专业/培养项目必须先重新解析 curriculum 键并使旧方案失效
    SWITCH_CURRICULUM = "SWITCH_CURRICULUM"
    CLARIFY = "CLARIFY"

    @property
    def is_query(self) -> bool:
        """纯查询：不得携带任何状态变更（模拟虽只读，但需要带约束，故不算在内）。"""
        return self in (IntentOperation.QUERY_CREDITS, IntentOperation.COURSE_QUERY)

    @property
    def is_lifecycle(self) -> bool:
        """生命周期动作：由后端 BusinessAction 执行，AI 只提议。"""
        return self in (IntentOperation.CONFIRM_PLAN, IntentOperation.ROLLBACK_PLAN,
                        IntentOperation.CONFIRM_MEMORY, IntentOperation.DELETE_MEMORY,
                        IntentOperation.SWITCH_CURRICULUM)


#: 后端契约（v3）的 intent_type 与内部操作名并不逐字相同，而模型读的是契约文档，
#: 会自然地说 `PREFERENCE_UPDATE`/`PLAN_UPDATE` 这类投影名。这层归一**只用在真实模型
#: 的产出边界**：把方言收敛回内部枚举，不改变任何对外契约，也不参与投影。
_PROJECTED_OPERATION_ALIASES: dict[str, IntentOperation] = {
    "PLAN_UPDATE": IntentOperation.UPDATE_GOAL,
    "CREDIT_AUDIT": IntentOperation.QUERY_CREDITS,
    "SCENARIO_SIMULATION": IntentOperation.SIMULATE_CHANGE,
}

#: 方向由 `constraints[].action` 承载的投影名，必须看内容才能定内部操作。
_DIRECTIONAL_PROJECTED_OPERATION = "PREFERENCE_UPDATE"

#: 模型习惯把没填的列表字段写成 `null`。下游一律按列表消费（`for item in ...`），
#: 传进来的 `None` 会在 resolution 里抛 TypeError 裸崩，必须先归一成空列表。
LIST_VALUED_FIELDS = ("constraints", "course_references", "identity_candidates", "fact_claims")

#: `cohort` 是整数年份；模型常写成 `"2025"`（纯序列化差异，值相同）。
_COHORT_VALUES = (2024, 2025)


def _coerce_cohort(holder: dict) -> bool:
    value = holder.get("cohort")
    if isinstance(value, str) and value.strip().isdigit() and int(value) in _COHORT_VALUES:
        holder["cohort"] = int(value)
        return True
    return False


def _credit_number(value: object) -> int | None:
    """学分值：只收整数与数字字符串；null / 空串 / 非数字一律视作"这一端没说"。"""

    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


_TRUE_WORDS = {"true", "yes", "y", "1", "是", "对", "全量", "全部"}
_FALSE_WORDS = {"false", "no", "n", "0", "否", "不", "局部", "部分"}


def _coerce_bool(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        token = value.strip().lower()
        if token in _TRUE_WORDS:
            return True
        if token in _FALSE_WORDS:
            return False
    return None


def _coerce_credit_range(goal: dict) -> bool:
    """把 `goal.credit_range` 收敛成 `[最低, 最高]`（任一端可以是 None）。

    真实模型的三种写法都要认：
    - `[18, null]` / `[null, 22]`（局部修改，D07 的主要形态）
    - `{"min": 18, "max": 22}` / `{"min_credits": ...}`
    - 两端都为 null 或长度不对 → 视为没给区间，删掉该字段而不是让整条意图被拒。
    """

    if "credit_range" not in goal:
        return False
    value = goal["credit_range"]
    low: object = None
    high: object = None
    if isinstance(value, dict):
        low = next((value[name] for name in ("min", "min_credits", "lower", "from")
                    if name in value), None)
        high = next((value[name] for name in ("max", "max_credits", "upper", "to")
                     if name in value), None)
    elif isinstance(value, (list, tuple)) and len(value) in (1, 2):
        low = value[0]
        high = value[1] if len(value) == 2 else None
    else:
        goal["credit_range"] = None
        return True
    low_value, high_value = _credit_number(low), _credit_number(high)
    if low_value is None and high_value is None:
        goal["credit_range"] = None
        return True
    goal["credit_range"] = [low_value, high_value]
    return True


def normalize_model_payload(payload: dict) -> list[str]:
    """就地收敛真实模型的输出方言，返回做过的调整（写进证据，便于复现）。

    两类方言：

    1. **投影名**：`PREFERENCE_UPDATE` 需按 constraints 的 action 拆成
       `ADD_CONSTRAINT` / `REMOVE_CONSTRAINT`；其余投影名一对一映射。
       add / remove 混在一句里说明模型没分清要执行哪一类，抛 `ValueError`
       由调用方转成歧义错误——不猜。
    2. **null 列表**：`constraints: null` 等归一成 `[]`。

    只做这两件事。不在内部枚举里的名字原样保留，让调用方按未知操作拒绝。
    """

    notes: list[str] = []

    for field in LIST_VALUED_FIELDS:
        if field in payload and payload[field] is None:
            payload[field] = []
            notes.append(f"{field}: null -> []")

    identity = payload.get("identity")
    if isinstance(identity, dict) and _coerce_cohort(identity):
        notes.append("identity.cohort: 字符串年份 -> 整数")
    for item in payload.get("identity_candidates") or []:
        if isinstance(item, dict) and _coerce_cohort(item):
            notes.append("identity_candidates[].cohort: 字符串年份 -> 整数")
            break

    goal = payload.get("goal")
    if isinstance(goal, dict):
        if "credit_target" in goal and "target_credits" not in goal:
            goal["target_credits"] = goal.pop("credit_target")
            notes.append("goal.credit_target -> target_credits")
        if type(payload.get("partial")) is bool and "partial" not in goal:
            goal["partial"] = payload.pop("partial")
            notes.append("partial -> goal.partial")
        if goal.get("scope") == "current_plan":
            goal.pop("scope")
        # 方言：`min_credits` / `max_credits` / `credit_bounds` 折进 credit_range。
        # 留在 goal 里会被 `extra="forbid"` 拒绝，整轮变成"模型输出未通过校验"。
        for alias in ("min_credits", "max_credits", "credit_bounds", "credit_range_bounds"):
            if alias in goal:
                if goal.get("credit_range") is None and alias in ("min_credits", "max_credits"):
                    goal["credit_range"] = [goal.get("min_credits"), goal.get("max_credits")]
                goal.pop(alias, None)
                notes.append(f"goal.{alias} -> credit_range")
        if "partial" in goal and not isinstance(goal["partial"], bool):
            coerced = _coerce_bool(goal["partial"])
            if coerced is None:
                goal.pop("partial")
            else:
                goal["partial"] = coerced
            notes.append("goal.partial: 方言 -> 布尔")
        if _coerce_credit_range(goal):
            notes.append("goal.credit_range: 方言 -> [最低, 最高]，允许一端为 null")
    if payload.get("status") == "needs_clarification" and payload.get("operation") == "REMOVE_CONSTRAINT" and not payload.get("constraints"):
        payload["operation"] = "CLARIFY"
        notes.append("unresolved REMOVE_CONSTRAINT -> CLARIFY")
    for constraint in payload.get("constraints") or []:
        if isinstance(constraint, dict) and constraint.get("key") == "preference_general_education_first":
            if constraint.get("scope") == "long_term" and constraint.get("action") == "add" and constraint.get("params") == {}:
                constraint.update(key="preferred_course_groups", params={"value": ["通识课程"]})
                notes.append("general education preference -> explicit course group")

    memory = payload.get("memory")
    if isinstance(memory, dict):
        # 真实模型会把条目 ID 塞进 memory（`{id, value}`），但 ID 的字段是顶层
        # `memory_id`，memory 里只该有 key/value/scope/confirm_required。
        stray_id = memory.pop("id", None)
        if stray_id is not None:
            if not payload.get("memory_id"):
                payload["memory_id"] = str(stray_id)
            notes.append("memory.id -> memory_id（条目 ID 不属于 memory 结构）")
        value = memory.get("value")
        if isinstance(value, bool):
            # 上下文把偏好渲染成 `avoid_early_class=true`，模型照抄成布尔。
            # 但去重键是 `key=value` 的文本，value 必须是规范字符串。
            memory["value"] = "true" if value else "false"
            notes.append("memory.value: 布尔 -> 规范字符串")
        elif isinstance(value, (int, float)):
            memory["value"] = str(value)
            notes.append("memory.value: 数值 -> 规范字符串")

    operation = payload.get("operation")
    if not isinstance(operation, str):
        return notes

    if (operation in {"SIMULATE_CHANGE", "SCENARIO_SIMULATION"}
            and payload.get("scope") == "simulation" and payload.get("read_only") is True):
        payload.pop("scope")
        notes.append("redundant simulation scope removed")

    if operation == _DIRECTIONAL_PROJECTED_OPERATION:
        actions = {
            str(item.get("action"))
            for item in payload.get("constraints") or []
            if isinstance(item, dict) and item.get("action") is not None
        }
        if actions == {"add"}:
            payload["operation"] = IntentOperation.ADD_CONSTRAINT.value
            notes.append("operation: PREFERENCE_UPDATE -> ADD_CONSTRAINT（action=add）")
        elif actions == {"remove"}:
            payload["operation"] = IntentOperation.REMOVE_CONSTRAINT.value
            notes.append("operation: PREFERENCE_UPDATE -> REMOVE_CONSTRAINT（action=remove）")
        else:
            raise ValueError(
                "PREFERENCE_UPDATE 的 constraints 必须同向："
                f"实际 action={sorted(actions) or '缺失'}"
            )
        return notes

    alias = _PROJECTED_OPERATION_ALIASES.get(operation)
    if alias is not None:
        payload["operation"] = alias.value
        notes.append(f"operation: {operation} -> {alias.value}")
    return notes


class IntentStatus(str, Enum):
    OK = "ok"
    NEEDS_CLARIFICATION = "needs_clarification"
    ERROR = "error"



class Scope(str, Enum):
    """作用域：决定这条信息能活多久、能影响谁。"""

    LONG_TERM = "long_term"        # 跨会话的长期偏好，需确认
    CURRENT_PLAN = "current_plan"  # 只在当前 plan_version 有效
    FACT = "fact"                  # 学业事实（已修课程等），需来源分级


class ConstraintKey(str, Enum):
    """约束的稳定键名；具体是硬是软由组员4 的规则表决定，这里只记录用户意图。"""

    AVOID_EARLY_CLASS = "avoid_early_class"
    AVOID_FRIDAY = "avoid_friday"
    FREE_WEEKDAY_AFTERNOON = "free_weekday_afternoon"
    TARGET_CREDITS = "target_credits"
    PREFERRED_COURSE_GROUPS = "preferred_course_groups"
    MAX_WEEKLY_LOAD = "max_weekly_load"
    BALANCED_LOAD = "balanced_course_load"
    INCLUDE_COURSE = "include_course"
    EXCLUDE_COURSE = "exclude_course"


class ClarifyReason(str, Enum):
    MISSING_CURRICULUM = "missing_curriculum"                  # 完全没说年级/专业
    AMBIGUOUS_CURRICULUM = "ambiguous_curriculum"              # 说了但不完整或有多个可能方案
    AMBIGUOUS_COURSE_REFERENCE = "ambiguous_course_reference"  # "那门课"无先行词
    # V3 双届全专业覆盖新增：课程属于其他专业/年级方案，或是否计入学分需教务认定
    CROSS_MAJOR_REFERENCE = "cross_major_reference"
    MISSING_FIELD = "missing_field"
    # RC4：生命周期动作的目标缺失、歧义或与上下文不符
    TARGET_CONFIRMATION_REQUIRED = "target_confirmation_required"
    # RC4：约束没有显式作用域，无法判断是长期偏好还是本轮条件
    SCOPE_REQUIRED = "scope_required"
    CONFLICTING_CONSTRAINT = "conflicting_constraint"
    UNSUPPORTED_OPERATION = "unsupported_operation"
    # D5：学业事实已识别、课程已定位，但聊天落库链路尚未接入（组员3 已确认待接）。
    # 用澄清信道如实说明"我记下了但还写不进档案"，而不是假装已落库。
    FACT_CHANNEL_PENDING = "fact_channel_pending"
    DATA_UNKNOWN = "data_unknown"                              # 缺开课/先修数据，只能 UNKNOWN


class ProgramIdentity(_Strict):
    """培养方案身份线索；允许不完整，不完整的部分交由 CurriculumResolver 补。

    `major_name` 用于用户只说专业中文名、而正式 `major_code` 尚未由组员2 定稿的场景；
    此时 **不猜 code**，只保留名称，交由下游按正式名录匹配。
    """

    cohort: Cohort | None = None
    major_code: str | None = Field(default=None, min_length=1)
    major_name: str | None = Field(default=None, min_length=1)
    program_track: str | None = Field(default=None, min_length=1)
    curriculum_id: str | None = Field(default=None, min_length=1)
    curriculum_version: str | None = Field(default=None, min_length=1)

    @property
    def has_hint(self) -> bool:
        return any(
            value is not None
            for value in (
                self.cohort,
                self.major_code,
                self.major_name,
                self.program_track,
            )
        )


class ConstraintDelta(_Strict):
    """一条约束的增删意图；params 只放参数，不放解释文本。"""

    key: ConstraintKey
    action: Literal["add", "remove"]
    params: dict[str, ConstraintValue] = Field(default_factory=dict)
    scope: Scope = Scope.CURRENT_PLAN
    source_text: str | None = None


class GoalUpdate(_Strict):
    """学分目标修改；partial=True 表示只改用户明说的字段，其余保持原值。"""

    target_credits: int | None = Field(default=None, ge=0, le=40)
    #: 显式硬性区间 `[最低, 最高]`。**允许只给一端**——「把上限改成 22」本身就是局部修改，
    #: 真实模型就是这么吐的（`[null, 22]`）。D07 之前这里写死 `tuple[int, int]`，
    #: 一侧为 null 会整条 E-SCHEMA-INVALID，把局部修改判成"无法解析"。
    #: 缺的那一端由后端按生效状态合并，AI 不替它猜。
    credit_range: tuple[int | None, int | None] | None = None
    horizon: Literal["next_term", "this_year", "until_graduation"] | None = None
    partial: bool = True


class CourseReference(_Strict):
    """"这门课 / 刚才那门"的指代解析结果；解析不出来必须标 unresolved。"""

    surface: str = Field(min_length=1)
    resolution: Literal["resolved", "unresolved", "ambiguous"] = "unresolved"
    course_code: str | None = None
    candidates: list[str] = Field(default_factory=list)


class MemoryProposal(_Strict):
    """长期记忆提案：只提议，不写入；写入由组员3 在确认后完成。"""

    key: str = Field(min_length=1)
    value: str = Field(min_length=1)
    scope: Scope = Scope.LONG_TERM
    confirm_required: bool = True
    source_text: str | None = None


class FactClaim(_Strict):
    """学业事实自报（"我高数挂了"）：**只陈述，不落库**。

    组员3 的口径（D5 反馈第 3 条）：学业事实由 AI 抽取用户自报，教务导入提供官方
    成绩证据；"我高数挂了"应先**定位课程**，再生成 `FAILED` / `USER_DECLARED` 候选；
    课程不明确就澄清。聊天落库链路目前待接，所以本结构只承载"候选长什么样"，
    投影时不进入 v3 的 9 个公开字段，按 `UNMAPPED_FIELD:fact_claims` 声明降级。
    """

    course: CourseReference
    #: 自报结论。取值对齐 v3 的 `CompletionStatus`，接入时无需转换。
    status: Literal["PASSED", "FAILED", "IN_PROGRESS"]
    #: 证据分级。取值对齐 v3 的 `CompletedSourceType`：用户自报 vs 官方核验。
    #: 只有 `VERIFIED` 才能作为学分认定依据，`USER_DECLARED` 只能触发待确认。
    source_type: Literal["VERIFIED", "USER_DECLARED", "SIMULATED"] = "USER_DECLARED"
    scope: Scope = Scope.FACT
    source_text: str | None = None


class Clarification(_Strict):
    reason: ClarifyReason
    question: str = Field(min_length=1)
    missing_fields: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)


class IntentResult(_Strict):
    """一次用户输入的完整意图结果。所有响应都带 prompt_version 与 source，便于复验。"""

    schema_version: Literal["intent-v1"] = INTENT_SCHEMA_VERSION
    request_id: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    source: Literal["qwen", "mock"]
    model: str | None = None
    operation: IntentOperation
    status: IntentStatus = IntentStatus.OK
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)

    identity: ProgramIdentity | None = None
    identity_candidates: list[ProgramIdentity] = Field(default_factory=list)
    curriculum: CurriculumKey | None = None

    constraints: list[ConstraintDelta] = Field(default_factory=list)
    goal: GoalUpdate | None = None
    course_references: list[CourseReference] = Field(default_factory=list)
    # D5：学业事实候选（用户自报）。只陈述；落库链路待后端接，投影时登记为未映射字段。
    fact_claims: list[FactClaim] = Field(default_factory=list)
    memory: MemoryProposal | None = None
    plan_version: int | None = Field(default=None, ge=1)
    # D4（C13/RC4）：方案与记忆的类型化目标 ID。只给版本号时仍可解析，但投影无法生成
    # BusinessAction（v3 要求 target_id），会按 C6 转澄清并记 PLAN_TARGET_UNRESOLVED。
    plan_id: str | None = Field(default=None, min_length=1)
    memory_id: str | None = Field(default=None, min_length=1)

    clarification: Clarification | None = None
    error_code: str | None = None
    read_only: bool = False
    requires_confirmation: bool = False

    @model_validator(mode="after")
    def _check_state_consistency(self) -> "IntentResult":
        # 1. CLARIFY 与 needs_clarification 必须成对出现
        if self.operation is IntentOperation.CLARIFY:
            if self.status is not IntentStatus.NEEDS_CLARIFICATION:
                raise ValueError("CLARIFY 操作必须配合 status=needs_clarification")

        # 2. 待澄清时：必须给问题，且不得顺手锁定培养方案
        if self.status is IntentStatus.NEEDS_CLARIFICATION:
            if self.clarification is None:
                raise ValueError("status=needs_clarification 时必须给出 clarification")
            if self.curriculum is not None:
                raise ValueError("待澄清时不得锁定培养方案键，避免用错方案算学分")

        # 2b. 未达成 ok 的意图不得携带可执行变更（与 v3 的澄清/错误禁令保持一致）
        #     `fact_claims` 是只读产物（学业事实候选），不是可执行变更，允许在澄清态
        #     一并返回：链路接好前，它是"已识别但未落库"的唯一证据。
        if self.status is not IntentStatus.OK:
            if self.constraints or self.goal is not None or self.memory is not None:
                raise ValueError("非 ok 状态不得携带约束、目标或记忆提案")
            if self.plan_version is not None or self.plan_id is not None:
                raise ValueError("非 ok 状态不得携带方案目标")
            if self.memory_id is not None:
                raise ValueError("非 ok 状态不得携带记忆目标")

        # 3. 成功态不应带澄清；错误态必须带错误码且不得带澄清
        if self.status is IntentStatus.OK and self.clarification is not None:
            raise ValueError("status=ok 时不应携带 clarification")
        if self.status is IntentStatus.ERROR:
            if not self.error_code:
                raise ValueError("status=error 时必须给出 error_code")
            if self.clarification is not None:
                raise ValueError("status=error 时不应携带 clarification")

        # 4. 真实调用必须能追溯到具体模型（C11：model / prompt_version / request_id 可核查）
        if self.source == "qwen" and not self.model:
            raise ValueError("source=qwen 时必须记录 model，便于复验")

        # 5. 方案键与身份不得自相矛盾
        if self.curriculum is not None:
            if self.identity_candidates:
                raise ValueError("已锁定培养方案键时不应再保留身份候选")
            self._check_identity_matches_curriculum()

        # 6. 情景模拟只读，且不得写长期记忆
        if self.operation is IntentOperation.SIMULATE_CHANGE:
            if not self.read_only:
                raise ValueError("SIMULATE_CHANGE 必须 read_only=True，模拟结果不得落盘")
            if self.memory is not None:
                raise ValueError("情景模拟不得产生长期记忆提案")

        # 7. memory 只承载长期记忆，本轮约束必须走 constraints
        if self.memory is not None:
            if self.memory.scope is not Scope.LONG_TERM:
                raise ValueError("memory 字段只承载 long_term 提案；本轮条件请用 constraints")
            if not self.requires_confirmation:
                raise ValueError("提出长期记忆时必须 requires_confirmation=True")

        # 7b. D5：长期偏好属于"只提案"，与 memory 同一口径。
        #     漏了这个标志，投影出的 PREFERENCE_UPDATE 会被当成可直接生效的本轮约束。
        if any(item.scope is Scope.LONG_TERM for item in self.constraints) \
                and not self.requires_confirmation:
            raise ValueError("scope=long_term 的偏好必须 requires_confirmation=True（只提案，不直接生效）")

        self._check_operation_payload()
        return self

    def _check_operation_payload(self) -> None:
        """每个操作限制可更改的字段与作用域（项目书第五节）。"""
        op = self.operation
        has_mutation = bool(self.constraints) or self.goal is not None or self.memory is not None

        if op.is_query:
            # QUERY_CREDITS / COURSE_QUERY：只读，任何变更都视为越权
            if has_mutation:
                raise ValueError("只读查询类操作不得携带状态变更")

        if op is IntentOperation.COURSE_QUERY and not self.course_references:
            raise ValueError("COURSE_QUERY 必须给出至少一个课程指代（可 unresolved）")

        if op is IntentOperation.PROFILE_SETUP:
            if self.identity is None or not self.identity.has_hint:
                raise ValueError("PROFILE_SETUP 必须携带年级、专业或培养方向线索")
            if has_mutation or self.plan_version is not None or self.plan_id is not None:
                raise ValueError("PROFILE_SETUP 只声明身份，不得携带方案或约束变更")

        if op is IntentOperation.ADD_CONSTRAINT and not self.constraints:
            raise ValueError("ADD_CONSTRAINT 必须给出至少一条约束")

        if op is IntentOperation.REMOVE_CONSTRAINT and not self.constraints:
            raise ValueError("REMOVE_CONSTRAINT 必须给出被移除的约束键")

        if op is IntentOperation.UPDATE_GOAL and self.goal is None:
            raise ValueError("UPDATE_GOAL 必须给出 goal")

        if op in (IntentOperation.CONFIRM_PLAN, IntentOperation.ROLLBACK_PLAN):
            if self.plan_version is None:
                raise ValueError(f"{op.value} 必须给出 plan_version")

        if op in (IntentOperation.CONFIRM_MEMORY, IntentOperation.DELETE_MEMORY):
            if self.memory is None:
                raise ValueError(f"{op.value} 必须给出目标 memory")

        # 目标 ID 只允许出现在生命周期操作上，避免把 plan_id 塞进查询类意图
        if self.plan_id is not None and op not in (
                IntentOperation.CONFIRM_PLAN, IntentOperation.ROLLBACK_PLAN):
            raise ValueError("plan_id 只用于方案确认或回滚")
        if self.memory_id is not None and op not in (
                IntentOperation.CONFIRM_MEMORY, IntentOperation.DELETE_MEMORY):
            raise ValueError("memory_id 只用于记忆确认或删除")

        if op is IntentOperation.SWITCH_CURRICULUM:
            ident = self.identity
            if ident is None or not ident.has_hint:
                raise ValueError("SWITCH_CURRICULUM 必须携带年级、专业或培养方向线索")
            if self.curriculum is not None:
                raise ValueError("切换方案不得直接锁定旧键，必须交给 CurriculumResolver 重解析")

        if op is IntentOperation.CLARIFY and has_mutation:
            raise ValueError("CLARIFY 不得携带状态变更")

    def _check_identity_matches_curriculum(self) -> None:
        ident = self.identity
        if ident is None:
            return
        key = self.curriculum
        assert key is not None  # 调用点已判空
        for name, given, expected in (
            ("cohort", ident.cohort, key.cohort),
            ("major_code", ident.major_code, key.major_code),
            ("program_track", ident.program_track, key.program_track),
        ):
            if given is not None and given != expected:
                raise ValueError(
                    f"身份与培养方案键冲突：{name}={given!r} 但 curriculum.{name}={expected!r}"
                )


__all__ = [
    "INTENT_SCHEMA_VERSION",
    "PROMPT_VERSION",
    "Clarification",
    "ClarifyReason",
    "ConstraintDelta",
    "ConstraintKey",
    "ConstraintValue",
    "CourseReference",
    "GoalUpdate",
    "IntentOperation",
    "IntentResult",
    "IntentStatus",
    "MemoryProposal",
    "ProgramIdentity",
    "Scope",
]

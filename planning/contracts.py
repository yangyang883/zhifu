"""智辅（PathPilot）规划模块数据契约（D1）。

沿用仓库已有的 Pydantic v2 风格：
- CurriculumKey 直接复用 backend/app/contracts/v3.py 的定义，保证五字段方案键与组员 3 完全一致；
- RuleIssue 在 v3 公共字段（rule_id、status、message）基础上扩展规划模块所需字段，
  并提供 to_v3_rule_issue() 便于向组员 3 的 ChatTurnResponse 最小兼容转换；
- 为 D4（候选枚举）、D5（软约束评分）和 D6（无解解释与情景模拟）预留结构字段。
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from backend.app.contracts.v3 import CurriculumKey
from backend.app.contracts.v3 import RuleIssue as V3RuleIssue

# 非空且去除首尾空白的字符串类型，用于标识类字段的结构校验
NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

# 培养方案与规则证据状态：只有 VERIFIED 数据可作为硬约束依据
EvidenceState = Literal["VERIFIED", "PARTIAL", "PENDING"]

# 硬约束检查结论：数据不足时必须返回 UNKNOWN，禁止默认 PASS 或 FAIL
CheckStatus = Literal["PASS", "FAIL", "UNKNOWN"]

# 规则检查结果的证据层级
EvidenceLevel = Literal["COMPUTED", "SOURCE_BACKED", "USER_DECLARED", "UNKNOWN"]

# 已修课程记录来源：USER_DECLARED 且未确认时在已修检查中判为 UNKNOWN
CompletedSourceType = Literal["VERIFIED", "USER_DECLARED", "SIMULATED"]


class PlanningModel(BaseModel):
    """规划模块统一基类，禁止未声明的额外字段静默透传。"""

    model_config = ConfigDict(extra="forbid")


class CompletedCourse(PlanningModel):
    """学生已修课程记录。"""

    course_code: NonEmptyStr
    source_type: CompletedSourceType = "USER_DECLARED"
    # 当 source_type 为 USER_DECLARED 时，confirmed=False 表示未经系统/教务核实
    confirmed: bool = False
    # 可选归属方案编号；若显式携带且与请求方案不一致，将触发跨方案拒绝
    curriculum_id: NonEmptyStr | None = None


class HardConstraints(PlanningModel):
    """规划硬约束输入参数（如目标学分上下限）。"""

    min_credits: float | None = Field(default=None, ge=0)
    max_credits: float | None = Field(default=None, ge=0)
    required_courses: list[NonEmptyStr] = Field(default_factory=list)
    excluded_courses: list[NonEmptyStr] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_credit_bounds(self) -> HardConstraints:
        """校验学分上下限逻辑，避免出现下限大于上限的非法输入。"""
        if (
            self.min_credits is not None
            and self.max_credits is not None
            and self.min_credits > self.max_credits
        ):
            raise ValueError("min_credits 不能大于 max_credits")
        return self


class SoftPreferences(PlanningModel):
    """软偏好输入参数（为 D5 软约束评分预留字段，本阶段不参与打分）。"""

    target_credits: float | None = Field(default=None, ge=0)
    avoid_early_morning: bool = False
    prefer_free_friday: bool = False
    preferred_course_groups: list[NonEmptyStr] = Field(default_factory=list)


class PlanRequest(PlanningModel):
    """学生侧规划请求。必须携带完整的五字段培养方案键。"""

    request_id: NonEmptyStr
    student_id: NonEmptyStr
    curriculum: CurriculumKey
    completed_courses: list[CompletedCourse] = Field(default_factory=list)
    candidate_courses: list[NonEmptyStr] = Field(default_factory=list)
    hard_constraints: HardConstraints = Field(default_factory=HardConstraints)
    soft_preferences: SoftPreferences = Field(default_factory=SoftPreferences)
    is_simulated: bool = True
    # 为 D6 情景模拟预留说明字段，本阶段不做模拟逻辑
    scenario_note: str | None = None


class Course(PlanningModel):
    """培养方案课程目录中的单门课程。"""

    course_code: NonEmptyStr
    course_name: NonEmptyStr
    # 学分不可为负数，负数学分在结构校验阶段直接拒绝
    credits: float = Field(ge=0)
    course_group: NonEmptyStr
    curriculum_id: NonEmptyStr
    evidence_state: EvidenceState = "PENDING"
    source_ref: str | None = None
    is_simulated: bool = True


class PrerequisiteRule(PlanningModel):
    """结构化先修规则，带证据状态和归属方案编号。"""

    rule_id: NonEmptyStr
    course_code: NonEmptyStr
    required_courses: list[NonEmptyStr] = Field(default_factory=list)
    curriculum_id: NonEmptyStr
    evidence_state: EvidenceState = "PENDING"
    source_ref: str | None = None


class TimeSlot(PlanningModel):
    """单段上课时间（星期与节次）。"""

    day_of_week: int = Field(ge=1, le=7)
    start_period: int = Field(ge=1, le=14)
    end_period: int = Field(ge=1, le=14)

    @model_validator(mode="after")
    def validate_period_range(self) -> TimeSlot:
        """结束节次必须大于等于开始节次。"""
        if self.end_period < self.start_period:
            raise ValueError("end_period 不能小于 start_period")
        return self


class Offering(PlanningModel):
    """教学班与上课时间信息（允许缺失或未核实）。"""

    offering_id: NonEmptyStr
    course_code: NonEmptyStr
    curriculum_id: NonEmptyStr
    time_slots: list[TimeSlot] = Field(default_factory=list)
    evidence_state: EvidenceState = "PENDING"
    source_ref: str | None = None
    is_simulated: bool = True


class CurriculumContext(PlanningModel):
    """培养方案侧上下文数据，由编排器从课程仓库取出后传入规划模块。"""

    curriculum: CurriculumKey
    # 课程目录整体核实状态；为 PENDING 时，课程存在性检查应返回 UNKNOWN
    catalog_evidence_state: EvidenceState = "PENDING"
    courses: list[Course] = Field(default_factory=list)
    prerequisites: list[PrerequisiteRule] = Field(default_factory=list)
    offerings: list[Offering] = Field(default_factory=list)
    is_simulated: bool = True


class RuleIssue(PlanningModel):
    """统一规则检查结果，供 D1-D3 硬约束与后续 D5/D6 复用。"""

    rule_id: NonEmptyStr
    code: NonEmptyStr
    status: CheckStatus
    message: NonEmptyStr
    course_codes: list[str] = Field(default_factory=list)
    evidence_level: EvidenceLevel
    source_ref: str | None = None
    curriculum_id: NonEmptyStr

    def to_v3_rule_issue(self) -> V3RuleIssue:
        """转换为 backend/app/contracts/v3.py 定义的最小公共 RuleIssue。"""
        return V3RuleIssue(
            rule_id=self.rule_id,
            status=self.status,
            message=self.message,
        )


class PlanCandidate(PlanningModel):
    """单个候选选课方案。total_credits 仅表示候选课程学分求和，不替代毕业学分核查。"""

    candidate_id: NonEmptyStr
    course_codes: list[str]
    total_credits: float = Field(ge=0)
    # 没有任何 FAIL 检查项时为 True
    valid: bool
    # 存在至少一个 UNKNOWN 检查项时为 True；此时不得表述为“已通过全部检查”
    has_unknown: bool
    unknown_count: int = Field(default=0, ge=0)
    hard_issues: list[RuleIssue] = Field(default_factory=list)
    # 为 D5 软约束评分预留，本次固定为 None
    soft_score: dict[str, float] | None = None
    evidence_refs: list[str] = Field(default_factory=list)
    # 本次 D1 Mock 求解器固定为 "MOCK"
    label: NonEmptyStr = "MOCK"
    is_simulated: bool = True


class PlanResult(PlanningModel):
    """规划求解总输出，包含方案键、候选方案列表及请求级错误。"""

    request_id: NonEmptyStr
    student_id: NonEmptyStr
    curriculum: CurriculumKey
    candidates: list[PlanCandidate] = Field(default_factory=list)
    errors: list[RuleIssue] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    # 为 D6 无解解释预留，本阶段不做无解归因
    infeasibility_reason: str | None = None
    is_simulated: bool = True


class ValidationResult(PlanningModel):
    """D2 输入校验与待选课程过滤结果，显式区分已核实数据与模拟数据。"""

    is_valid: bool
    errors: list[RuleIssue] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    filtered_candidates: list[str] = Field(default_factory=list)
    unknown_fields: list[str] = Field(default_factory=list)
    verified_data_items: list[str] = Field(default_factory=list)
    simulated_data_items: list[str] = Field(default_factory=list)


__all__ = [
    "CheckStatus",
    "CompletedCourse",
    "CompletedSourceType",
    "Course",
    "CurriculumContext",
    "CurriculumKey",
    "EvidenceLevel",
    "EvidenceState",
    "HardConstraints",
    "NonEmptyStr",
    "Offering",
    "PlanCandidate",
    "PlanRequest",
    "PlanResult",
    "PlanningModel",
    "PrerequisiteRule",
    "RuleIssue",
    "SoftPreferences",
    "TimeSlot",
    "V3RuleIssue",
    "ValidationResult",
]

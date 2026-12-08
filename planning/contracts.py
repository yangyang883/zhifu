"""智辅（PathPilot）规划模块数据契约（D1–D6）。

沿用仓库已有的 Pydantic v2 风格：
- CurriculumKey 直接复用 backend/app/contracts/v3.py 的定义，保证五字段方案键与组员 3 完全一致；
- RuleIssue 在 v3 公共字段（rule_id、status、message）基础上扩展规划模块所需字段，
  并提供 to_v3_rule_issue() 便于向组员 3 的 ChatTurnResponse 最小兼容转换；
- 在 D1–D3 基础上补充 D4（枚举求解与教学班选择）、D5（软约束评分）与 D6（无解解释、放宽建议、情景模拟）模型，
  所有新增字段均提供向后兼容默认值，不破坏已有调用方。
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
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

# 修读状态（ISSUE-05）：仅 PASSED 算满足先修并从待选剔除；FAILED 允许重修；IN_PROGRESS 先修待核实
CompletionStatus = Literal["PASSED", "FAILED", "IN_PROGRESS"]


class PlanningModel(BaseModel):
    """规划模块统一基类，禁止未声明的额外字段静默透传。"""

    model_config = ConfigDict(extra="forbid")


class CompletedCourse(PlanningModel):
    """学生已修课程记录。

    重要提示（NEW-02）：completion_status 默认值 "PASSED"（通过）仅用于兼容原有调用；
    联调时调用方必须传入真实的修读状态（PASSED / FAILED / IN_PROGRESS），
    否则挂科或在修的课程会被当成已经通过。
    """

    course_code: NonEmptyStr
    source_type: CompletedSourceType = "USER_DECLARED"
    # 当 source_type 为 USER_DECLARED 时，confirmed=False 表示未经系统/教务核实
    confirmed: bool = False
    # 修读状态：默认值 "PASSED"（通过）仅用于兼容原有调用；联调时调用方必须传入真实修读状态，
    # 否则挂科（FAILED）或在修（IN_PROGRESS）课程会被当成已经通过（不新增成绩字段）
    completion_status: CompletionStatus = "PASSED"
    # 可选归属方案编号；若显式携带且与请求方案不一致，将触发跨方案拒绝
    curriculum_id: NonEmptyStr | None = None


def _completed_course_priority(record: CompletedCourse) -> tuple[int, int]:
    """同一课程存在多条修读记录时的归并优先级：已通过优先于在修与未通过，已核实优先于未确认。"""
    if record.completion_status == "PASSED":
        if record.source_type == "VERIFIED":
            return (3, 3)
        if record.source_type == "USER_DECLARED" and record.confirmed:
            return (3, 2)
        if record.source_type == "SIMULATED":
            return (3, 1)
        return (3, 0)
    if record.completion_status == "IN_PROGRESS":
        return (2, 1 if record.confirmed else 0)
    return (1, 1 if record.confirmed else 0)


def resolve_completed_course_map(
    completed_courses: Iterable[CompletedCourse],
) -> dict[str, CompletedCourse]:
    """按优先级归并同一课程的多条修读记录（如先挂科后重修通过），避免后项覆盖前项。"""
    resolved: dict[str, CompletedCourse] = {}
    for comp in completed_courses:
        existing = resolved.get(comp.course_code)
        if existing is None or _completed_course_priority(comp) > _completed_course_priority(existing):
            resolved[comp.course_code] = comp
    return resolved


class HardConstraints(PlanningModel):
    """规划硬约束输入参数（如学生明确声明的硬性学分上下限）。"""

    min_credits: float | None = Field(default=None, ge=0)
    max_credits: float | None = Field(default=None, ge=0)
    # 只有当请求把学分上下限明确标成硬性限制时，才作为 CREDIT_BOUNDS 硬约束淘汰候选
    credit_bounds_is_hard: bool = False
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
    """软偏好输入参数（用于 D5 软约束评分排序，不用于淘汰候选）。"""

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
    """统一规则检查结果，供 D1–D6 硬约束与无解解释复用。"""

    rule_id: NonEmptyStr
    code: NonEmptyStr
    status: CheckStatus
    message: NonEmptyStr
    course_codes: list[str] = Field(default_factory=list)
    evidence_level: EvidenceLevel
    source_ref: str | None = None
    curriculum_id: NonEmptyStr

    def to_v3_rule_issue(
        self,
        curriculum: CurriculumKey | None = None,
        verified_at: datetime | str | None = None,
    ) -> V3RuleIssue:
        """转换为 backend/app/contracts/v3.py 定义的公共 RuleIssue（兼容无参调用与传入外层方案键）。"""
        if curriculum is not None and curriculum.curriculum_id != self.curriculum_id:
            raise ValueError("Planning rule belongs to another curriculum")
        source_ref = (
            self.source_ref.strip()
            if isinstance(self.source_ref, str) and self.source_ref.strip()
            else None
        )
        formatted_verified_at: datetime | str | None = (
            verified_at
            if (
                verified_at is not None
                and curriculum is not None
                and source_ref is not None
                and self.status != "UNKNOWN"
            )
            else None
        )
        return V3RuleIssue(
            rule_id=self.rule_id,
            code=self.code,
            status=self.status,
            message=self.message,
            course_codes=list(self.course_codes),
            evidence_level=self.evidence_level,
            source_ref=source_ref,
            curriculum=curriculum,
            verified_at=formatted_verified_at,
            unknown_reason=self.message if self.status == "UNKNOWN" else None,
        )


class SoftScoreResult(PlanningModel):
    """D5 软约束评分明细，区分实际得分项、按中性分计入的无法判断项与未满足偏好。"""

    total_score: float = Field(ge=0)
    item_scores: dict[str, float] = Field(default_factory=dict)
    neutral_scored_items: dict[str, float] = Field(default_factory=dict)
    weights: dict[str, float] = Field(default_factory=dict)
    unknown_items: list[str] = Field(default_factory=list)
    unmet_preferences: list[str] = Field(default_factory=list)
    summary: str
    based_on_simulated_schedule: bool = False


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
    # 兼容字典形式得分（D1 Mock 保持为 None，D4/D5 填入总分与各项得分）
    soft_score: dict[str, float] | None = None
    soft_score_detail: SoftScoreResult | None = None
    # 多教学班选择结果：course_code -> offering_id
    selected_offerings: dict[str, str] = Field(default_factory=dict)
    # A/B 方案差异说明（写明 B 相比 A 多了哪些课、少了哪些课）
    diff_summary: str | None = None
    # 未满足的偏好说明，供组员 1 生成解释时引用
    unmet_preferences: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    label: NonEmptyStr = "MOCK"
    is_simulated: bool = True


class InfeasibilityExplanation(PlanningModel):
    """D6 无解判定与原因汇总结果。"""

    status: Literal["UNSAT", "UNKNOWN"]
    truncated: bool = False
    enumerated_count: int = Field(default=0, ge=0)
    summary: str
    failed_check_counts: dict[str, int] = Field(default_factory=dict)
    top_conflict_pairs: list[str] = Field(default_factory=list)
    most_involved_courses: list[str] = Field(default_factory=list)
    is_simulated: bool = True


class RelaxationSuggestion(PlanningModel):
    """D6 经重新求解验证的最小放宽建议（ISSUE-06 扩展两步放宽）。"""

    suggestion_id: NonEmptyStr
    step_count: Literal[1, 2] = 1
    action_type: Literal[
        "REMOVE_CANDIDATE_COURSE",
        "RELAX_CREDIT_MIN",
        "RELAX_CREDIT_MAX",
        "REMOVE_REQUIRED_COURSE",
        "REMOVE_TWO_CANDIDATE_COURSES",
        "RELAX_CREDIT_AND_REMOVE_COURSE",
    ]
    description: NonEmptyStr
    removed_courses_count: int = Field(default=0, ge=0)
    relaxation_magnitude: float = Field(default=0.0, ge=0)
    # 必须重新求解验证且至少产出 1 个有效候选才能输出
    verified_valid_candidate_count: int = Field(ge=1)
    target_courses: list[str] = Field(default_factory=list)
    new_min_credits: float | None = None
    new_max_credits: float | None = None


class ScenarioChange(PlanningModel):
    """D6 只读情景模拟的假设改动描述。"""

    change_type: Literal[
        "REMOVE_CANDIDATE",
        "ADD_CANDIDATE",
        "UPDATE_TARGET_CREDITS",
        "TOGGLE_PREFERENCE",
    ]
    course_code: str | None = None
    target_credits: float | None = Field(default=None, ge=0)
    preference_name: Literal["avoid_early_morning", "prefer_free_friday"] | None = None
    preference_value: bool | None = None
    note: str | None = None


class ScenarioDiff(PlanningModel):
    """情景模拟结果与基准方案的变化对比。"""

    added_courses: list[str] = Field(default_factory=list)
    removed_courses: list[str] = Field(default_factory=list)
    credit_delta: float = 0.0
    hard_constraint_changes: list[str] = Field(default_factory=list)
    score_delta: float | None = None
    summary: str


class PlanResult(PlanningModel):
    """规划求解总输出，包含方案键、候选方案列表、截断与无解信息。"""

    request_id: NonEmptyStr
    student_id: NonEmptyStr
    curriculum: CurriculumKey
    solver_mode: Literal["MOCK", "ENUMERATE", "SCENARIO"] = "MOCK"
    status: Literal["OK", "INSUFFICIENT_CANDIDATES", "UNSAT", "UNKNOWN", "INVALID"] = "OK"
    candidates: list[PlanCandidate] = Field(default_factory=list)
    errors: list[RuleIssue] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    truncated: bool = False
    enumerated_count: int = Field(default=0, ge=0)
    valid_candidate_count: int = Field(default=0, ge=0)
    enumeration_strategy: str = "SIZE_ASC"
    enumeration_note: str | None = None
    size_completion: dict[int, bool] = Field(default_factory=dict)
    insufficiency_reason: str | None = None
    infeasibility_reason: str | None = None
    infeasibility_detail: InfeasibilityExplanation | None = None
    is_simulated: bool = True


class ScenarioResult(PlanningModel):
    """D6 情景模拟总输出，显式标记为非持久化只读模拟。"""

    label: Literal["SCENARIO"] = "SCENARIO"
    persisted: bool = False
    persistence_notice: str = (
        "本次情景模拟仅在内存副本上执行，未写入任何方案版本，不是当前生效的方案。"
    )
    change: ScenarioChange
    baseline_result: PlanResult
    simulated_result: PlanResult
    diff: ScenarioDiff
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
    "CompletionStatus",
    "Course",
    "CurriculumContext",
    "CurriculumKey",
    "EvidenceLevel",
    "EvidenceState",
    "HardConstraints",
    "InfeasibilityExplanation",
    "NonEmptyStr",
    "Offering",
    "PlanCandidate",
    "PlanRequest",
    "PlanResult",
    "PlanningModel",
    "PrerequisiteRule",
    "RelaxationSuggestion",
    "RuleIssue",
    "ScenarioChange",
    "ScenarioDiff",
    "ScenarioResult",
    "SoftPreferences",
    "SoftScoreResult",
    "TimeSlot",
    "V3RuleIssue",
    "ValidationResult",
    "resolve_completed_course_map",
]

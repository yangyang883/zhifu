from datetime import datetime
from typing import Annotated, Literal, Optional, Union, get_args

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator

Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Cohort = Literal[2024, 2025]
Source = Literal["mock", "qwen", "user", "system"]
NO_PROGRAM_TRACK = "none"
CoverageStatus = Literal["VERIFIED", "PARTIAL", "PENDING"]
EvidenceLevel = Literal["COMPUTED", "SOURCE_BACKED", "USER_DECLARED", "UNKNOWN"]
CompletionStatus = Literal["PASSED", "FAILED", "IN_PROGRESS"]
CompletedSourceType = Literal["VERIFIED", "USER_DECLARED", "SIMULATED"]
StateTarget = Annotated[str, StringConstraints(
    pattern=r"^((constraints|preferences)\.[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*|goal\.(target_credits|horizon))$",
)]
ClarificationCode = Literal[
    "CURRICULUM_REQUIRED", "CURRICULUM_AMBIGUOUS", "CURRICULUM_NOT_FOUND",
    "CURRICULUM_MISMATCH", "PROGRAM_TRACK_REQUIRED", "INTENT_CLARIFICATION_REQUIRED",
]
ErrorCode = Literal[
    "INVALID_REQUEST", "CURRICULUM_REQUIRED", "CURRICULUM_AMBIGUOUS",
    "CURRICULUM_NOT_FOUND", "CURRICULUM_MISMATCH", "PROGRAM_TRACK_REQUIRED",
    "SERVICE_UNAVAILABLE", "GATEWAY_TIMEOUT", "UPSTREAM_ERROR", "UPSTREAM_SCHEMA_INVALID",
    "CONTEXT_CONFLICT", "FORBIDDEN", "STATE_VERSION_CONFLICT", "INTENT_CLARIFICATION_REQUIRED",
]


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CurriculumKey(ContractModel):
    cohort: Cohort
    major_code: Identifier
    program_track: Identifier
    curriculum_id: Identifier
    curriculum_version: Identifier


class CurriculumSelector(ContractModel):
    cohort: Optional[Cohort] = None
    major_code: Optional[Identifier] = None
    program_track: Optional[Identifier] = None
    curriculum_id: Optional[Identifier] = None
    curriculum_version: Optional[Identifier] = None


class StudentProfile(ContractModel):
    student_id: Identifier
    cohort: Cohort
    major_code: Optional[Identifier] = None
    program_track: Optional[Identifier] = None
    curriculum: Optional[CurriculumKey] = None

    @model_validator(mode="after")
    def match_identity(self):
        if self.curriculum and (
            self.cohort, self.major_code, self.program_track
        ) != (
            self.curriculum.cohort, self.curriculum.major_code, self.curriculum.program_track
        ):
            raise ValueError("Profile and curriculum identity must match")
        return self


class ChatTurnRequest(ContractModel):
    message: Identifier
    curriculum: Optional[Union[CurriculumKey, CurriculumSelector]] = None
    session_id: Optional[Identifier] = None


class RuleIssue(ContractModel):
    rule_id: Identifier
    status: Literal["PASS", "FAIL", "UNKNOWN"]
    message: Identifier
    code: Optional[Identifier] = None
    course_codes: list[Identifier] = Field(default_factory=list)
    evidence_level: Optional[EvidenceLevel] = None
    source_ref: Optional[Identifier] = None
    curriculum: Optional[CurriculumKey] = None
    verified_at: Optional[datetime] = None
    unknown_reason: Optional[Identifier] = None

    @model_validator(mode="after")
    def check_evidence(self):
        if self.verified_at is not None and (
            self.source_ref is None or self.curriculum is None or self.status == "UNKNOWN"
        ):
            raise ValueError("Rule verification requires a source, full curriculum and known result")
        if self.unknown_reason is not None and self.status != "UNKNOWN":
            raise ValueError("Only UNKNOWN can carry an unknown reason")
        return self


class CreditAuditResult(ContractModel):
    curriculum: CurriculumKey
    rule_issues: list[RuleIssue] = Field(default_factory=list)
    coverage: CoverageStatus
    unknown_reason: Optional[Identifier] = None
    evidence_refs: list[Identifier] = Field(default_factory=list)
    audited_at: Optional[datetime] = None
    simulated: bool = False

    @model_validator(mode="after")
    def validate_coverage_consistency(self):
        if any(issue.curriculum is not None and issue.curriculum != self.curriculum
               for issue in self.rule_issues):
            raise ValueError("Rule evidence must match the audited curriculum")
        if self.coverage == "VERIFIED":
            if self.unknown_reason is not None or self.simulated:
                raise ValueError("VERIFIED requires real data without an aggregate unknown reason")
            if not self.rule_issues or not self.evidence_refs or self.audited_at is None:
                raise ValueError("VERIFIED requires rules, evidence references and audit time")
        elif self.unknown_reason is None and not any(
            issue.status == "UNKNOWN" for issue in self.rule_issues
        ):
            raise ValueError(
                "Non-VERIFIED audit requires unknown_reason or an UNKNOWN rule issue"
            )
        return self


class StateDelta(ContractModel):
    operation: Literal["ADD", "REMOVE", "UPDATE", "CLARIFY"]
    target: Optional[StateTarget] = None
    value: Optional[JsonValue] = None
    expected_version: Optional[int] = Field(default=None, strict=True, ge=0)

    @model_validator(mode="after")
    def validate_operation(self):
        if self.operation == "CLARIFY" and any(
            item is not None for item in (self.target, self.value, self.expected_version)
        ):
            raise ValueError("CLARIFY cannot change state")
        if self.operation != "CLARIFY" and self.target is None:
            raise ValueError("Mutation requires a target")
        if self.operation in ("ADD", "UPDATE") and self.value is None:
            raise ValueError("ADD and UPDATE require a value")
        if self.operation == "REMOVE" and self.value is not None:
            raise ValueError("REMOVE only accepts a target")
        if self.value is not None and self.target == "goal.target_credits" and (
            type(self.value) is not int or not 0 <= self.value <= 40
        ):
            raise ValueError("Goal credits require an integer between 0 and 40")
        if self.value is not None and self.target == "goal.horizon" and self.value not in (
            "next_term", "this_year", "until_graduation",
        ):
            raise ValueError("Invalid goal horizon")
        return self


ActionType = Literal["CONFIRM_PLAN", "ROLLBACK_PLAN", "CONFIRM_MEMORY", "DELETE_MEMORY",
                     "SWITCH_CURRICULUM"]
ACTION_TYPES = {"CONFIRM_PLAN", "ROLLBACK_PLAN", "CONFIRM_MEMORY", "DELETE_MEMORY", "SWITCH_CURRICULUM"}


class BusinessAction(ContractModel):
    action: ActionType
    target_id: Optional[Identifier] = None
    target_version: Optional[int] = Field(default=None, strict=True, ge=1)
    curriculum: Optional[CurriculumKey] = None
    requires_confirmation: Literal[True] = True

    @model_validator(mode="after")
    def validate_target(self):
        if self.action == "SWITCH_CURRICULUM":
            if self.curriculum is None or self.target_id is not None or self.target_version is not None:
                raise ValueError("Switch requires a complete target curriculum only")
        elif self.target_id is None:
            raise ValueError("Action requires a target identifier")
        elif self.action in ("CONFIRM_PLAN", "ROLLBACK_PLAN") and (
            self.target_version is None or self.curriculum is None
        ):
            raise ValueError("Plan action requires an exact version and curriculum")
        return self


class IntentConstraint(ContractModel):
    key: Identifier
    action: Literal["add", "remove", "update"]
    params: dict[str, JsonValue] = Field(default_factory=dict)
    scope: Literal["long_term", "current_plan", "fact", "simulation"]
    source_text: Optional[str] = None
    original_scope: Optional[Literal["long_term", "current_plan", "fact"]] = None

    @model_validator(mode="after")
    def check_original_scope(self):
        if self.original_scope is not None and self.scope != "simulation":
            raise ValueError("Original scope is reserved for simulation")
        return self


class IntentClarification(ContractModel):
    reason: Identifier
    question: Identifier
    missing_fields: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)


EntityKey = Literal[
    "cohort", "major_code", "major_name", "program_track", "curriculum_id", "curriculum_version",
    "identity_candidates", "goal", "course_references", "plan_version", "curriculum", "memory",
    "target_credits", "course_codes", "avoid_early",
]


class IntentResult(ContractModel):
    intent_type: Literal[
        "PROFILE_SETUP", "COURSE_QUERY", "CREDIT_AUDIT", "PLAN_CREATE",
        "PLAN_UPDATE", "PREFERENCE_UPDATE", "SCENARIO_SIMULATION", "CLARIFY",
        "CONFIRM_PLAN", "ROLLBACK_PLAN", "CONFIRM_MEMORY", "DELETE_MEMORY", "SWITCH_CURRICULUM",
    ]
    entities: dict[EntityKey, JsonValue] = Field(default_factory=dict)
    constraints: list[IntentConstraint] = Field(default_factory=list)
    state_delta: list[StateDelta] = Field(default_factory=list)
    business_action: Optional[BusinessAction] = None
    needs_clarification: bool = False
    clarification_question: Optional[Identifier] = None
    clarification_info: Optional[IntentClarification] = None
    source: Literal["mock", "qwen"]
    prompt_version: Identifier
    request_id: Optional[Identifier] = None
    model: Optional[Identifier] = None
    confidence: Optional[float] = Field(default=None, ge=0, le=1)
    read_only: bool = False
    requires_confirmation: bool = False
    error_code: Optional[Identifier] = None

    @model_validator(mode="after")
    def validate_clarification(self):
        if self.source == "qwen" and (self.model is None or self.request_id is None):
            raise ValueError("Qwen provenance requires model and request identifier")
        if self.source == "mock" and self.model is not None:
            raise ValueError("Mock intent cannot name a real model")
        if self.needs_clarification != (self.clarification_question is not None):
            raise ValueError("Clarification flag and question must agree")
        if self.clarification_info is not None and self.clarification_info.question != self.clarification_question:
            raise ValueError("Structured clarification must match the question")
        if self.intent_type == "CLARIFY" and not self.needs_clarification:
            raise ValueError("CLARIFY requires a question")
        if self.business_action is not None and self.business_action.action != self.intent_type:
            raise ValueError("Business action must match the intent type")
        if self.needs_clarification and self.error_code:
            raise ValueError("A clarification cannot also be an error")
        guarded = self.needs_clarification or self.error_code or self.read_only or (
            self.intent_type in ("SCENARIO_SIMULATION", "COURSE_QUERY", "CREDIT_AUDIT")
        )
        if guarded and (self.business_action is not None
                        or any(delta.operation != "CLARIFY" for delta in self.state_delta)):
            raise ValueError("Intent cannot propose a mutation")
        if self.intent_type in ACTION_TYPES and not guarded and self.business_action is None:
            raise ValueError("A resolved business intent requires its typed action")
        if self.business_action is not None and self.state_delta:
            raise ValueError("Business actions cannot be combined with generic deltas")
        if self.requires_confirmation and any(delta.operation != "CLARIFY" for delta in self.state_delta):
            raise ValueError("Unconfirmed intent cannot supply executable state deltas")
        return self


class Memory(ContractModel):
    memory_id: Identifier
    student_id: Identifier
    category: Literal["long_term", "current_plan", "fact", "simulation"]
    content: Identifier
    status: Literal["pending", "confirmed", "deleted"] = "pending"
    source: Source
    curriculum: Optional[CurriculumKey] = None
    created_at: datetime

    @model_validator(mode="after")
    def scope_facts(self):
        if self.category == "fact" and self.curriculum is None:
            raise ValueError("Academic facts require a curriculum")
        if self.status == "confirmed" and (self.source == "mock" or self.category == "simulation"):
            raise ValueError("Mock or simulation memory cannot be confirmed")
        return self


class PlanVersion(ContractModel):
    plan_id: Identifier
    student_id: Identifier
    curriculum: CurriculumKey
    version: int = Field(strict=True, ge=1)
    status: Literal["draft", "confirmed", "superseded", "simulation"]
    created_at: datetime


class TurnScope(ContractModel):
    student_id: Identifier
    session_id: Identifier
    curriculum: Optional[CurriculumKey] = None
    turn_index: int = Field(strict=True, ge=0)


class RecentTurn(TurnScope):
    role: Literal["user", "assistant"]
    text: Annotated[str, StringConstraints(min_length=1, max_length=4000)]


class PendingClarification(TurnScope):
    field: Identifier
    question: Identifier


class ChatContext(ContractModel):
    request_id: Identifier
    student_id: Optional[Identifier] = None
    current_plan: Optional[PlanVersion] = None
    previous_plan: Optional[PlanVersion] = None
    session_id: Optional[Identifier] = None
    profile: Optional[StudentProfile] = None
    curriculum: Optional[CurriculumKey] = None
    recent_turns: list[RecentTurn] = Field(default_factory=list, max_length=8)
    pending_clarification: Optional[PendingClarification] = None
    turn_index: Optional[int] = Field(default=None, strict=True, ge=0)
    effective_state: list[IntentConstraint] = Field(default_factory=list)
    state_version: Optional[int] = Field(default=None, strict=True, ge=0)

    @model_validator(mode="after")
    def match_profile_scope(self):
        if self.profile is not None and self.curriculum is not None:
            if self.profile.curriculum != self.curriculum:
                raise ValueError("Context curriculum must match the bound profile")
        if self.profile and self.student_id and self.profile.student_id != self.student_id:
            raise ValueError("Context identity must match the profile")
        student_id = self.student_id or (self.profile.student_id if self.profile else None)
        expected = (student_id, self.session_id, self.curriculum)
        for plan, statuses in (
            (self.current_plan, ("draft", "confirmed")),
            (self.previous_plan, ("superseded",)),
        ):
            if plan is not None and (
                plan.student_id != student_id or plan.curriculum != self.curriculum
                or plan.status not in statuses
            ):
                raise ValueError("Plan reference is outside the context or has an invalid status")
        if self.previous_plan is not None and (
            self.current_plan is None
            or self.previous_plan.plan_id != self.current_plan.plan_id
            or self.previous_plan.version >= self.current_plan.version
        ):
            raise ValueError("Previous plan must precede the current version of the same plan")
        scoped = list(self.recent_turns)
        if self.pending_clarification is not None:
            scoped.append(self.pending_clarification)
        for item in scoped:
            if (item.student_id, item.session_id, item.curriculum) != expected or (
                self.turn_index is None or item.turn_index >= self.turn_index
            ):
                raise ValueError("History requires a matching older student, session and curriculum scope")
        if self.effective_state and (
            None in expected or self.state_version is None
            or any(item.scope not in ("long_term", "current_plan") or item.action == "remove"
                   for item in self.effective_state)
        ):
            raise ValueError("Effective state requires a bound scope and version")
        return self


class ErrorDetail(ContractModel):
    code: ErrorCode
    message: Identifier


class CompletedCourseRecord(ContractModel):
    student_id: Identifier
    curriculum: CurriculumKey
    course_code: Identifier
    completion_status: CompletionStatus
    source_type: CompletedSourceType
    confirmed: bool = False
    source_ref: Optional[Identifier] = None

    @model_validator(mode="after")
    def validate_source(self):
        if self.source_type == "VERIFIED" and not (self.confirmed and self.source_ref):
            raise ValueError("Verified course records require confirmed school evidence")
        return self


class SoftScoreSummary(ContractModel):
    """D5 软约束评分明细，区分实际得分项、按中性分计入的无法判断项与未满足偏好。"""

    total_score: float = Field(ge=0)
    item_scores: dict[str, float] = Field(default_factory=dict)
    neutral_scored_items: dict[str, float] = Field(default_factory=dict)
    weights: dict[str, float] = Field(default_factory=dict)
    unknown_items: list[str] = Field(default_factory=list)
    unmet_preferences: list[str] = Field(default_factory=list)
    summary: str
    based_on_simulated_schedule: bool = False


class PlanCandidatePayload(ContractModel):
    """单个候选选课方案。total_credits 仅表示候选课程学分求和，不替代毕业学分核查。"""

    candidate_id: Identifier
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
    soft_score_detail: SoftScoreSummary | None = None
    # 多教学班选择结果：course_code -> offering_id
    selected_offerings: dict[str, str] = Field(default_factory=dict)
    # A/B 方案差异说明（写明 B 相比 A 多了哪些课、少了哪些课）
    diff_summary: str | None = None
    # 未满足的偏好说明，供组员 1 生成解释时引用
    unmet_preferences: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    label: Identifier = "MOCK"
    is_simulated: bool = True


class InfeasibilityPayload(ContractModel):
    """D6 无解判定与原因汇总结果。"""

    status: Literal["UNSAT", "UNKNOWN"]
    truncated: bool = False
    enumerated_count: int = Field(default=0, ge=0)
    summary: str
    failed_check_counts: dict[str, int] = Field(default_factory=dict)
    top_conflict_pairs: list[str] = Field(default_factory=list)
    most_involved_courses: list[str] = Field(default_factory=list)
    is_simulated: bool = True


class RelaxationSuggestionPayload(ContractModel):
    """D6 经重新求解验证的最小放宽建议（ISSUE-06 扩展两步放宽）。"""

    suggestion_id: Identifier
    step_count: Literal[1, 2] = 1
    action_type: Literal[
        "REMOVE_CANDIDATE_COURSE",
        "RELAX_CREDIT_MIN",
        "RELAX_CREDIT_MAX",
        "REMOVE_REQUIRED_COURSE",
        "REMOVE_TWO_CANDIDATE_COURSES",
        "RELAX_CREDIT_AND_REMOVE_COURSE",
    ]
    description: Identifier
    removed_courses_count: int = Field(default=0, ge=0)
    relaxation_magnitude: float = Field(default=0.0, ge=0)
    # 必须重新求解验证且至少产出 1 个有效候选才能输出
    verified_valid_candidate_count: int = Field(ge=1)
    target_courses: list[str] = Field(default_factory=list)
    new_min_credits: float | None = None
    new_max_credits: float | None = None


class ScenarioDiffPayload(ContractModel):
    """情景模拟结果与基准方案的变化对比。"""

    added_courses: list[str] = Field(default_factory=list)
    removed_courses: list[str] = Field(default_factory=list)
    credit_delta: float = 0.0
    hard_constraint_changes: list[str] = Field(default_factory=list)
    score_delta: float | None = None
    summary: str


class PlanningResultPayload(ContractModel):
    request_id: Identifier
    student_id: Identifier
    curriculum: CurriculumKey
    plan_version: Optional[PlanVersion] = None
    is_simulated: bool
    plan_candidates: list[PlanCandidatePayload] = Field(default_factory=list)
    planning_status: Literal["OK", "INSUFFICIENT_CANDIDATES", "UNSAT", "UNKNOWN", "INVALID"]
    truncated: bool = False
    enumerated_count: int = Field(default=0, ge=0)
    infeasibility: Optional[InfeasibilityPayload] = None
    relaxations: list[RelaxationSuggestionPayload] = Field(default_factory=list)
    scenario_diff: Optional[ScenarioDiffPayload] = None
    errors: list[RuleIssue] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_result(self):
        issues = [*self.errors, *(issue for item in self.plan_candidates for issue in item.hard_issues)]
        if any(issue.curriculum != self.curriculum for issue in issues):
            raise ValueError("Planning evidence must carry the full result scope")
        if any(item.is_simulated != self.is_simulated for item in self.plan_candidates):
            raise ValueError("Candidate scope must match the planning result")
        for item in self.plan_candidates:
            count = sum(issue.status == "UNKNOWN" for issue in item.hard_issues)
            if (item.unknown_count != count or item.has_unknown != bool(count)
                    or item.valid == any(issue.status == "FAIL" for issue in item.hard_issues)):
                raise ValueError("Candidate indicators must match rule results")
        if self.planning_status == "UNSAT" and (self.truncated or self.plan_candidates):
            raise ValueError("UNSAT requires exhaustive enumeration with no candidates")
        if self.infeasibility is not None and (
            self.infeasibility.status != self.planning_status
            or self.infeasibility.is_simulated != self.is_simulated
            or (self.infeasibility.truncated and self.planning_status == "UNSAT")
        ):
            raise ValueError("Infeasibility must agree with planning status and scope")
        if self.scenario_diff is not None and not self.is_simulated:
            raise ValueError("Scenario differences require simulation scope")
        if self.plan_version is not None:
            version = self.plan_version
            if (version.student_id != self.student_id or version.curriculum != self.curriculum
                    or (version.status == "simulation") != self.is_simulated):
                raise ValueError("Plan version must match planning scope")
            if version.status == "confirmed" and (
                not self.plan_candidates or any(item.has_unknown or not item.valid
                                                for item in self.plan_candidates)
            ):
                raise ValueError("Confirmation requires candidates with resolved checks")
        return self


class ChatTurnResponse(ContractModel):
    request_id: Identifier
    session_id: Optional[Identifier] = None
    student_id: Optional[Identifier] = None
    status: Literal["mock", "ok", "clarify", "error"]
    curriculum: Optional[CurriculumKey]
    coverage: CoverageStatus
    message: str
    plans: list[str] = Field(default_factory=list)
    issues: list[RuleIssue] = Field(default_factory=list)
    intent: Optional[IntentResult] = None
    state_delta: list[StateDelta] = Field(default_factory=list)
    profile: Optional[StudentProfile] = None
    memory_candidates: list[Memory] = Field(default_factory=list)
    plan: Optional[PlanVersion] = None
    clarification: Optional[Identifier] = None
    error: Optional[ErrorDetail] = None
    source: Literal["mock", "qwen", "system"] = "mock"
    audit: Optional[CreditAuditResult] = None
    planning: Optional[PlanningResultPayload] = None

    @model_validator(mode="after")
    def validate_status(self):
        if self.planning is not None:
            result = self.planning
            if (self.status not in ("ok", "mock") or result.student_id != self.student_id
                    or result.curriculum != self.curriculum or result.request_id != self.request_id
                    or (self.plan is not None and self.plan != result.plan_version)
                    or (self.source == "mock" and not result.is_simulated)
                    or (self.intent is not None and self.intent.intent_type == "SCENARIO_SIMULATION"
                        and not result.is_simulated)):
                raise ValueError("Planning and response scopes must agree")
        if self.intent is not None and self.intent.source != self.source:
            raise ValueError("Response and intent provenance must agree")
        if self.intent is not None and self.intent.request_id not in (None, self.request_id):
            raise ValueError("Response and intent request identifiers must agree")
        if self.source == "qwen" and self.intent is None:
            raise ValueError("Qwen responses require traced intent")
        if self.status == "mock" and self.source != "mock":
            raise ValueError("Legacy mock success requires mock provenance")
        if self.audit is not None and (
            self.audit.curriculum != self.curriculum or self.audit.coverage != self.coverage
        ):
            raise ValueError("Coverage must match the audit and curriculum")
        if self.coverage != "PENDING" and (self.audit is None or self.source == "mock"):
            raise ValueError("Non-pending coverage requires non-Mock audit evidence")
        if any(issue.curriculum is not None and issue.curriculum != self.curriculum for issue in self.issues):
            raise ValueError("Response evidence must match its curriculum")
        if self.profile is not None and (
            self.profile.student_id != self.student_id
            or self.profile.curriculum != self.curriculum
        ):
            raise ValueError("Response and profile scopes must agree")
        if self.plan is not None and (
            self.plan.student_id != self.student_id or self.plan.curriculum != self.curriculum
        ):
            raise ValueError("Response and plan scopes must agree")
        for candidate in self.memory_candidates:
            if (
                candidate.student_id != self.student_id
                or (candidate.curriculum is not None and candidate.curriculum != self.curriculum)
                or candidate.status != "pending"
            ):
                raise ValueError("Memory candidates must be pending and in response scope")
        if self.status in ("mock", "ok"):
            if self.curriculum is None or self.error is not None or self.clarification is not None:
                raise ValueError("Mock success requires a curriculum and no error or clarification")
            if self.intent is not None:
                if self.intent.needs_clarification or self.intent.error_code:
                    raise ValueError("Unresolved intent cannot accompany mock success")
                if (self.intent.business_action is not None or self.intent.intent_type in ACTION_TYPES
                        or self.intent.read_only or self.intent.requires_confirmation) and self.state_delta:
                    raise ValueError("Proposed actions and read-only intents cannot apply state deltas")
                if self.intent.intent_type == "SCENARIO_SIMULATION" and (
                    any(delta.operation != "CLARIFY" for delta in self.state_delta)
                    or (self.plan is not None and self.plan.status != "simulation")
                    or any(candidate.category != "simulation" for candidate in self.memory_candidates)
                ):
                    raise ValueError("Simulation cannot produce official changes")
        elif (
            self.curriculum is not None or self.plan or self.plans or self.issues
            or self.state_delta or self.memory_candidates or self.error is None
            or (self.status == "clarify") != (self.clarification is not None)
            or (self.status == "clarify" and self.error.code not in get_args(ClarificationCode))
            or (self.status == "error" and self.error.code in (
                "CURRICULUM_REQUIRED", "CURRICULUM_AMBIGUOUS", "PROGRAM_TRACK_REQUIRED", "CURRICULUM_NOT_FOUND",
                "INTENT_CLARIFICATION_REQUIRED",
            ))
            or (self.status == "error" and any(
                item is not None for item in (self.student_id, self.profile, self.session_id)
            ))
            or (self.intent and (
                self.status == "error" or not self.intent.needs_clarification
            ))
        ):
            raise ValueError("Unresolved turns require an error and no resolved results")
        return self


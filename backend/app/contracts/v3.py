from datetime import datetime
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator

Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Cohort = Literal[2024, 2025]
Source = Literal["mock", "qwen", "user", "system"]
NO_PROGRAM_TRACK = "none"
CoverageStatus = Literal["VERIFIED", "PARTIAL", "PENDING"]
StateTarget = Annotated[str, StringConstraints(
    pattern=r"^(constraints|preferences)\.[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*$",
)]
ErrorCode = Literal[
    "INVALID_REQUEST", "CURRICULUM_REQUIRED", "CURRICULUM_AMBIGUOUS",
    "CURRICULUM_NOT_FOUND", "CURRICULUM_MISMATCH", "PROGRAM_TRACK_REQUIRED",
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
    rule_id: str
    status: Literal["PASS", "FAIL", "UNKNOWN"]
    message: str


class CreditAuditResult(ContractModel):
    curriculum: CurriculumKey
    rule_issues: list[RuleIssue] = Field(default_factory=list)
    coverage: CoverageStatus
    unknown_reason: Optional[Identifier] = None
    evidence_refs: list[Identifier] = Field(default_factory=list)
    audited_at: Optional[datetime] = None

    @model_validator(mode="after")
    def validate_coverage_consistency(self):
        if self.coverage == "VERIFIED":
            if self.unknown_reason is not None:
                raise ValueError("VERIFIED coverage cannot carry an unknown_reason")
            if not self.rule_issues:
                raise ValueError("VERIFIED audit requires at least one rule issue")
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
        return self


class IntentResult(ContractModel):
    intent_type: Literal[
        "PROFILE_SETUP", "COURSE_QUERY", "CREDIT_AUDIT", "PLAN_CREATE",
        "PLAN_UPDATE", "PREFERENCE_UPDATE", "SCENARIO_SIMULATION", "CLARIFY",
    ]
    entities: dict[str, str] = Field(default_factory=dict)
    constraints: list[str] = Field(default_factory=list)
    state_delta: list[StateDelta] = Field(default_factory=list)
    needs_clarification: bool = False
    clarification_question: Optional[Identifier] = None
    source: Literal["mock", "qwen"]
    prompt_version: Identifier
    error_code: Optional[Identifier] = None

    @model_validator(mode="after")
    def validate_clarification(self):
        if self.needs_clarification != (self.clarification_question is not None):
            raise ValueError("Clarification flag and question must agree")
        if self.intent_type == "CLARIFY" and not self.needs_clarification:
            raise ValueError("CLARIFY requires a question")
        if (
            self.needs_clarification or self.error_code
            or self.intent_type == "SCENARIO_SIMULATION"
        ) and any(delta.operation != "CLARIFY" for delta in self.state_delta):
            raise ValueError("Intent cannot propose a mutation")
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


class ChatContext(ContractModel):
    request_id: Identifier
    session_id: Optional[Identifier] = None
    profile: Optional[StudentProfile] = None
    curriculum: Optional[CurriculumKey] = None

    @model_validator(mode="after")
    def match_profile_scope(self):
        if self.profile is not None and self.curriculum is not None:
            if self.profile.curriculum != self.curriculum:
                raise ValueError("Context curriculum must match the bound profile")
        return self


class ErrorDetail(ContractModel):
    code: ErrorCode
    message: Identifier


class ChatTurnResponse(ContractModel):
    request_id: Identifier
    session_id: Optional[Identifier] = None
    student_id: Optional[Identifier] = None
    status: Literal["mock", "clarify", "error"]
    curriculum: Optional[CurriculumKey]
    coverage: Literal["PENDING"]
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
    source: Literal["mock"] = "mock"

    @model_validator(mode="after")
    def validate_status(self):
        if self.intent is not None and self.intent.source != self.source:
            raise ValueError("Response and intent provenance must agree")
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
        if self.status == "mock":
            if self.curriculum is None or self.error is not None or self.clarification is not None:
                raise ValueError("Mock success requires a curriculum and no error or clarification")
            if self.intent is not None:
                if self.intent.needs_clarification or self.intent.error_code:
                    raise ValueError("Unresolved intent cannot accompany mock success")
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
            or (self.status == "error") != (self.error.code == "INVALID_REQUEST")
            or (self.status == "error" and any(
                item is not None for item in (self.student_id, self.profile, self.session_id)
            ))
            or (self.intent and (
                self.status == "error" or not self.intent.needs_clarification
            ))
        ):
            raise ValueError("Unresolved turns require an error and no resolved results")
        return self


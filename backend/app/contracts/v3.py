from datetime import datetime
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Cohort = Literal[2024, 2025]
Source = Literal["mock", "qwen", "user", "system"]
ErrorCode = Literal[
    "INVALID_REQUEST", "CURRICULUM_REQUIRED", "CURRICULUM_AMBIGUOUS",
    "CURRICULUM_NOT_FOUND", "CURRICULUM_MISMATCH",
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


class StateDelta(ContractModel):
    operation: Literal["ADD", "REMOVE", "UPDATE", "CLARIFY"]
    target: Optional[Identifier] = None
    value: Optional[Union[str, bool, int, float, list, dict]] = None
    expected_version: Optional[int] = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_operation(self):
        if self.operation == "CLARIFY" and (self.target is not None or self.value is not None):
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
        return self


class PlanVersion(ContractModel):
    plan_id: Identifier
    student_id: Identifier
    curriculum: CurriculumKey
    version: int = Field(ge=1)
    status: Literal["draft", "confirmed", "superseded", "simulation"]
    created_at: datetime


class ChatContext(ContractModel):
    request_id: Identifier
    session_id: Optional[Identifier] = None
    profile: Optional[StudentProfile] = None
    curriculum: Optional[CurriculumKey] = None


class ErrorDetail(ContractModel):
    code: ErrorCode
    message: Identifier


class ChatTurnResponse(ContractModel):
    request_id: Identifier
    session_id: Optional[Identifier] = None
    student_id: Optional[Identifier] = None
    status: Literal["mock", "clarify", "error"]
    curriculum: Optional[CurriculumKey]
    coverage: Literal["VERIFIED", "PARTIAL", "PENDING"]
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
        if self.status == "mock":
            if self.curriculum is None or self.error is not None or self.clarification is not None:
                raise ValueError("Mock success requires a curriculum and no error or clarification")
        elif (
            self.curriculum is not None or self.plan or self.plans or self.issues
            or self.state_delta or self.memory_candidates or self.error is None
            or (self.status == "clarify") != (self.clarification is not None)
        ):
            raise ValueError("Unresolved turns require an error and no resolved results")
        return self


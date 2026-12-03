from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class CurriculumKey(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort: Literal[2024, 2025]
    major_code: str = Field(min_length=1)
    program_track: str = Field(min_length=1)
    curriculum_id: str = Field(min_length=1)
    curriculum_version: str = Field(min_length=1)


class ChatTurnRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    curriculum: Optional[CurriculumKey] = None


class RuleIssue(BaseModel):
    rule_id: str
    status: Literal["PASS", "FAIL", "UNKNOWN"]
    message: str


class ChatTurnResponse(BaseModel):
    status: Literal["mock", "clarify"]
    curriculum: Optional[CurriculumKey]
    coverage: Literal["VERIFIED", "PARTIAL", "PENDING"]
    message: str
    plans: list[str] = Field(default_factory=list)
    issues: list[RuleIssue] = Field(default_factory=list)


"""Versioned input for curriculum staging. Evidence does not activate rules."""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from typing_extensions import Annotated

from ..contracts.v3 import CoverageStatus, CurriculumKey

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Source(Record):
    file: Text
    sha256: Digest
    pages: int = Field(gt=0)


class Evidence(Record):
    file: Text
    page: int = Field(gt=0)
    excerpt: Text
    source_id: Text | None = None
    txt_file: Text | None = None
    txt_line: int | None = Field(default=None, gt=0)
    extraction: Literal["extracted", "manual"]
    verification: Literal["pending", "verified"]


class Course(Record):
    code: Text
    name: Text
    credits: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    category: Optional[Text] = None
    hours: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    course_note: str | None = None
    suggested_term: Optional[int] = Field(default=None, gt=0)
    evidence: Evidence


class Requirement(Record):
    rule_id: Text
    description: Text
    evidence: Evidence


class Prerequisite(Record):
    rule_id: Text
    curriculum: CurriculumKey
    course_code: Text
    course_name: Text | None = None
    prereq_status: Literal["HAS_PREREQ", "EXPLICIT_NONE", "UNMENTIONED"] | None = None
    required_courses: list[Text] | None
    evidence_state: CoverageStatus
    evidence: Evidence | None

    @model_validator(mode="after")
    def validate_evidence(self):
        if self.prereq_status == "UNMENTIONED":
            if self.required_courses is not None or self.evidence_state != "PENDING" or self.evidence is not None:
                raise ValueError("UNMENTIONED requires null references and PENDING without evidence")
            return self
        if self.required_courses is None or self.evidence is None:
            raise ValueError("A stated prerequisite requires a reference array and evidence")
        if self.prereq_status == "HAS_PREREQ" and not self.required_courses:
            raise ValueError("HAS_PREREQ requires a nonempty array")
        if self.prereq_status == "EXPLICIT_NONE" and (self.required_courses or self.evidence_state != "VERIFIED"):
            raise ValueError("EXPLICIT_NONE requires an empty array and verified evidence")
        if (self.evidence_state == "VERIFIED") != (self.evidence.verification == "verified"):
            raise ValueError("Prerequisite evidence status must match source verification")
        if (self.course_code in self.required_courses
                or len(set(self.required_courses)) != len(self.required_courses)):
            raise ValueError("Prerequisite references must be distinct other courses")
        return self


class Curriculum(Record):
    key: CurriculumKey
    major_name: Text
    track_name: Optional[Text] = None
    evidence: Evidence
    coverage: Literal["PENDING", "PARTIAL"]
    courses: list[Course]
    rules: list[Requirement]
    prerequisites: list[Prerequisite] = Field(default_factory=list)
    gaps: list[Text] = Field(min_length=1)


class ImportBundle(Record):
    schema_version: Literal[1, 2]
    kind: Literal["official", "synthetic"]
    sources: list[Source]
    curricula: list[Curriculum] = Field(min_length=1)

    @model_validator(mode="after")
    def check_protocol(self):
        for curriculum in self.curricula:
            names = {course.code: course.name for course in curriculum.courses}
            for rule in curriculum.prerequisites:
                if self.schema_version == 1:
                    if rule.prereq_status is not None or rule.course_name is not None:
                        raise ValueError("Explicit prerequisite state and display name require version 2")
                elif (rule.prereq_status is None or rule.course_name is None
                      or rule.course_name != names.get(rule.course_code)):
                    raise ValueError("Version 2 requires explicit status and the catalog display name")
        return self

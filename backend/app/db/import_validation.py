"""Versioned input for curriculum staging. Evidence does not activate rules."""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing_extensions import Annotated

from ..contracts.v3 import CurriculumKey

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
    extraction: Literal["extracted", "manual"]
    verification: Literal["pending", "verified"]


class Course(Record):
    code: Text
    name: Text
    credits: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    category: Optional[Text] = None
    suggested_term: Optional[int] = Field(default=None, gt=0)
    evidence: Evidence


class Requirement(Record):
    rule_id: Text
    description: Text
    evidence: Evidence


class Curriculum(Record):
    key: CurriculumKey
    major_name: Text
    track_name: Optional[Text] = None
    evidence: Evidence
    coverage: Literal["PENDING", "PARTIAL"]
    courses: list[Course]
    rules: list[Requirement]
    gaps: list[Text] = Field(min_length=1)


class ImportBundle(Record):
    schema_version: Literal[1]
    kind: Literal["official", "synthetic"]
    sources: list[Source]
    curricula: list[Curriculum] = Field(min_length=1)

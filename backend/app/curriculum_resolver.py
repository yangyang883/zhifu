from dataclasses import dataclass
from typing import Literal, Optional, Sequence, Union

from .contracts.v3 import CurriculumKey, CurriculumSelector, ErrorCode, NO_PROGRAM_TRACK
from .db.repository import CurriculumRepository, StudentRepository


def resolve_curriculum(
    selector: Optional[Union[CurriculumKey, CurriculumSelector]],
    catalog: Sequence[CurriculumKey],
) -> tuple[Optional[CurriculumKey], Optional[ErrorCode]]:
    criteria = selector.model_dump(exclude_none=True) if selector else {}
    if not criteria:
        return None, "CURRICULUM_REQUIRED"
    candidates = [
        item for item in catalog
        if all(getattr(item, field) == value for field, value in criteria.items())
    ]
    if len(candidates) == 1:
        candidate = candidates[0]
        if (
            candidate.program_track != NO_PROGRAM_TRACK
            and "program_track" not in criteria
            and ("major_code" in criteria or "program_track" in selector.model_fields_set)
        ):
            return None, "PROGRAM_TRACK_REQUIRED"
        return candidate, None
    if candidates:
        return None, "CURRICULUM_AMBIGUOUS"
    if "curriculum_id" in criteria and any(
        item.curriculum_id == criteria["curriculum_id"] for item in catalog
    ):
        return None, "CURRICULUM_MISMATCH"
    return None, "CURRICULUM_NOT_FOUND"


@dataclass(frozen=True)
class CurriculumResolution:
    status: Literal["MATCHED", "CLARIFY", "REJECTED"]
    curriculum: Optional[CurriculumKey] = None
    code: Optional[ErrorCode] = None
    simulated: Optional[bool] = None
    coverage: Literal["PENDING"] = "PENDING"


@dataclass(frozen=True)
class SwitchAssessment:
    target: CurriculumResolution
    current_valid: bool
    requires_confirmation: bool
    old_facts: Literal["UNKNOWN", "SAME_SCOPE"]
    old_audit_applicable: bool
    old_plan_applicable: bool


def key_from_row(row):
    return CurriculumKey.model_validate({name: row[name] for name in CurriculumKey.model_fields})


class CurriculumResolver:
    def __init__(self, connection):
        self.catalog = CurriculumRepository(connection)
        self.students = StudentRepository(connection)

    def resolve(self, student_id: str, selector: CurriculumSelector) -> CurriculumResolution:
        student = self.students.get(student_id)
        if student is None:
            return CurriculumResolution("REJECTED", code="CURRICULUM_NOT_FOUND")
        if selector.cohort is not None and selector.cohort != student["cohort"]:
            return CurriculumResolution("REJECTED", code="CURRICULUM_MISMATCH")
        if selector.major_code is None and selector.curriculum_id is None:
            return CurriculumResolution("CLARIFY", code="CURRICULUM_REQUIRED")
        scoped = selector.model_copy(update={"cohort": student["cohort"]})
        rows = self.catalog.catalog(student["cohort"], selector.curriculum_id)
        key, code = resolve_curriculum(scoped, [key_from_row(row) for row in rows])
        if key is None:
            clarify = code in ("CURRICULUM_REQUIRED", "CURRICULUM_AMBIGUOUS", "PROGRAM_TRACK_REQUIRED")
            return CurriculumResolution("CLARIFY" if clarify else "REJECTED", code=code)
        if key.program_track != NO_PROGRAM_TRACK and selector.program_track is None:
            return CurriculumResolution("CLARIFY", code="PROGRAM_TRACK_REQUIRED")
        row = self.catalog.find(key)
        return CurriculumResolution("MATCHED", key, simulated=bool(row["simulated"]))

    def assess_switch(self, student_id: str, selector: CurriculumSelector) -> SwitchAssessment:
        target = self.resolve(student_id, selector)
        student = self.students.get(student_id)
        current_valid = False
        same = False
        if student is not None and student["curriculum_fk"] is not None:
            current_valid = any(
                row["id"] == student["curriculum_fk"] for row in self.catalog.catalog(student["cohort"])
            )
            if current_valid and target.curriculum is not None:
                same = self.catalog.find(target.curriculum)["id"] == student["curriculum_fk"]
        return SwitchAssessment(target, current_valid, target.status == "MATCHED" and not same,
                                "SAME_SCOPE" if same else "UNKNOWN", same, same)

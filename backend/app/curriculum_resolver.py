from typing import Optional, Sequence, Union

from .contracts.v3 import CurriculumKey, CurriculumSelector, ErrorCode, NO_PROGRAM_TRACK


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

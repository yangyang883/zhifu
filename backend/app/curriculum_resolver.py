from typing import Optional, Sequence, Union

from .contracts.v3 import CurriculumKey, CurriculumSelector, ErrorCode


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
        return candidates[0], None
    if candidates:
        return None, "CURRICULUM_AMBIGUOUS"
    if "curriculum_id" in criteria and any(
        item.curriculum_id == criteria["curriculum_id"] for item in catalog
    ):
        return None, "CURRICULUM_MISMATCH"
    return None, "CURRICULUM_NOT_FOUND"

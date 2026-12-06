"""Summarize credits already recognized by the applicable curriculum policy."""

from decimal import Decimal

from .db.connection import ScopeError


def recognized_credit_totals(records, *, student_id, curriculum, recognized_credits):
    """Credits are keyed by recognized course code after equivalence and overlap checks."""
    passed = set()
    in_progress = set()
    for record in records:
        if record.student_id != student_id or record.curriculum != curriculum:
            raise ScopeError("Course record does not belong to the audit scope")
        if record.source_type != "VERIFIED" or not record.confirmed:
            continue
        if record.completion_status == "PASSED":
            passed.add(record.course_code)
        elif record.completion_status == "IN_PROGRESS":
            in_progress.add(record.course_code)

    def credits(codes):
        return sum((Decimal(str(recognized_credits[code]))
                    for code in codes & recognized_credits.keys()), Decimal(0))

    return credits(passed), credits(in_progress - passed)

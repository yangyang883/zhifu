"""Internal intent-v1 handoff. The public Mock HTTP envelope stays unchanged."""

from dataclasses import dataclass
from typing import Literal, Optional

from ai.intent_schema import IntentOperation, IntentResult, IntentStatus

from .contracts.v3 import ChatContext, CurriculumKey


@dataclass(frozen=True)
class IntentHandoff:
    intent: IntentResult
    disposition: Literal["clarify", "reject", "proposal", "read_only", "simulation"]
    curriculum: Optional[CurriculumKey] = None
    reason: Optional[str] = None


def classify_intent(intent: IntentResult, context: ChatContext, *, candidate_only=False) -> IntentHandoff:
    """Keep typed input intact and use only the server context to establish scope."""
    if intent.request_id != context.request_id:
        return IntentHandoff(intent, "reject", reason="REQUEST_MISMATCH")
    if intent.status is IntentStatus.ERROR:
        return IntentHandoff(intent, "reject", reason=intent.error_code)
    if intent.status is IntentStatus.NEEDS_CLARIFICATION:
        assert intent.clarification is not None
        return IntentHandoff(intent, "clarify", reason=intent.clarification.question)
    if intent.operation is IntentOperation.SWITCH_CURRICULUM:
        return IntentHandoff(intent, "clarify", reason="请核实新培养方案后确认切换。")

    curriculum = context.curriculum
    if curriculum is None:
        return IntentHandoff(intent, "clarify", reason="请先确认适用的培养方案。")
    if intent.curriculum is not None and intent.curriculum != curriculum:
        return IntentHandoff(intent, "reject", reason="CURRICULUM_MISMATCH")
    if intent.identity is not None:
        key_fields = curriculum.model_dump()
        if any(value is not None and value != key_fields[field]
               for field, value in intent.identity.model_dump().items() if field in key_fields):
            return IntentHandoff(intent, "reject", reason="CURRICULUM_MISMATCH")
        if intent.identity.major_name is not None and intent.identity.major_code is None:
            return IntentHandoff(intent, "clarify", reason="请核实专业名称对应的培养方案。")
    if intent.identity_candidates:
        return IntentHandoff(intent, "clarify", reason="请确认候选身份。")
    if intent.operation is IntentOperation.SIMULATE_CHANGE:
        return IntentHandoff(intent, "simulation", curriculum)
    if intent.read_only or intent.operation is IntentOperation.QUERY_CREDITS:
        return IntentHandoff(intent, "read_only", curriculum)
    if (intent.requires_confirmation and not candidate_only) or intent.operation in (
        IntentOperation.CONFIRM_PLAN, IntentOperation.ROLLBACK_PLAN,
        IntentOperation.CONFIRM_MEMORY, IntentOperation.DELETE_MEMORY,
    ):
        return IntentHandoff(intent, "clarify", reason="请先确认操作目标及其当前版本。")
    return IntentHandoff(intent, "proposal", curriculum)

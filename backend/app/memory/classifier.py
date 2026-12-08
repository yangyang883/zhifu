import json
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Optional
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field

from ai.intent_schema import IntentResult, Scope
from ai.memory_keys import memory_proposal_for, proposal_content

from ..contracts.v3 import ChatContext, ContractModel, Identifier, Memory
from ..intent_boundary import classify_intent


class AcademicFacts(ContractModel):
    """Explicit user assertions supplied by the caller. A course query is not a fact."""

    completed_course: Optional[Identifier] = None
    earned_credits: Optional[int] = Field(default=None, strict=True, ge=0)


@dataclass(frozen=True)
class Candidate:
    memory: Memory
    session_id: str
    reason: str
    simulated: bool


@dataclass(frozen=True)
class Classification:
    status: Literal["CLASSIFIED", "CLARIFY", "REJECTED"]
    candidates: tuple[Candidate, ...] = ()
    reason: Optional[str] = None
    source_intent: Optional[IntentResult] = None

    @property
    def turn_constraints(self):
        return tuple(item for item in self.candidates if item.memory.category == "current_plan")


def classify_memory(intent: IntentResult, context: ChatContext, created_at: datetime,
                    *, facts: Optional[AcademicFacts] = None) -> Classification:
    handoff = classify_intent(intent, context, candidate_only=True)
    if handoff.disposition == "reject":
        return Classification("REJECTED", reason=handoff.reason)
    if handoff.disposition == "clarify":
        return Classification("CLARIFY", reason=handoff.reason)
    if context.profile is None or context.session_id is None or context.curriculum is None:
        return Classification("CLARIFY", reason="STUDENT_SESSION_AND_CURRICULUM_REQUIRED")
    student_id = context.profile.student_id
    session_id = context.session_id

    def candidate(category, payload, reason, *, simulated=False):
        content = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        identity = json.dumps([student_id, session_id, intent.request_id, category, content])
        memory = Memory(
            memory_id=str(uuid5(NAMESPACE_URL, identity)), student_id=student_id,
            category=category, content=content, status="pending",
            source="user" if category == "fact" else intent.source, created_at=created_at,
            curriculum=None if category == "long_term" and payload.get("key") != "preferred_course_groups"
            else context.curriculum,
        )
        return Candidate(memory, session_id, reason, simulated or intent.source == "mock")

    if handoff.disposition == "simulation":
        payload = {"intent": intent.model_dump(mode="json"),
                   "facts": facts.model_dump(exclude_none=True) if facts else None}
        return Classification("CLASSIFIED", (candidate(
            "simulation", payload, "SIMULATION_ONLY", simulated=True,
        ),), source_intent=intent)

    if any(item.resolution != "resolved" or not item.course_code for item in intent.course_references):
        return Classification("CLARIFY", reason="COURSE_REFERENCE_UNRESOLVED")
    if facts is not None and not facts.model_dump(exclude_none=True):
        return Classification("CLARIFY", reason="ACADEMIC_FACT_DETAILS_REQUIRED")
    if handoff.disposition == "read_only" and (intent.constraints or intent.goal or intent.memory):
        return Classification("CLARIFY", reason="READ_ONLY_INTENT_HAS_CHANGES")

    results = []
    constraints = {}
    if handoff.disposition == "proposal":
        for delta in intent.constraints:
            if ("scope" not in delta.model_fields_set
                    or delta.scope not in (Scope.LONG_TERM, Scope.CURRENT_PLAN)):
                return Classification("CLARIFY", reason="EXPLICIT_FACT_OR_CONSTRAINT_SCOPE_REQUIRED")
            if delta.action == "remove" and delta.scope is Scope.LONG_TERM:
                return Classification("CLARIFY", reason="LONG_TERM_REMOVAL_REQUIRES_LIFECYCLE_FLOW")
            marker = (delta.scope, delta.key)
            if marker in constraints:
                previous = constraints[marker]
                if (previous.action, previous.params) != (delta.action, delta.params):
                    return Classification("CLARIFY", reason="CONFLICTING_CONSTRAINT")
                continue
            constraints[marker] = delta
            category = delta.scope.value
            reason = "EXPLICIT_LONG_TERM_PENDING" if category == "long_term" else "CURRENT_TURN_ONLY"
            results.append(candidate(category, delta.model_dump(mode="json"), reason))
        if intent.goal is not None:
            if intent.goal.horizon in ("this_year", "until_graduation"):
                return Classification("CLARIFY", reason="GOAL_OUTSIDE_CURRENT_PLAN")
            results.append(candidate("current_plan", {"goal": intent.goal.model_dump()},
                                     "CURRENT_PLAN_GOAL"))
        represented = [
            memory_proposal_for(delta.key, delta.params)
            for (scope, _), delta in constraints.items() if scope is Scope.LONG_TERM
        ]
        if intent.memory is not None and not any(
            proposal is not None and proposal_content(proposal) == proposal_content(intent.memory)
            for proposal in represented
        ):
            results.append(candidate("long_term", intent.memory.model_dump(mode="json"),
                                     "EXPLICIT_LONG_TERM_PENDING"))
    if facts is not None:
        results.append(candidate("fact", facts.model_dump(exclude_none=True), "SELF_REPORTED_UNVERIFIED"))
    return Classification("CLASSIFIED", tuple(results), source_intent=intent)

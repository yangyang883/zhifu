"""Server-only context construction and read-only plan proposal validation."""

from .contracts.v3 import (
    ChatContext, CurriculumKey, IntentConstraint, PendingClarification, RecentTurn, StudentProfile,
)
from .conversation import ConversationRepository
from .memory.service import MemoryService
from .memory.preferences import preference
from .db.connection import ConflictError, PersistenceError, ScopeError
from .db.repository import PlanRepository, SessionRepository, StudentRepository


class ChatContextBuilder:
    def __init__(self, db):
        self.db = db

    def build(self, *, trusted_student_id, session_id, request_id,
              recent_turns=(), pending_clarification=None, turn_index=None):
        """History must come from a server-owned turn store."""
        session = SessionRepository(self.db).get(trusted_student_id, session_id)
        student = StudentRepository(self.db).get(trusted_student_id)
        if student is None or session is None or session["curriculum_fk"] != student["curriculum_fk"]:
            raise ScopeError("Session is unavailable or its curriculum binding changed")

        curriculum = current = previous = None
        if student["curriculum_fk"] is not None:
            row = self.db.execute("""SELECT cohort, major_code, program_track, curriculum_id,
                curriculum_version FROM curricula WHERE id = ?""", (student["curriculum_fk"],)).fetchone()
            curriculum = CurriculumKey.model_validate(dict(row))
            current, previous = PlanRepository(self.db).references(trusted_student_id, session_id, curriculum)

        profile = StudentProfile(
            student_id=trusted_student_id, cohort=student["cohort"], major_code=student["major_code"],
            program_track=student["program_track"], curriculum=curriculum,
        )
        enabled = self.db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='chat_turn_state' AND type='table'"
        ).fetchone()
        effective_state = []
        if enabled:
            revision, state, history, pending = ConversationRepository(self.db).get(
                trusted_student_id, session_id, student["curriculum_fk"],
            )
            scope = dict(student_id=trusted_student_id, session_id=session_id, curriculum=curriculum)
            if turn_index is None and not recent_turns and pending_clarification is None:
                turn_index = revision
                recent_turns = [RecentTurn(**scope, **item) for item in history]
                if pending and pending["state_version"] == student["state_version"]:
                    pending_clarification = PendingClarification(
                        **scope, turn_index=revision - 1, field=pending["field"], question=pending["question"],
                    )
            if curriculum is not None:
                effective_state = [IntentConstraint(key=key, action="add", scope="current_plan",
                                                    params={"value": value}) for key, value in state.items()]
        context = ChatContext(
            request_id=request_id, student_id=trusted_student_id, session_id=session_id,
            profile=profile, curriculum=curriculum, state_version=student["state_version"],
            current_plan=current, previous_plan=previous, recent_turns=recent_turns,
            pending_clarification=pending_clarification, turn_index=turn_index,
            effective_state=effective_state,
        )

        if curriculum is None:
            return context
        active = {}
        for memory in MemoryService(self.db).effective_preferences(context):
            normalized = preference(memory.content)
            if normalized is None:
                continue
            key, params = normalized
            priority = (memory.curriculum is not None, memory.created_at, memory.memory_id)
            if key not in active or priority > active[key][0]:
                active[key] = (priority, IntentConstraint(key=key, action="add",
                                                         scope="long_term", params=params))
        for item in effective_state:
            active.pop(item.key.removeprefix("constraints."), None)
        return context.model_copy(update={
            "effective_state": [item for _, item in active.values()] + effective_state,
        })

    def validate_plan_proposal(self, action, *, trusted_student_id, session_id, expected_state_version):
        """Read again inside the caller's transaction before any future authorized write."""
        if not self.db.in_transaction:
            raise PersistenceError("Plan validation requires the caller transaction")
        context = self.build(trusted_student_id=trusted_student_id, session_id=session_id,
                             request_id="validate-plan-proposal")
        if context.state_version != expected_state_version:
            raise ConflictError("Student state version changed")
        if action.action == "CONFIRM_PLAN":
            target = context.current_plan
            if target is not None and target.status != "draft":
                target = None
        elif action.action == "ROLLBACK_PLAN":
            target = context.previous_plan
            if context.current_plan is None or context.current_plan.status != "confirmed":
                target = None
        else:
            raise ScopeError("Expected a plan proposal")
        if target is None or (action.target_id, action.target_version, action.curriculum) != (
            target.plan_id, target.version, target.curriculum
        ):
            raise ScopeError("Plan proposal target is unavailable, stale or outside scope")
        return target

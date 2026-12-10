"""Persist server-issued candidates and enforce the formal plan eligibility gate."""
from datetime import datetime, timezone

from .contracts.v3 import PlanCandidatePayload, PlanVersion
from .db.connection import ConflictError, ScopeError
from .db.migration_runner import apply_migration
from .db.repository import PlanRepository


class PlanIneligible(ScopeError):
    """A scoped candidate failed a formal confirmation requirement."""


def migrate_candidates(db):
    apply_migration(db, 6, "planner_candidates", """
        CREATE TABLE official_catalog_bindings (
            curriculum_fk INTEGER PRIMARY KEY REFERENCES curricula(id)
        );
        CREATE TABLE planner_candidates (
            student_id TEXT NOT NULL, session_id TEXT NOT NULL, curriculum_fk INTEGER NOT NULL,
            candidate_id TEXT PRIMARY KEY, state_version INTEGER NOT NULL, payload TEXT NOT NULL,
            FOREIGN KEY (student_id, session_id, curriculum_fk)
              REFERENCES chat_sessions(student_id, session_id, curriculum_fk)
        );
    """)


def candidates_enabled(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name='planner_candidates'").fetchone() is not None


def store_candidates(db, context, key_id, planning, state_version):
    for candidate in planning.plan_candidates:
        db.execute("INSERT INTO planner_candidates VALUES (?, ?, ?, ?, ?, ?)",
                   (context.student_id, context.session_id, key_id, candidate.candidate_id,
                    state_version, candidate.model_dump_json()))


def create_draft_plan(db, context, key_id, planning):
    """Persist a draft PlanVersion for the top eligible candidate, if any.

    Must run inside the caller's transaction. Returns the created PlanVersion or None.
    The draft's plan_id equals the candidate's candidate_id so that a later
    CONFIRM_PLAN can resolve its target back to the persisted candidate via
    check_confirmation; version is the next integer for that (student, plan_id).
    """
    eligible = None
    for candidate in planning.plan_candidates:
        try:
            require_eligible(candidate)
        except PlanIneligible:
            continue
        eligible = candidate
        break
    if eligible is None:
        return None
    row = db.execute("""SELECT COALESCE(MAX(version), 0) AS v FROM plan_versions
                        WHERE student_id=? AND plan_id=?""",
                     (context.student_id, eligible.candidate_id)).fetchone()
    version = (row["v"] if row else 0) + 1
    plan = PlanVersion(plan_id=eligible.candidate_id, student_id=context.student_id,
                       curriculum=context.curriculum, version=version, status="draft",
                       created_at=datetime.now(timezone.utc))
    PlanRepository(db).add(context.student_id, context.session_id, plan, simulated=False)
    return plan


def check_confirmation(db, context, key_id, action):
    if not candidates_enabled(db) or action.curriculum != context.curriculum or action.target_version != 1:
        raise ScopeError("Plan proposal target is unavailable")
    row = db.execute("""SELECT state_version, payload FROM planner_candidates
                        WHERE student_id=? AND session_id=? AND curriculum_fk=? AND candidate_id=?""",
                     (context.student_id, context.session_id, key_id, action.target_id)).fetchone()
    if row is None:
        raise ScopeError("Plan proposal target is unavailable")
    if row["state_version"] != context.state_version:
        raise ConflictError("Planner candidate version changed")
    candidate = PlanCandidatePayload.model_validate_json(row["payload"])
    require_eligible(candidate)
    return candidate


def require_eligible(candidate):
    if candidate.is_simulated:
        raise PlanIneligible("模拟候选不能转为正式规划。")
    required = {"COURSE_EXISTS", "ALREADY_COMPLETED", "PREREQUISITE_MET", "TIME_CONFLICT"}
    if not candidate.valid or candidate.has_unknown or not required <= {issue.code for issue in candidate.hard_issues} or any(
        issue.status != "PASS" for issue in candidate.hard_issues
    ):
        raise PlanIneligible("必要硬约束尚未全部核验通过。")
    return candidate

"""Two-step RC4 business actions over server-owned snapshots."""
from datetime import datetime, timezone
from time import time
from uuid import uuid4

from .catalog_activation import catalog_binding_status
from .contracts.v3 import BusinessAction, ChatTurnResponse, PlanCandidatePayload, PlanVersion
from .db.connection import ConflictError, PersistenceError, ScopeError
from .db.migration_runner import apply_migration
from .db.repository import CourseRecordRepository, CurriculumRepository, PlanRepository, SessionRepository, StudentRepository
from .plan_candidates import check_confirmation, require_eligible

OPERATIONS = {"CONFIRM_PLAN", "ROLLBACK_PLAN", "SWITCH_CURRICULUM"}


def migrate_formal_actions(db):
    apply_migration(db, 9, "formal_actions", """
        CREATE TABLE formal_action_receipts (
            token TEXT PRIMARY KEY, student_id TEXT NOT NULL, session_id TEXT NOT NULL,
            payload TEXT NOT NULL,
            FOREIGN KEY (student_id, session_id) REFERENCES chat_sessions(student_id, session_id)
        );
        CREATE TABLE formal_plan_snapshots (
            student_id TEXT NOT NULL, plan_id TEXT NOT NULL, version INTEGER NOT NULL,
            payload TEXT NOT NULL, origin_candidate TEXT NOT NULL,
            PRIMARY KEY (student_id, plan_id, version),
            FOREIGN KEY (student_id, plan_id, version) REFERENCES plan_versions(student_id, plan_id, version)
        );
        CREATE UNIQUE INDEX formal_plan_candidate_once ON formal_plan_snapshots(student_id, origin_candidate)
            WHERE version = 1;
    """)


class FormalActions:
    def __init__(self, db):
        self.db = db

    def enabled(self):
        return self.db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='formal_action_receipts'").fetchone() is not None

    def receipt(self, student, session, token):
        if not token or not self.enabled():
            return None
        row = self.db.execute("""SELECT payload FROM formal_action_receipts
              WHERE student_id=? AND session_id=? AND token=?""", (student, session, token)).fetchone()
        return ChatTurnResponse.model_validate_json(row["payload"]) if row else None

    def current_confirmed(self, context, key_id):
        row = self.db.execute("""SELECT plan_id, version, status, created_at FROM plan_versions
            WHERE student_id=? AND curriculum_fk=? AND status='confirmed' AND simulated=0
            ORDER BY created_at DESC, version DESC LIMIT 1""", (context.student_id, key_id)).fetchone()
        return PlanVersion(student_id=context.student_id, curriculum=context.curriculum, **dict(row)) if row else None

    def target(self, context, key_id, action):
        if action.action == "SWITCH_CURRICULUM":
            key = action.curriculum
            row = CurriculumRepository(self.db).find(key)
            if (row is None or key == context.curriculum or key.cohort != context.profile.cohort
                    or catalog_binding_status(self.db, key, row["id"]) is not True):
                raise ScopeError("目标培养方案未获正式激活，或超出学生当前年级范围。")
            return None
        if action.action == "CONFIRM_PLAN":
            candidate = check_confirmation(self.db, context, key_id, action)
            if catalog_binding_status(self.db, context.curriculum, key_id) is not True:
                raise ScopeError("当前培养方案还未获正式激活。")
            if self.db.execute("""SELECT 1 FROM formal_plan_snapshots WHERE student_id=?
                AND origin_candidate=? AND version=1""", (context.student_id, candidate.candidate_id)).fetchone():
                raise ScopeError("该候选已生成正式规划。")
            return candidate
        if action.action != "ROLLBACK_PLAN" or action.curriculum != context.curriculum:
            raise ScopeError("正式操作超出作用域。")
        repo = PlanRepository(self.db)
        version = repo.get(context.student_id, context.curriculum, action.target_id, action.target_version)
        current = self.current_confirmed(context, key_id)
        if (version is None or version["simulated"] or version["status"] != "superseded"
                or current is None or current.status != "confirmed" or current.plan_id != action.target_id):
            raise ScopeError("目标历史版本不属于当前正式规划。")
        row = self.db.execute("""SELECT payload FROM formal_plan_snapshots
              WHERE student_id=? AND plan_id=? AND version=?""",
              (context.student_id, action.target_id, action.target_version)).fetchone()
        if row is None:
            raise ScopeError("目标历史规划缺少可恢复快照。")
        candidate = PlanCandidatePayload.model_validate_json(row["payload"])
        require_eligible(candidate)
        bounds = next((item.params["value"] for item in context.effective_state
                       if item.key == "constraints.credit_bounds"), {})
        if not bounds.get("min_credits", 0) <= candidate.total_credits <= bounds.get("max_credits", float("inf")):
            raise ScopeError("历史规划与当前硬性学分约束冲突。")
        records = CourseRecordRepository(self.db).completed(context.student_id, context.curriculum)
        if any(row.course_code in candidate.course_codes and row.completion_status == "PASSED" for row in records):
            raise ScopeError("历史规划含当前已通过或自报通过、需重新核验的课程。")
        return candidate

    def propose(self, context, key_id, action):
        if action.action not in OPERATIONS or not self.enabled():
            raise ScopeError("正式操作暂不可用。")
        self.target(context, key_id, action)
        return {"token": uuid4().hex, "operation": action.action, "state_version": context.state_version,
                "action": action.model_dump(mode="json"), "expires_at": time() + 900,
                "field": "formal_confirmation", "question": "请授权本次正式业务操作。"}

    def execute(self, context, key_id, proposal, token):
        if not self.db.in_transaction:
            raise PersistenceError("Formal execution requires a transaction")
        if (not proposal or proposal.get("token") != token or proposal["state_version"] != context.state_version
                or proposal["expires_at"] <= time() or proposal.get("operation") not in OPERATIONS):
            raise ScopeError("需要有效的本轮用户授权。")
        action = BusinessAction.model_validate(proposal["action"])
        candidate = self.target(context, key_id, action)
        student, session, key = context.student_id, context.session_id, context.curriculum
        plan = None
        if action.action == "SWITCH_CURRICULUM":
            key = action.curriculum
            StudentRepository(self.db).bind(student, key, context.state_version)
            session = uuid4().hex
            SessionRepository(self.db).add(student, session)
            note = "已切换培养方案。原会话、规划和修读记录保留在原方案下。"
        else:
            current = self.current_confirmed(context, key_id)
            if current and current.status == "confirmed":
                changed = self.db.execute("""UPDATE plan_versions SET status='superseded'
                    WHERE student_id=? AND curriculum_fk=? AND plan_id=? AND version=? AND status='confirmed'""",
                    (student, key_id, current.plan_id, current.version))
                if changed.rowcount != 1:
                    raise ConflictError("Current plan changed")
            draft = None
            if action.action == "CONFIRM_PLAN":
                draft = PlanRepository(self.db).get(student, key, action.target_id, action.target_version)
                if draft and (draft["status"] != "draft" or draft["simulated"] or draft["session_id"] != session):
                    raise ScopeError("持久化草稿不在当前会话或已过期。")
            plan_id = current.plan_id if current else draft["plan_id"] if draft else uuid4().hex
            version = current.version + 1 if current else 1
            plan = PlanVersion(plan_id=plan_id, student_id=student, curriculum=key,
                               version=version, status="confirmed", created_at=datetime.now(timezone.utc))
            if draft:
                promote = draft["plan_id"] == plan_id and draft["version"] == version
                self.db.execute("""UPDATE plan_versions SET status=?, created_at=? WHERE student_id=?
                    AND plan_id=? AND version=? AND status='draft'""",
                    ("confirmed" if promote else "superseded", plan.created_at.isoformat(),
                     student, draft["plan_id"], draft["version"]))
            if not draft or not promote:
                PlanRepository(self.db).add(student, session, plan, simulated=False)
            self.db.execute("INSERT INTO formal_plan_snapshots VALUES (?, ?, ?, ?, ?)",
                            (student, plan_id, version, candidate.model_dump_json(), candidate.candidate_id))
            changed = self.db.execute("UPDATE students SET state_version=state_version+1 WHERE student_id=? AND state_version=?",
                                      (student, context.state_version))
            if changed.rowcount != 1:
                raise ConflictError("Student version changed")
            note = (f"已根据历史第 {action.target_version} 版恢复规划，新版本为第 {version} 版。"
                    if action.action == "ROLLBACK_PLAN" else f"第 {version} 版正式规划已确认。")
        response = ChatTurnResponse(request_id=context.request_id, source="system", status="ok",
                                    coverage="PENDING", curriculum=key, student_id=student,
                                    session_id=session, plan=plan, message=note)
        self.db.execute("INSERT INTO formal_action_receipts VALUES (?, ?, ?, ?)",
                        (token, student, context.session_id, response.model_dump_json()))
        return response

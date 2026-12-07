"""Server-issued memory authorizations and transactional lifecycle updates."""
from datetime import datetime, timezone
from time import time
from uuid import uuid4

from ..db.connection import ConflictError, PersistenceError, ScopeError
from .preferences import preference

ACTIONS = {"CONFIRM_MEMORY", "DELETE_MEMORY"}


class MemoryLifecycle:
    def __init__(self, db):
        self.db = db

    def enabled(self):
        return self.db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='memory_action_receipts'",
        ).fetchone() is not None

    def _target(self, context, curriculum_fk, memory_id):
        row = self.db.execute(
            """SELECT * FROM student_memory WHERE student_id=? AND memory_id=?
               AND (curriculum_fk IS NULL OR curriculum_fk=?)""",
            (context.student_id, memory_id, curriculum_fk),
        ).fetchone()
        if (context.curriculum is None or row is None or row["simulated"]
                or row["source"] == "mock" or row["category"] not in {"long_term", "fact"}
                or (row["category"] == "fact" and row["curriculum_fk"] is None)):
            raise ScopeError("Memory is unavailable in the current scope")
        return row

    def propose(self, action, context, curriculum_fk):
        if action.action not in ACTIONS or not self.enabled():
            raise ScopeError("Memory lifecycle is unavailable")
        row = self._target(context, curriculum_fk, action.target_id)
        if action.curriculum is not None and action.curriculum != context.curriculum:
            raise ScopeError("Memory proposal is outside the current curriculum")
        if action.action == "CONFIRM_MEMORY" and row["status"] == "deleted":
            raise ScopeError("Deleted memory cannot be confirmed")
        if action.action == "CONFIRM_MEMORY" and row["category"] == "long_term" and not preference(row["content"]):
            raise ScopeError("The preference has no supported structured value")
        token = uuid4().hex
        return dict(
            token=token, operation=action.action, memory_id=row["memory_id"],
            object_version=row["revision"], state_version=context.state_version,
            expires_at=time() + 900, field="memory_confirmation",
            question="请明确授权本次记忆操作。",
        )

    def receipt(self, context, token):
        return self.db.execute(
            """SELECT 1 FROM memory_action_receipts WHERE token=? AND student_id=? AND session_id=?""",
            (token, context.student_id, context.session_id),
        ).fetchone()

    def execute(self, context, curriculum_fk, proposal, token):
        if not self.db.in_transaction:
            raise PersistenceError("Memory execution requires a transaction")
        if self.receipt(context, token):
            return False
        if (not proposal or proposal.get("token") != token or proposal["operation"] not in ACTIONS
                or proposal["expires_at"] <= time()):
            raise ScopeError("An active memory authorization is required")
        row = self._target(context, curriculum_fk, proposal["memory_id"])
        if row["revision"] != proposal["object_version"]:
            raise ConflictError("Memory version changed")
        if proposal["state_version"] != context.state_version:
            raise ConflictError("Student state version changed")
        target = "confirmed" if proposal["operation"] == "CONFIRM_MEMORY" else "deleted"
        if row["status"] == "deleted" and target == "confirmed":
            raise ScopeError("Deleted memory cannot be confirmed")
        if row["status"] != target:
            normalized = preference(row["content"]) if row["category"] == "long_term" else None
            if target == "confirmed" and normalized is not None:
                others = self.db.execute(
                    """SELECT memory_id, content FROM student_memory WHERE student_id=?
                       AND curriculum_fk IS ? AND category='long_term' AND simulated=0
                       AND status='confirmed' AND memory_id<>?""",
                    (context.student_id, row["curriculum_fk"], row["memory_id"]),
                ).fetchall()
                matches = [item for item in others
                           if (old := preference(item["content"])) and old[0] == normalized[0]]
                equivalent = next((item for item in matches
                                   if preference(item["content"]) == normalized), None)
                for item in matches:
                    if item != equivalent:
                        self.db.execute(
                            "UPDATE student_memory SET status='deleted', revision=revision+1 "
                            "WHERE student_id=? AND memory_id=?",
                            (context.student_id, item["memory_id"]),
                        )
                if equivalent is not None:
                    target = "deleted"
            changed = self.db.execute(
                """UPDATE student_memory SET status=?, revision=revision+1
                   WHERE student_id=? AND memory_id=? AND revision=? AND status=?""",
                (target, context.student_id, row["memory_id"], row["revision"], row["status"]),
            )
            if changed.rowcount != 1:
                raise ConflictError("Memory was modified")
            changed = self.db.execute(
                "UPDATE students SET state_version=state_version+1 WHERE student_id=? AND state_version=?",
                (context.student_id, context.state_version),
            )
            if changed.rowcount != 1:
                raise ConflictError("Student state version changed")
        self.db.execute(
            "INSERT INTO memory_action_receipts VALUES (?, ?, ?, ?, ?, ?)",
            (token, context.student_id, context.session_id, row["memory_id"],
             proposal["operation"], datetime.now(timezone.utc).isoformat()),
        )
        return True

"""D04 conversation persistence. The caller owns the write transaction."""
import json
from time import time

from .db.connection import ConflictError, PersistenceError


class ConversationRepository:
    def __init__(self, db):
        self.db = db

    def get(self, student, session, curriculum_fk):
        row = self.db.execute(
            """SELECT * FROM chat_turn_state
            WHERE student_id = ? AND session_id = ? AND curriculum_fk IS ?""",
            (student, session, curriculum_fk),
        ).fetchone()
        if row is None:
            return 0, {}, [], None
        pending = json.loads(row["pending_json"] or "null")
        if pending and pending.get("expires_at", 0) <= time():
            pending = None
        return (row["revision"], json.loads(row["state_json"]),
                json.loads(row["history_json"]), pending)

    def save(self, student, session, curriculum_fk, revision, state, history, pending):
        if not self.db.in_transaction:
            raise PersistenceError("Conversation writes require a transaction")
        changed = self.db.execute(
            """INSERT INTO chat_turn_state VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(student_id, session_id) DO UPDATE SET
                revision=excluded.revision, state_json=excluded.state_json,
                history_json=excluded.history_json, pending_json=excluded.pending_json
            WHERE chat_turn_state.revision = ? AND chat_turn_state.curriculum_fk IS ?""",
            (student, session, curriculum_fk, revision + 1, json.dumps(state),
             json.dumps(history[-8:]), json.dumps(pending), revision, curriculum_fk),
        )
        if changed.rowcount != 1:
            raise ConflictError("Conversation revision changed")

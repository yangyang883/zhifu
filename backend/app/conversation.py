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

    def transcript(self, student, session, curriculum_fk):
        return [json.loads(row["payload"]) for row in self.db.execute("""
            SELECT payload FROM chat_transcript
            WHERE student_id=? AND session_id=? AND curriculum_fk=?
            ORDER BY turn_index,position""", (student, session, curriculum_fk))]

    def archive(self, student, session, curriculum_fk, history):
        for item in history:
            if item.get("role") not in {"user", "assistant"}:
                continue
            position = 0 if item["role"] == "user" else 1
            index = item["turn_index"]
            payload = dict(item, id=f"{session}:{index}:{position}")
            self.db.execute("""INSERT OR IGNORE INTO chat_transcript
                (student_id,session_id,curriculum_fk,turn_index,position,payload)
                VALUES (?,?,?,?,?,?)""", (student, session, curriculum_fk, index, position,
                                        json.dumps(payload, ensure_ascii=False)))

    def save(self, student, session, curriculum_fk, revision, state, history, pending, display_response=None):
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
        if curriculum_fk is not None:
            visible = [dict(item) for item in history]
            if display_response is not None and visible:
                result = display_response
                # Authorization tokens and mutable course-entry controls are never replayed.
                if not (pending and pending.get("operation")):
                    visible[-1]["text"] = result.clarification or result.message
                    visible[-1]["source"] = result.source
                    visible[-1]["requestId"] = result.request_id
                    from .turn_stream import turn_cards
                    cards = turn_cards.get()
                    if (cards and result.status == "ok" and result.source == "qwen"
                            and not result.memory_candidates
                            and not (result.intent and result.intent.business_action)
                            and cards.get("request") == result.request_id):
                        visible[-1]["cards"] = cards
            self.archive(student, session, curriculum_fk, visible)

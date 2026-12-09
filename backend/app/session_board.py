"""Persist the latest audit or plan for a scoped development session."""
from pydantic import BaseModel, Field

from .contracts.v3 import ChatTurnResponse, CurriculumKey, Memory
from .db.migration_runner import apply_migration


class BoardResult(BaseModel):
    turn: int
    state_version: int
    response: ChatTurnResponse


class SessionReference(BaseModel):
    session_id: str
    state_version: int


class SessionState(SessionReference):
    revision: int = 0
    curriculum: CurriculumKey
    result: BoardResult | None = None
    memories: list[Memory] = Field(default_factory=list)


def migrate_board(db):
    apply_migration(db, 8, "session_board", """
        CREATE TABLE session_board (
            student_id TEXT NOT NULL, session_id TEXT NOT NULL, curriculum_fk INTEGER NOT NULL,
            turn INTEGER NOT NULL, state_version INTEGER NOT NULL, payload TEXT NOT NULL,
            PRIMARY KEY(student_id, session_id, curriculum_fk),
            FOREIGN KEY(student_id, session_id, curriculum_fk)
                REFERENCES chat_sessions(student_id, session_id, curriculum_fk)
        );
    """)


def save_result(db, key_id, response, version, turn):
    db.execute("""INSERT INTO session_board VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(student_id, session_id, curriculum_fk) DO UPDATE SET
        turn=excluded.turn, state_version=excluded.state_version, payload=excluded.payload""",
        (response.student_id, response.session_id, key_id, turn, version, response.model_dump_json()))


def read_board(db, student, session, key_id, key, version):
    identity = (student, session, key_id)
    turn = db.execute("""SELECT revision FROM chat_turn_state
        WHERE student_id=? AND session_id=? AND curriculum_fk=?""", identity).fetchone()
    result = db.execute("""SELECT turn,state_version,payload FROM session_board
        WHERE student_id=? AND session_id=? AND curriculum_fk=?""", identity).fetchone()
    memories = db.execute("""SELECT memory_id,student_id,category,content,status,source,created_at,curriculum_fk
        FROM student_memory WHERE student_id=? AND (curriculum_fk IS NULL OR curriculum_fk=?)
        AND category='long_term' AND simulated=0 AND source IN ('qwen','user')
        AND status IN ('pending','confirmed') ORDER BY created_at,memory_id""", (student, key_id))
    items = []
    for row in memories:
        fields = dict(row)
        fields["curriculum"] = key if fields.pop("curriculum_fk") is not None else None
        items.append(Memory.model_validate(fields))
    return SessionState(session_id=session, state_version=version, revision=turn[0] if turn else 0,
        curriculum=key, memories=items, result=BoardResult(turn=result["turn"],
        state_version=result["state_version"], response=ChatTurnResponse.model_validate_json(result["payload"]))
        if result else None)

CREATE TABLE chat_turn_state (
    student_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    curriculum_fk INTEGER REFERENCES curricula(id),
    revision INTEGER NOT NULL CHECK (revision >= 1),
    state_json TEXT NOT NULL,
    history_json TEXT NOT NULL,
    pending_json TEXT,
    PRIMARY KEY (student_id, session_id),
    FOREIGN KEY (student_id, session_id) REFERENCES chat_sessions(student_id, session_id)
);

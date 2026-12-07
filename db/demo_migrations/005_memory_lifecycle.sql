ALTER TABLE student_memory ADD COLUMN revision INTEGER NOT NULL DEFAULT 0;
CREATE TABLE memory_action_receipts (
    token TEXT PRIMARY KEY,
    student_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    memory_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    applied_at TEXT NOT NULL,
    FOREIGN KEY (student_id, session_id) REFERENCES chat_sessions(student_id, session_id),
    FOREIGN KEY (student_id, memory_id) REFERENCES student_memory(student_id, memory_id)
);

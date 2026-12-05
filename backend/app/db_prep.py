"""In-memory D02 experiment. The service does not use this repository."""

import sqlite3
from pathlib import Path
from typing import Optional

from .contracts.v3 import CurriculumKey

SCHEMA = Path(__file__).with_name("d02_experiment.sql")


def migrate_experiment(connection: sqlite3.Connection) -> None:
    if connection.in_transaction:
        raise ValueError("Initialize the experiment before starting a transaction")
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        connection.executescript(SCHEMA.read_text(encoding="utf-8"))
    except sqlite3.Error:
        connection.rollback()
        raise


class SQLiteExperimentRepository:
    """The caller owns the transaction and supplies an authenticated student ID."""

    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def resolve_curriculum(self, key: CurriculumKey) -> Optional[int]:
        row = self.connection.execute(
            """SELECT id FROM curricula WHERE cohort = :cohort AND major_code = :major_code
              AND program_track = :program_track AND curriculum_id = :curriculum_id
              AND curriculum_version = :curriculum_version""", key.model_dump(),
        ).fetchone()
        return row[0] if row else None

    def session_curriculum(self, student_id: str, session_id: str) -> Optional[int]:
        row = self.connection.execute(
            """SELECT curriculum_fk FROM chat_sessions
              WHERE student_id = ? AND session_id = ?""", (student_id, session_id),
        ).fetchone()
        return row[0] if row else None

    def add_course_record(self, student_id: str, session_id: str, course_code: str) -> None:
        result = self.connection.execute(
            """INSERT INTO course_records(student_id, curriculum_fk, course_code)
              SELECT student_id, curriculum_fk, ? FROM chat_sessions
              WHERE student_id = ? AND session_id = ? AND curriculum_fk IS NOT NULL""",
            (course_code, student_id, session_id),
        )
        if result.rowcount != 1:
            raise LookupError("Session is unavailable for this student or has no curriculum")

    def course_codes(self, student_id: str, curriculum_fk: int) -> list[str]:
        records = self.connection.execute(
            """SELECT course_code FROM course_records WHERE student_id = ?
              AND curriculum_fk = ? ORDER BY course_code""", (student_id, curriculum_fk),
        )
        return [row[0] for row in records]

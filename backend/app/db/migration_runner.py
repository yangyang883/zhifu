import sqlite3
from pathlib import Path

from .connection import PersistenceError
from .transactions import transaction

ROOT = Path(__file__).resolve().parents[3]
BASELINE = ROOT / "db/migrations/001_d01_baseline.sql"
DEMO = ROOT / "db/demo_migrations/002_demo_persistence.sql"
COMPLETION = ROOT / "db/demo_migrations/003_course_completion.sql"


def _execute_script(connection, script):
    # executescript can implicitly commit. Execute complete statements in our transaction.
    start = 0
    for index, char in enumerate(script):
        if char == ";" and sqlite3.complete_statement(script[start:index + 1]):
            statement = script[start:index + 1]
            if statement.lstrip().split()[0].upper().rstrip(";") in {
                "BEGIN", "COMMIT", "END", "ROLLBACK", "SAVEPOINT", "RELEASE",
            }:
                raise PersistenceError("Migration must not control the transaction")
            connection.execute(statement)
            start = index + 1
    if script[start:].strip():
        raise PersistenceError("Incomplete migration SQL")


def apply_migration(connection, version, name, script):
    with transaction(connection, immediate=True):
        # Guard transaction control even if it follows a SQL comment.
        forbidden = {sqlite3.SQLITE_TRANSACTION, sqlite3.SQLITE_SAVEPOINT,
                     sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_PRAGMA}

        def authorize(action, *args):
            return sqlite3.SQLITE_DENY if action in forbidden else sqlite3.SQLITE_OK

        connection.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY, name TEXT NOT NULL,
            applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        existing = connection.execute(
            "SELECT name FROM schema_migrations WHERE version = ?", (version,),
        ).fetchone()
        if existing:
            if existing[0] != name:
                raise PersistenceError("Migration number already has a different name")
            return False
        connection.set_authorizer(authorize)
        try:
            _execute_script(connection, script)
        finally:
            connection.set_authorizer(None)
        connection.execute(
            "INSERT OR IGNORE INTO schema_migrations(version, name) VALUES (?, ?)",
            (version, name),
        )
        row = connection.execute(
            "SELECT name FROM schema_migrations WHERE version = ?", (version,),
        ).fetchone()
        if row is None or row[0] != name:
            raise PersistenceError("Unexpected migration ledger entry")
        return True


def migrate(connection, *, demo=False):
    legacy = BASELINE.read_text(encoding="utf-8").strip()
    if not legacy.startswith("BEGIN;") or not legacy.endswith("COMMIT;"):
        raise PersistenceError("Unexpected D01 migration transaction wrapper")
    applied = []
    if apply_migration(connection, 1, "d01_baseline", legacy[len("BEGIN;"):-len("COMMIT;")]):
        applied.append(1)
    if demo and apply_migration(connection, 2, "demo_persistence", DEMO.read_text(encoding="utf-8")):
        applied.append(2)
    if demo and apply_migration(connection, 3, "course_completion", COMPLETION.read_text(encoding="utf-8")):
        applied.append(3)
    return applied


def migrate_conversation(connection):
    """Enable D04 after initializing the D02 database."""
    path = ROOT / "db/demo_migrations/004_chat_turn_state.sql"
    changed = apply_migration(connection, 4, "chat_turn_state", path.read_text(encoding="utf-8"))
    if apply_migration(connection, 18, "chat_transcript", """
        CREATE TABLE chat_transcript (
            student_id TEXT NOT NULL, session_id TEXT NOT NULL, curriculum_fk INTEGER NOT NULL,
            turn_index INTEGER NOT NULL, position INTEGER NOT NULL, payload TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(student_id, session_id, turn_index, position),
            FOREIGN KEY(student_id, session_id, curriculum_fk)
                REFERENCES chat_sessions(student_id, session_id, curriculum_fk)
        );
    """):
        import json
        from ..conversation import ConversationRepository
        with transaction(connection, immediate=True):
            for row in connection.execute("SELECT * FROM chat_turn_state WHERE curriculum_fk IS NOT NULL"):
                ConversationRepository(connection).archive(
                    row["student_id"], row["session_id"], row["curriculum_fk"], json.loads(row["history_json"]))
    return changed

def migrate_memory_lifecycle(connection):
    """Enable D05 on an initialized D04 database."""
    path = ROOT / "db/demo_migrations/005_memory_lifecycle.sql"
    return apply_migration(connection, 5, "memory_lifecycle", path.read_text(encoding="utf-8"))

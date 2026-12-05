import sqlite3

import pytest

from backend.app.contracts.v3 import Memory, PlanVersion, StudentProfile
from backend.app.db.connection import ConflictError, PersistenceError, ScopeError, connect
from backend.app.db.migration_runner import apply_migration, migrate
from backend.app.db.repository import (
    CourseRecordRepository, CurriculumRepository, MemoryRepository,
    PlanRepository, SessionRepository, StudentRepository,
)
from backend.app.db.seed_demo import DEMO_KEYS, seed_demo
from backend.app.db.transactions import transaction

OLD, _, _, _, NEW = DEMO_KEYS
TIMESTAMP = "2026-01-01T00:00:00Z"


@pytest.fixture
def seeded():
    with connect(":memory:") as db:
        assert migrate(db, demo=True) == [1, 2, 3]
        assert seed_demo(db)
        yield db


def test_file_init_reopen_and_isolation(tmp_path, monkeypatch):
    path = tmp_path / "demo.sqlite"
    path.touch()
    monkeypatch.setenv("PATHPILOT_DB_PATH", str(path))
    with connect() as db:
        assert migrate(db) == [1]
        assert db.execute("SELECT name FROM sqlite_master WHERE name='students'").fetchone() is None
        assert migrate(db, demo=True) == [2, 3]
        assert seed_demo(db)
    with pytest.raises(sqlite3.ProgrammingError):
        db.execute("SELECT 1")
    with connect() as reopened:
        assert reopened.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert migrate(reopened, demo=True) == []
        assert not seed_demo(reopened)
        assert reopened.execute("SELECT count(*) FROM students").fetchone()[0] == 2
        assert reopened.execute("SELECT count(*) FROM curricula").fetchone()[0] == 5
        assert reopened.execute("SELECT count(*) FROM course_records").fetchone()[0] == 2
    with connect(tmp_path / "other.sqlite") as other:
        assert migrate(other, demo=True) == [1, 2, 3]
        assert StudentRepository(other).get("sim-a") is None


@pytest.mark.parametrize("bad_sql", [
    "CREATE TABLE broken(id); INSERT INTO absent VALUES (1);",
    "CREATE TABLE broken(id); -- explicit commit attempt\nCOMMIT;",
])
def test_failed_migration_rolls_back_ddl_and_ledger(seeded, bad_sql):
    with pytest.raises(PersistenceError):
        apply_migration(seeded, 99, "broken", bad_sql)
    assert seeded.execute("SELECT 1 FROM sqlite_master WHERE name='broken'").fetchone() is None
    assert seeded.execute("SELECT 1 FROM schema_migrations WHERE version=99").fetchone() is None
    assert apply_migration(seeded, 99, "fixed", "CREATE TABLE repaired(id);")
    with pytest.raises(PersistenceError):
        apply_migration(seeded, 99, "different", "SELECT 1;")


def test_catalog_scope_and_unique_key(seeded):
    repo = CurriculumRepository(seeded)
    assert len({repo.find(key)["id"] for key in DEMO_KEYS}) == 5
    assert len({repo.rules(key)[0]["description"] for key in DEMO_KEYS}) == 5
    assert all(repo.find(key)["simulated"] == 1 for key in DEMO_KEYS)
    with pytest.raises(ConflictError), transaction(seeded):
        repo.add(OLD)
    with pytest.raises(ConflictError), transaction(seeded):
        repo.add(OLD.model_copy(update={"program_track": "not-registered"}))
    assert StudentRepository(seeded).get("sim-b")["curriculum_fk"] is None
    assert SessionRepository(seeded).get("sim-b", "sim-s2")["curriculum_fk"] is None


def test_session_student_and_course_version_isolation(seeded):
    students, sessions = StudentRepository(seeded), SessionRepository(seeded)
    courses = CourseRecordRepository(seeded)
    assert sessions.get("sim-b", "sim-s1") is None
    with pytest.raises(ScopeError), transaction(seeded):
        courses.add("sim-b", "sim-s1", "SIM-OTHER", source="user", simulated=True, completion_status="PASSED")
    with pytest.raises(ScopeError), transaction(seeded):
        courses.add("sim-b", "sim-s2", "SIM-UNBOUND", source="user", simulated=True, completion_status="PASSED")
    with pytest.raises(ConflictError), transaction(seeded):
        seeded.execute("INSERT INTO chat_sessions(student_id, session_id) VALUES ('missing', 's')")
    with pytest.raises(ConflictError), transaction(seeded):
        seeded.execute("""UPDATE students SET curriculum_fk = 1, major_code = 'SIM-A',
                         program_track = 'none' WHERE student_id = 'sim-b'""")
    with pytest.raises(ConflictError), transaction(seeded):
        students.bind("sim-b", OLD, expected_version=0)
    with transaction(seeded):
        students.bind("sim-a", NEW, expected_version=0)
        sessions.add("sim-a", "sim-new")
        courses.add("sim-a", "sim-new", "SIM-201", source="user", simulated=True, completion_status="PASSED")
    with pytest.raises(ConflictError), transaction(seeded):
        students.bind("sim-a", OLD, expected_version=0)
    assert [row["course_code"] for row in courses.list("sim-a", NEW)] == ["SIM-201"]
    assert [row["course_code"] for row in courses.list("sim-a", OLD)] == ["SIM-101", "SIM-102"]
    assert not courses.list("sim-b", OLD)


def test_memory_and_plans_ownership(seeded):
    memories, plans = MemoryRepository(seeded), PlanRepository(seeded)
    assert memories.get("sim-a", "sim-pending", key=OLD)["status"] == "pending"
    assert memories.get("sim-a", "sim-deleted", key=OLD)["status"] == "deleted"
    assert memories.get("sim-b", "sim-pending", key=OLD) is None
    assert memories.get("sim-a", "sim-pending", key=NEW) is None
    assert plans.get("sim-b", OLD, "sim-plan", 1) is None
    assert plans.get("sim-a", NEW, "sim-plan", 1) is None
    assert plans.get("sim-a", OLD, "sim-plan", 1)["status"] == "superseded"
    assert plans.get("sim-a", OLD, "sim-plan", 2)["status"] == "draft"
    plan = PlanVersion(student_id="sim-a", curriculum=NEW, version=1, plan_id="bad",
                       status="simulation", created_at=TIMESTAMP)
    with pytest.raises(ScopeError), transaction(seeded):
        plans.add("sim-a", "sim-s1", plan, simulated=True)
    memory = Memory(student_id="sim-b", memory_id="other", curriculum=OLD, category="fact",
                    content="Synthetic", source="mock", created_at=TIMESTAMP)
    with pytest.raises(ScopeError), transaction(seeded):
        memories.add("sim-a", "sim-s1", memory, simulated=True)


def test_source_and_status_constraints(seeded):
    courses, memories = CourseRecordRepository(seeded), MemoryRepository(seeded)
    assert [(row["source"], row["simulated"]) for row in courses.list("sim-a", OLD)] == [
        ("user", 1), ("simulated", 1),
    ]
    for simulated in (True, False):
        with pytest.raises(ConflictError), transaction(seeded):
            courses.add("sim-a", "sim-s1", "SIM-BAD", source="verified", simulated=simulated, completion_status="PASSED")
    memory = Memory(student_id="sim-a", memory_id="sim-confirm", curriculum=OLD,
                    category="fact", content="Synthetic", source="user", status="confirmed",
                    created_at=TIMESTAMP)
    with pytest.raises(ConflictError), transaction(seeded):
        memories.add("sim-a", "sim-s1", memory, simulated=True)
    # Test the confirmed representation on a non-simulated input, then roll it back.
    with pytest.raises(RuntimeError), transaction(seeded):
        memories.add("sim-a", "sim-s1", memory, simulated=False)
        assert memories.get("sim-a", "sim-confirm", key=OLD)["status"] == "confirmed"
        raise RuntimeError("end the temporary confirmed-state probe")
    assert memories.get("sim-a", "sim-confirm", key=OLD) is None


def test_atomic_multi_repository_write(seeded):
    students, sessions = StudentRepository(seeded), SessionRepository(seeded)
    profile = StudentProfile(student_id="transient", cohort=2024)
    with pytest.raises(PersistenceError):
        students.add(profile)
    with pytest.raises(ConflictError), transaction(seeded):
        students.add(profile)
        sessions.add("transient", "s")
        sessions.add("transient", "s")
    assert students.get("transient") is None
    assert sessions.get("transient", "s") is None

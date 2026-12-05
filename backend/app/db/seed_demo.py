import argparse

from ..contracts.v3 import CurriculumKey, Memory, PlanVersion, StudentProfile
from .connection import connect
from .migration_runner import migrate
from .repository import (
    CourseRecordRepository, CurriculumRepository, MemoryRepository,
    PlanRepository, SessionRepository, StudentRepository,
)
from .transactions import transaction

DEMO_KEYS = tuple(CurriculumKey(
    cohort=cohort, major_code=major, program_track=track,
    curriculum_id=identifier, curriculum_version=version,
) for cohort, major, track, identifier, version in (
    (2024, "SIM-A", "none", "sim-a", "v1"),
    (2025, "SIM-A", "none", "sim-a-2025", "v1"),
    (2024, "SIM-B", "none", "sim-b", "v1"),
    (2024, "SIM-A", "track-x", "sim-ax", "v1"),
    (2024, "SIM-A", "none", "sim-a", "v2"),
))


def seed_demo(db):
    with transaction(db, immediate=True):
        if db.execute("SELECT 1 FROM demo_seed_runs WHERE name = 'd02'").fetchone():
            return False
        curricula = CurriculumRepository(db)
        for key in DEMO_KEYS:
            curricula.register_demo_track(key.major_code, key.program_track)
            curricula.add(key)
            curricula.add_rule(key, "SIM-RULE", f"Simulated {key.curriculum_id}/{key.curriculum_version}")
        key = DEMO_KEYS[0]
        students = StudentRepository(db)
        students.add(StudentProfile(student_id="sim-a", cohort=2024, major_code=key.major_code,
                                    program_track=key.program_track, curriculum=key))
        students.add(StudentProfile(student_id="sim-b", cohort=2025))
        sessions = SessionRepository(db)
        sessions.add("sim-a", "sim-s1")
        sessions.add("sim-b", "sim-s2")
        courses = CourseRecordRepository(db)
        courses.add("sim-a", "sim-s1", "SIM-101", source="user", simulated=True, completion_status="PASSED")
        courses.add("sim-a", "sim-s1", "SIM-102", source="simulated", simulated=True, completion_status="PASSED")
        timestamp = "2026-01-01T00:00:00Z"
        for status in ("pending", "deleted"):
            memory = Memory(memory_id=f"sim-{status}", student_id="sim-a", category="fact",
                            content="Synthetic memory", status=status, source="mock",
                            curriculum=key, created_at=timestamp)
            MemoryRepository(db).add("sim-a", "sim-s1", memory, simulated=True)
        for version, status in ((1, "superseded"), (2, "draft")):
            plan = PlanVersion(plan_id="sim-plan", student_id="sim-a", curriculum=key,
                               version=version, status=status, created_at=timestamp)
            PlanRepository(db).add("sim-a", "sim-s1", plan, simulated=True)
        db.execute("INSERT INTO demo_seed_runs(name) VALUES ('d02')")
        return True


def main():
    parser = argparse.ArgumentParser(description="Initialize an explicit synthetic demo database")
    parser.add_argument("--path", required=True)
    args = parser.parse_args()
    with connect(args.path) as db:
        print("Migrations applied:", migrate(db, demo=True))
        print("Demo inserted:", seed_demo(db))


if __name__ == "__main__":
    main()

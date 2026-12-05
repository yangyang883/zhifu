import json
import sqlite3
from pathlib import Path

import pytest

from ai.intent_schema import IntentResult
from backend.app.contracts.v3 import ChatContext, CurriculumKey
from backend.app.db_prep import SQLiteExperimentRepository, migrate_experiment
from backend.app.intent_boundary import classify_intent

ROOT = Path(__file__).resolve().parents[1]
CASES = json.loads((ROOT / "ai/mock_intents.json").read_text(encoding="utf-8"))["cases"]
KEY = CurriculumKey(cohort=2024, major_code="SIM-A", program_track="none",
                    curriculum_id="sim-a", curriculum_version="v1")


@pytest.mark.parametrize("case,expected", zip(CASES, [
    "clarify", "proposal", "simulation", "clarify", "clarify", "reject",
]), ids=[case["case_id"] for case in CASES])
def test_original_mock_intents(case, expected):
    intent = IntentResult.model_validate(case["expected"])
    context = ChatContext(request_id=intent.request_id, curriculum=KEY)
    result = classify_intent(intent, context)
    assert result.disposition == expected
    assert result.intent.model_dump(mode="json") == intent.model_dump(mode="json")
    if expected == "clarify":
        assert result.reason and result.curriculum is None
    if intent.clarification:
        assert result.reason == intent.clarification.question
    if expected == "simulation":
        assert result.intent.read_only and result.curriculum == KEY
    if expected == "reject":
        assert result.reason == intent.error_code and result.curriculum is None


def test_missing_or_conflicting_trusted_context():
    intent = IntentResult.model_validate(CASES[1]["expected"])
    assert classify_intent(intent, ChatContext(request_id=intent.request_id)).disposition == "clarify"
    assert classify_intent(intent, ChatContext(request_id="other", curriculum=KEY)).reason == "REQUEST_MISMATCH"
    conflicting = intent.model_copy(update={"curriculum": KEY.model_copy(update={"cohort": 2025})})
    assert classify_intent(conflicting, ChatContext(request_id=intent.request_id,
                                                     curriculum=KEY)).reason == "CURRICULUM_MISMATCH"


@pytest.fixture
def database():
    with sqlite3.connect(":memory:") as connection:
        migrate_experiment(connection)
        with connection:
            connection.executemany(
                """INSERT INTO curricula(cohort, major_code, program_track, curriculum_id,
                   curriculum_version, simulated) VALUES (2024, 'SIM-A', 'none', 'sim-a', ?, 1)""",
                [("v1",), ("v2",)],
            )
            connection.executemany("INSERT INTO students VALUES (?, ?)", [("a", 1), ("b", 1)])
            connection.executemany("INSERT INTO chat_sessions VALUES (?, ?, ?)",
                                   [("old", "a", 1), ("new", "a", 2), ("other", "b", 1)])
        yield connection


def test_schema_idempotent_foreign_keys_and_unique_directions(database):
    migrate_experiment(database)
    assert database.execute("SELECT count(*) FROM curricula").fetchone() == (2,)
    assert len(database.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()) == 7
    for insert in (
        "INSERT INTO chat_sessions VALUES ('bad','missing',1)",
        "INSERT INTO curricula VALUES (3,2024,'SIM-A','none','sim-a','v1',1)",
        "INSERT INTO curricula VALUES (3,2024,'SIM-A',NULL,'sim-a','v1',1)",
    ):
        with pytest.raises(sqlite3.IntegrityError), database:
            database.execute(insert)


def test_repository_scope_and_rollback(database):
    repo = SQLiteExperimentRepository(database)
    assert repo.resolve_curriculum(KEY) == 1
    assert repo.resolve_curriculum(KEY.model_copy(update={"curriculum_version": "v2"})) == 2
    assert repo.resolve_curriculum(KEY.model_copy(update={"curriculum_version": "missing"})) is None
    assert repo.session_curriculum("b", "old") is None
    with database:
        repo.add_course_record("a", "old", "SIM-101")
        repo.add_course_record("b", "other", "SIM-201")
    with pytest.raises(sqlite3.IntegrityError), database:
        repo.add_course_record("a", "new", "SIM-301")
        repo.add_course_record("a", "new", "SIM-301")
    with pytest.raises(LookupError), database:
        repo.add_course_record("b", "old", "SIM-999")
    assert repo.course_codes("a", 1) == ["SIM-101"]
    assert repo.course_codes("b", 1) == ["SIM-201"]
    assert repo.course_codes("a", 2) == []

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from ai.intent_schema import PROMPT_VERSION, IntentResult
from backend.app.contracts.v3 import ChatContext, CurriculumSelector, Memory, StudentProfile
from backend.app.curriculum_resolver import CurriculumResolver
from backend.app.db.connection import ScopeError, connect
from backend.app.db.migration_runner import migrate
from backend.app.db.repository import MemoryRepository, SessionRepository, StudentRepository
from backend.app.db.seed_demo import DEMO_KEYS, seed_demo
from backend.app.db.transactions import transaction
from backend.app.memory.classifier import AcademicFacts, classify_memory
from backend.app.memory.scope import is_effective
from backend.app.memory.service import MemoryService

OLD, NEXT_COHORT, OTHER, TRACK, NEW = DEMO_KEYS
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
CASES = json.loads((Path(__file__).resolve().parents[1] / "ai/mock_intents.json").read_text(
    encoding="utf-8"))["cases"]


@pytest.fixture
def db():
    with connect(":memory:") as connection:
        migrate(connection, demo=True)
        seed_demo(connection)
        yield connection


def context(key=OLD, *, student="sim-a", session="sim-s1", request="d03"):
    profile = StudentProfile(student_id=student, cohort=key.cohort, major_code=key.major_code,
                             program_track=key.program_track, curriculum=key)
    return ChatContext(request_id=request, session_id=session, profile=profile, curriculum=key)


def intent(**fields):
    data = {"request_id": "d03", "operation": "CREATE_PLAN", "source": "mock",
            "prompt_version": PROMPT_VERSION, **fields}
    # D5 起 schema 强制：scope=long_term 的偏好必须 requires_confirmation=True（只提案）。
    # 分类器走 candidate_only，不因该标志改变判定，所以这里补上不影响断言口径。
    if any(item.get("scope") == "long_term" for item in data.get("constraints", [])):
        data.setdefault("requires_confirmation", True)
    return IntentResult.model_validate(data)


@pytest.mark.parametrize("key,student", [(OLD, "sim-a"), (NEW, "sim-a"), (OTHER, "sim-a"),
                                        (TRACK, "sim-a"), (NEXT_COHORT, "sim-b")])
def test_database_matching_preserves_full_scope(db, key, student):
    result = CurriculumResolver(db).resolve(student, CurriculumSelector(**key.model_dump()))
    assert (result.status, result.curriculum, result.simulated, result.coverage) == (
        "MATCHED", key, True, "PENDING",
    )


@pytest.mark.parametrize("fields,status,code", [
    ({}, "CLARIFY", "CURRICULUM_REQUIRED"),
    ({"curriculum_id": "sim-a"}, "CLARIFY", "CURRICULUM_AMBIGUOUS"),
    ({"curriculum_id": "sim-ax"}, "CLARIFY", "PROGRAM_TRACK_REQUIRED"),
    ({"major_code": "SIM-A", "program_track": "invalid"}, "REJECTED", "CURRICULUM_NOT_FOUND"),
    ({"curriculum_id": "sim-a-2025"}, "REJECTED", "CURRICULUM_MISMATCH"),
    ({"curriculum_id": "sim-a", "major_code": "SIM-B"}, "REJECTED", "CURRICULUM_MISMATCH"),
    ({"curriculum_id": "missing"}, "REJECTED", "CURRICULUM_NOT_FOUND"),
])
def test_no_fallback_or_binding(db, fields, status, code):
    students = StudentRepository(db)
    before = dict(students.get("sim-a"))
    result = CurriculumResolver(db).resolve("sim-a", CurriculumSelector(**fields))
    assert (result.status, result.code, result.curriculum) == (status, code, None)
    assert dict(students.get("sim-a")) == before
    assert students.get("sim-b")["curriculum_fk"] is None


def test_switch_discards_old_audit_and_plan_without_writing(db):
    resolver = CurriculumResolver(db)
    old = resolver.assess_switch("sim-a", CurriculumSelector(**OLD.model_dump()))
    assert old.current_valid and old.old_plan_applicable and not old.requires_confirmation
    changed = resolver.assess_switch("sim-a", CurriculumSelector(**NEW.model_dump()))
    assert changed.current_valid and changed.requires_confirmation
    assert changed.old_facts == "UNKNOWN"
    assert not changed.old_plan_applicable and not changed.old_audit_applicable
    assert StudentRepository(db).get("sim-a")["state_version"] == 0


def constraint(scope, *, key="avoid_early_class", action="add", **params):
    return {"scope": scope, "key": key, "action": action, "params": params}


def test_mixed_preference_and_turn_constraints_keep_values_and_scope():
    result = classify_memory(intent(constraints=[
        constraint("long_term"), constraint("current_plan", key="target_credits", limit=22),
    ]), context(), NOW)
    preference, limit = result.candidates
    assert preference.memory.category == "long_term" and preference.memory.curriculum is None
    assert preference.memory.status == "pending"
    assert json.loads(limit.memory.content)["params"] == {"limit": 22}
    assert limit.memory.curriculum == OLD and limit.session_id == "sim-s1"
    assert result.turn_constraints == (limit,)


def test_simulation_overrides_long_term_and_does_not_emit_turn_constraints():
    result = classify_memory(intent(operation="SIMULATE_CHANGE", read_only=True,
                                    constraints=[constraint("long_term")]), context(), NOW)
    item, = result.candidates
    assert item.memory.category == "simulation" and item.simulated
    assert json.loads(item.memory.content)["intent"]["constraints"][0]["scope"] == "long_term"
    assert not result.turn_constraints


def test_self_report_is_fact_not_verified_and_query_alone_is_not_fact():
    query = intent(operation="QUERY_CREDITS")
    assert not classify_memory(query, context(), NOW).candidates
    result = classify_memory(query, context(), NOW,
                             facts=AcademicFacts(completed_course="SIM-101", earned_credits=80))
    item, = result.candidates
    assert item.memory.category == "fact" and item.memory.curriculum == OLD
    assert item.memory.source == "user" and item.reason == "SELF_REPORTED_UNVERIFIED"
    assert not is_effective(item.memory, context(), simulated=item.simulated)
    assert classify_memory(query, context(), NOW, facts=AcademicFacts()).status == "CLARIFY"


@pytest.mark.parametrize("fields", [
    {"constraints": [constraint("fact")]},
    {"constraints": [{"key": "avoid_early_class", "action": "add"}]},
    {"constraints": [constraint("current_plan", limit=1), constraint("current_plan", limit=2)]},
    {"operation": "DELETE_MEMORY", "memory": {"key": "target", "value": "sim-pending"},
     "requires_confirmation": True},
    {"operation": "CONFIRM_MEMORY", "memory": {"key": "target", "value": "sim-pending"},
     "requires_confirmation": True},
    {"course_references": [{"surface": "这门课"}]},
    {"operation": "CLARIFY", "status": "needs_clarification",
     "clarification": {"reason": "missing_field", "question": "请补充。"}},
])
def test_ambiguity_and_lifecycle_emit_no_candidates(fields):
    result = classify_memory(intent(**fields), context(), NOW)
    assert result.status == "CLARIFY" and not result.candidates and result.reason


@pytest.mark.parametrize("case", CASES, ids=[case["case_id"] for case in CASES])
def test_original_ai_examples(case):
    native = IntentResult.model_validate(case["expected"])
    result = classify_memory(native, context(request=native.request_id), NOW)
    expected = {
        "normal-01-create-plan": "CLARIFY", "normal-02-update-goal": "CLASSIFIED",
        "normal-03-simulate": "CLASSIFIED", "conflict-01-missing-cohort": "CLARIFY",
        "conflict-02-ambiguous-switch": "CLARIFY", "conflict-03-cross-cohort": "REJECTED",
    }
    assert result.status == expected[case["case_id"]]
    if native.clarification:
        assert result.reason == native.clarification.question and not result.candidates
    if native.goal:
        assert json.loads(result.turn_constraints[0].memory.content)["goal"] == native.goal.model_dump()


def test_effective_scope_rejects_pending_deleted_simulated_and_other_students():
    memory = Memory(memory_id="live", student_id="sim-a", category="long_term", content="prefer",
                    source="user", status="confirmed", created_at=NOW, curriculum=OLD)
    assert is_effective(memory, context(), simulated=False)
    assert not is_effective(memory, context(), simulated=True)
    assert not is_effective(memory, context(student="sim-b"), simulated=False)
    assert not is_effective(memory, context(NEW), simulated=False)
    assert is_effective(memory.model_copy(update={"curriculum": None}), context(NEW), simulated=False)
    for status in ("pending", "deleted"):
        assert not is_effective(memory.model_copy(update={"status": status}), context(), simulated=False)
    assert not is_effective(memory.model_copy(update={"category": "fact"}), context(), simulated=False)
    assert not is_effective(memory.model_copy(update={"category": "simulation"}), context(), simulated=False)


def test_real_file_round_trip_and_stale_session(tmp_path):
    path = tmp_path / "d03.sqlite"
    with connect(path) as database:
        migrate(database, demo=True)
        seed_demo(database)
        service = MemoryService(database)
        result = classify_memory(intent(constraints=[constraint("long_term"), constraint("current_plan")]),
                                 context(), NOW, facts=AcademicFacts(completed_course="SIM-101"))
        with transaction(database):
            assert service.persist_candidates(context(), result) == 2
            simulation = classify_memory(intent(operation="SIMULATE_CHANGE", read_only=True),
                                         context(), NOW)
            assert service.persist_candidates(context(), simulation) == 0
    with connect(path) as database:
        repo, service = MemoryRepository(database), MemoryService(database)
        for item in result.candidates:
            model = item.memory
            row = repo.get("sim-a", model.memory_id, key=model.curriculum)
            if model.category == "current_plan":
                assert row is None
            else:
                assert row["category"] == model.category and row["content"] == model.content
                assert (row["status"], row["source"], row["simulated"]) == ("pending", model.source, 1)
            assert repo.get("sim-b", model.memory_id, key=model.curriculum) is None
        assert service.effective_preferences(context()) == ()
        with pytest.raises(ScopeError), transaction(database):
            service.persist_candidates(context(student="sim-b"), result)
        with transaction(database):
            StudentRepository(database).bind("sim-a", NEW, expected_version=0)
            SessionRepository(database).add("sim-a", "new-session")
        assert service.effective_preferences(context(NEW, session="new-session")) == ()
        assert repo.get("sim-a", result.candidates[-1].memory.memory_id, key=NEW) is None
        with pytest.raises(ScopeError):
            service.effective_preferences(context())

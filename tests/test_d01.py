import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app import main
from backend.app.contracts.v3 import (
    ChatTurnResponse, CurriculumKey, IntentResult, Memory, PlanVersion,
    StateDelta, StudentProfile,
)

client = TestClient(main.app)
base = dict(cohort=2024, major_code="MOCK-A", program_track="MOCK-A",
            curriculum_id="simulated-a-2024-a", curriculum_version="mock-v1")
changes = [
    {},
    dict(cohort=2025, curriculum_id="simulated-a-2025-a"),
    dict(major_code="MOCK-B", curriculum_id="simulated-b-2024-a"),
    dict(program_track="MOCK-B", curriculum_id="simulated-a-2024-b"),
    dict(curriculum_version="mock-v2"),
]
catalog = [CurriculumKey(**{**base, **change}) for change in changes]


@pytest.fixture(autouse=True)
def synthetic_catalog(monkeypatch):
    monkeypatch.setattr(main, "curricula", catalog)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "PathPilot", "contract_version": "v3"}


@pytest.mark.parametrize("key", catalog, ids=["base", "cohort", "major", "track", "version"])
def test_chat_resolves_exact_key(key):
    payload = {"message": "模拟请求", "curriculum": key.model_dump(), "session_id": "mock-session"}
    response = client.post("/chat/turn", json=payload)
    assert response.status_code == 200
    result = ChatTurnResponse.model_validate(response.json())
    assert result.curriculum == key
    assert (result.status, result.source, result.coverage) == ("mock", "mock", "PENDING")
    assert result.session_id == "mock-session"
    assert result.memory_candidates == [] and result.plan is None and result.state_delta == []
    assert client.post("/chat/turn", json=payload).json()["request_id"] != result.request_id


@pytest.mark.parametrize("selector,code", [
    (None, "CURRICULUM_REQUIRED"),
    ({}, "CURRICULUM_REQUIRED"),
    ({"cohort": 2024, "major_code": "MOCK-A"}, "CURRICULUM_AMBIGUOUS"),
    ({"curriculum_id": "simulated-a-2024-a"}, "CURRICULUM_AMBIGUOUS"),
    ({"major_code": "MOCK-ABSENT"}, "CURRICULUM_NOT_FOUND"),
    ({**base, "program_track": "MOCK-ABSENT"}, "CURRICULUM_MISMATCH"),
])
def test_clarification(selector, code):
    response = client.post("/chat/turn", json={"message": "模拟请求", "curriculum": selector})
    assert response.status_code == 200
    result = ChatTurnResponse.model_validate(response.json())
    assert result.status == "clarify" and result.error.code == code
    assert result.curriculum is None and result.clarification and result.request_id
    assert result.plans == result.issues == []


def test_unique_partial_match():
    response = client.post("/chat/turn", json={"message": "模拟请求", "curriculum": {"cohort": 2025}})
    assert ChatTurnResponse.model_validate(response.json()).curriculum == catalog[1]


@pytest.mark.parametrize("body", ["{}", '{"message":[]}', '{"message":" "}', '{"message":'])
def test_invalid_requests(body):
    response = client.post("/chat/turn", content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    result = ChatTurnResponse.model_validate(response.json())
    assert result.status == "error" and result.error.code == "INVALID_REQUEST"
    assert result.request_id and result.source == "mock"


def test_existing_frontend_wire_fields():
    key = client.get("/curricula").json()[0]
    assert set(key) == set(base)
    response = client.post("/chat/turn", json={"message": "模拟请求", "curriculum": key})
    assert {"message", "coverage", "status", "plans", "issues", "curriculum"} <= response.json().keys()


def test_profile_scope():
    assert StudentProfile(student_id="mock-student", cohort=2024).curriculum is None
    with pytest.raises(ValidationError):
        StudentProfile(student_id="mock-student", cohort=2025, curriculum=catalog[0])


def test_delta_and_intent():
    delta = StateDelta(operation="REMOVE", target="constraints.early", expected_version=1)
    assert delta.value is None
    with pytest.raises(ValidationError):
        StateDelta(operation="UPDATE", target="constraints.early")
    for kind in ("CLARIFY", "SCENARIO_SIMULATION"):
        with pytest.raises(ValidationError):
            IntentResult(intent_type=kind, source="mock", prompt_version="mock-v1", state_delta=[delta])


def test_memory_and_plan_scope():
    data = dict(student_id="mock-student", created_at="2026-12-04T00:00:00Z")
    memory = Memory(**data, memory_id="mock-memory", category="fact", content="模拟",
                    source="mock", curriculum=catalog[0])
    assert memory.status == "pending"
    with pytest.raises(ValidationError):
        Memory(**data, memory_id="mock-memory", category="fact", content="模拟", source="mock")
    with pytest.raises(ValidationError):
        PlanVersion(**data, plan_id="mock-plan", status="confirmed", version=1)
    assert PlanVersion(**data, plan_id="mock-plan", status="simulation", version=1,
                       curriculum=catalog[0]).curriculum == catalog[0]


def test_sqlite_baseline_is_repeatable():
    sql = (Path(__file__).resolve().parents[1] / "db/migrations/001_d01_baseline.sql").read_text()
    with sqlite3.connect(":memory:") as db:
        db.executescript(sql)
        db.executescript(sql)
        assert db.execute("SELECT version, name FROM schema_migrations").fetchall() == [
            (1, "d01_baseline"),
        ]

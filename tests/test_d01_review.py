import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.app.contracts.v3 import (
    ChatContext, ChatTurnRequest, ChatTurnResponse, CreditAuditResult, CurriculumKey,
    CurriculumSelector, IntentResult, Memory, PlanVersion, RuleIssue, StateDelta, StudentProfile,
)
from backend.app.curriculum_resolver import resolve_curriculum
from backend.app.main import app
from scripts.d01_review import domain_schema, validate_response

ROOT = Path(__file__).resolve().parents[1]
KEY = CurriculumKey(cohort=2024, major_code="MOCK-A", program_track="TRACK-A",
                    curriculum_id="mock-a", curriculum_version="mock-v1")
PROFILE = StudentProfile(student_id="mock-student", cohort=KEY.cohort,
                         major_code=KEY.major_code, program_track=KEY.program_track, curriculum=KEY)
OWNER = {"student_id": PROFILE.student_id, "curriculum": KEY, "created_at": "2026-12-04T00:00:00Z"}


@pytest.mark.parametrize("field,value", [
    ("cohort", 2025), ("major_code", "MOCK-B"), ("program_track", "TRACK-B"),
    ("curriculum_version", "mock-v99"),
])
def test_same_id_conflict_never_falls_back(field, value):
    wrong_scope = CurriculumKey.model_validate({**KEY.model_dump(), field: value})
    alternative = wrong_scope.model_copy(update={"curriculum_id": "mock-alternative"})
    assert resolve_curriculum(wrong_scope, [KEY, alternative]) == (None, "CURRICULUM_MISMATCH")


def test_unselected_missing_and_nonexistent_track_are_distinct():
    no_track = KEY.model_copy(update={
        "major_code": "MOCK-NONE", "program_track": "none", "curriculum_id": "mock-none",
    })
    catalog = [KEY, no_track]
    identity = {"cohort": 2024, "major_code": "MOCK-A"}
    for selector in (CurriculumSelector(**identity), CurriculumSelector(**identity, program_track=None)):
        assert resolve_curriculum(selector, catalog) == (None, "PROGRAM_TRACK_REQUIRED")
    unknown = CurriculumSelector(**identity, program_track="DOES-NOT-EXIST")
    assert resolve_curriculum(unknown, catalog) == (None, "CURRICULUM_NOT_FOUND")
    explicit_none = CurriculumSelector(cohort=2024, major_code="MOCK-NONE", program_track="none")
    assert resolve_curriculum(explicit_none, catalog) == (no_track, None)
    assert resolve_curriculum(CurriculumSelector(), catalog) == (None, "CURRICULUM_REQUIRED")


def test_context_never_accepts_conflicting_profile_binding():
    assert ChatContext(request_id="review", profile=PROFILE, curriculum=KEY).profile == PROFILE
    wrong = KEY.model_copy(update={"curriculum_version": "mock-v2"})
    with pytest.raises(ValidationError, match="bound profile"):
        ChatContext(request_id="review", profile=PROFILE, curriculum=wrong)
    with pytest.raises(ValidationError, match="extra_forbidden"):
        ChatTurnRequest(message="模拟", student_id="client-supplied")


@pytest.mark.parametrize("data", [
    {"operation": "ADD", "target": "student_id", "value": "other"},
    {"operation": "UPDATE", "target": "constraints..early", "value": True},
    {"operation": "UPDATE", "target": "constraints.early"},
    {"operation": "UPDATE", "target": "constraints.early", "value": None},
    {"operation": "REMOVE", "target": "constraints.early", "value": False},
    {"operation": "CLARIFY", "expected_version": 1},
    *({"operation": "REMOVE", "target": "constraints.early", "expected_version": value}
      for value in (True, "1", 1.0, -1)),
])
def test_delta_rejects_unsafe_or_ambiguous_inputs(data):
    with pytest.raises(ValidationError):
        StateDelta.model_validate(data)


def test_delta_preserves_json_and_clarification_cannot_mutate():
    update = StateDelta(operation="UPDATE", target="constraints.early", value={"enabled": False},
                        expected_version=0)
    assert StateDelta.model_validate_json(update.model_dump_json()).value == {"enabled": False}
    removal = StateDelta(operation="REMOVE", target="constraints.early")
    assert removal.value is None and "value" not in removal.model_fields_set
    with pytest.raises(ValidationError, match="cannot propose a mutation"):
        IntentResult(intent_type="CLARIFY", needs_clarification=True, clarification_question="哪门课？",
                     state_delta=[removal], source="mock", prompt_version="mock-v1")


def test_memory_status_and_provenance():
    data = {**OWNER, "memory_id": "mock-memory", "content": "模拟内容"}
    assert Memory(**data, category="fact", source="mock").status == "pending"
    assert Memory(**data, category="simulation", source="user", status="deleted").status == "deleted"
    assert Memory(**data, category="fact", source="user", status="confirmed").status == "confirmed"
    for category, source in (("simulation", "user"), ("fact", "mock")):
        with pytest.raises(ValidationError, match="cannot be confirmed"):
            Memory(**data, category=category, source=source, status="confirmed")


@pytest.mark.parametrize("change", [
    {"version": True}, {"version": "1"}, {"version": 1.0}, {"version": 0},
    {"status": "active"}, {"student_id": None},
])
def test_plan_rejects_invalid_version_state_or_owner(change):
    data = {**OWNER, "plan_id": "mock-plan", "version": 1, "status": "draft"}
    with pytest.raises(ValidationError):
        PlanVersion.model_validate({**data, **change})


@pytest.mark.parametrize("override", [
    {"profile": PROFILE, "student_id": "other-student"},
    {"coverage": "VERIFIED"},
    {"plan": PlanVersion(**{**OWNER, "student_id": "other-student"}, plan_id="mock-plan",
                         version=1, status="draft")},
    {"status": "error", "curriculum": None, "error": {
        "code": "CURRICULUM_NOT_FOUND", "message": "模拟错误",
    }},
    {"status": "clarify", "curriculum": None, "clarification": "哪一个？", "error": {
        "code": "INVALID_REQUEST", "message": "模拟错误",
    }},
    {"intent": {"intent_type": "CLARIFY", "needs_clarification": True,
                "clarification_question": "哪门课？", "source": "mock", "prompt_version": "mock-v1"}},
    {"intent": {"intent_type": "SCENARIO_SIMULATION", "source": "mock", "prompt_version": "mock-v1"},
     "plan": PlanVersion(**OWNER, plan_id="mock-plan", version=1, status="confirmed")},
    {"memory_candidates": [Memory(**OWNER, memory_id="mock-memory", content="模拟内容",
                                 category="fact", source="user", status="confirmed")]},
])
def test_response_rejects_inconsistent_scope_status_or_mutation(override):
    data = {"request_id": "review", "status": "mock", "curriculum": KEY, "coverage": "PENDING",
            "message": "模拟响应", "student_id": PROFILE.student_id}
    with pytest.raises(ValidationError):
        ChatTurnResponse.model_validate({**data, **override})


def test_credit_audit_accepts_consistent_results():
    passing = RuleIssue(rule_id="r1", status="PASS", message="已修读")
    failing = RuleIssue(rule_id="r2", status="FAIL", message="未修读")
    unknown = RuleIssue(rule_id="r3", status="UNKNOWN", message="缺少修读记录")
    base = {"curriculum": KEY}
    verified = CreditAuditResult(**base, coverage="VERIFIED", rule_issues=[passing, failing],
                                  evidence_refs=["transcript-2024"], audited_at="2026-12-04T00:00:00Z")
    assert verified.coverage == "VERIFIED" and len(verified.rule_issues) == 2
    assert CreditAuditResult(**base, coverage="PENDING", unknown_reason="缺少修读记录").coverage == "PENDING"
    assert CreditAuditResult(**base, coverage="PENDING", rule_issues=[unknown]).coverage == "PENDING"
    partial = CreditAuditResult(**base, coverage="PARTIAL", rule_issues=[passing],
                                unknown_reason="部分学期成绩未导入")
    assert partial.coverage == "PARTIAL"


@pytest.mark.parametrize("data", [
    {"coverage": "VERIFIED", "rule_issues": [RuleIssue(rule_id="r1", status="PASS", message="ok")],
     "unknown_reason": "不该有"},
    {"coverage": "VERIFIED"},
    {"coverage": "PENDING", "rule_issues": [RuleIssue(rule_id="r1", status="PASS", message="ok")]},
    {"coverage": "PENDING"},
    {"coverage": "PARTIAL", "rule_issues": [RuleIssue(rule_id="r1", status="FAIL", message="ok")]},
    {"coverage": "UNKNOWN", "rule_issues": [RuleIssue(rule_id="r1", status="PASS", message="ok")]},
])
def test_credit_audit_rejects_inconsistent_coverage(data):
    with pytest.raises(ValidationError):
        CreditAuditResult(curriculum=KEY, **data)


def test_generated_schemas_and_http_examples_match_models():
    evidence = ROOT / "artifacts/contracts-v3-rc3"

    def load(path):
        return json.loads(path.read_text(encoding="utf-8"))

    schema = domain_schema()
    assert load(ROOT / "artifacts/contracts-v3-rc4/contracts-schema.json") == schema
    assert load(ROOT / "artifacts/contracts-v3-rc4/openapi.json") == app.openapi()
    for request_file in (ROOT / "artifacts/d01").glob("mock-*-request.json"):
        response_file = request_file.with_name(request_file.name.replace("-request", "-response"))
        if "error" in request_file.name:
            with pytest.raises(ValidationError):
                ChatTurnRequest.model_validate(load(request_file))
        else:
            ChatTurnRequest.model_validate(load(request_file))
        validate_response(schema, load(response_file))
    for record in load(evidence / "http-results.json"):
        if record["path"] == "/chat/turn":
            validate_response(schema, record["response"])
    for record in load(ROOT / "artifacts/d01-review/http-results.json"):
        if record["path"] == "/chat/turn":
            validate_response(schema, record["response"])

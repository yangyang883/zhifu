import json
from pathlib import Path
from typing import get_args

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ai import errors
from ai.adapters.to_v3 import project_to_v3
from ai.intent_schema import IntentResult as NativeIntent
from ai.provider import ModelResponse
from backend.app.contracts import v3
from backend.app.main import ai_error_response
from planning.contracts import RuleIssue as PlannerIssue
from scripts.d01_review import domain_schema
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
KEY = dict(cohort=2024, major_code="SIM-A", program_track="none",
           curriculum_id="sim-a", curriculum_version="v1")
BASE = dict(intent_type="PLAN_CREATE", source="mock", prompt_version="rc-test")
CASES = json.loads((ROOT / "ai/mock_intents.json").read_text(encoding="utf8"))["cases"]


def test_intent_enum_and_structured_entities():
    assert len(get_args(v3.IntentResult.model_fields["intent_type"].annotation)) == 13
    entities = {"target_credits": 16, "avoid_early": False, "course_codes": ["SIM-1"],
                "identity_candidates": [KEY], "goal": {"target_credits": 16}}
    assert v3.IntentResult(**BASE, entities=entities).model_dump()["entities"] == entities
    with pytest.raises(ValidationError):
        v3.IntentResult(**BASE, entities={"arbitrary": True})


@pytest.mark.parametrize("case", CASES, ids=[case["case_id"] for case in CASES])
def test_six_mock_projections(case):
    native = NativeIntent.model_validate(case["expected"])
    context = v3.ChatContext(request_id=native.request_id)
    projection = project_to_v3(native, context=context)
    assert projection.lossless
    public = v3.IntentResult.model_validate(projection.payload)
    assert public.request_id == native.request_id and public.prompt_version == native.prompt_version
    assert public.error_code == native.error_code and public.source == "mock"
    assert not public.state_delta and public.business_action is None
    if native.clarification:
        assert public.clarification_info.model_dump() == native.clarification.model_dump(mode="json")
    if native.goal:
        assert public.entities["goal"] == native.goal.model_dump(exclude_none=True)
    if native.identity_candidates:
        assert public.entities["identity_candidates"] == [
            candidate.model_dump(exclude_none=True) for candidate in native.identity_candidates
        ]
    for original, lifted in zip(native.constraints, public.constraints, strict=True):
        assert (lifted.key, lifted.params, lifted.action) == (original.key.value, original.params, original.action)
        assert (lifted.original_scope or lifted.scope) == original.scope.value
    if native.operation.value == "SWITCH_CURRICULUM":
        assert public.intent_type == "SWITCH_CURRICULUM" and public.needs_clarification
    if native.operation.value == "SIMULATE_CHANGE":
        assert public.read_only
        assert all(item.scope == "simulation" for item in public.constraints)


def test_typed_context_rejects_cross_student_session_version_and_future_turn():
    profile = dict(student_id="sim-a", cohort=2024, major_code="SIM-A", program_track="none", curriculum=KEY)
    base = dict(request_id="req", session_id="session", profile=profile, curriculum=KEY,
                turn_index=2, state_version=0,
                effective_state=[dict(key="credits", action="add", params={"value": 12}, scope="current_plan")])
    item = dict(student_id="sim-a", session_id="session", curriculum=KEY,
                turn_index=1, role="user", text="模拟历史")
    pending = {**item, "field": "version", "question": "请选择版本"}
    del pending["role"], pending["text"]
    assert v3.ChatContext(**base, recent_turns=[item], pending_clarification=pending).state_version == 0
    for override in ({"student_id": "sim-b"}, {"session_id": "other"},
                     {"curriculum": {**KEY, "curriculum_version": "v2"}}, {"turn_index": 2}):
        with pytest.raises(ValidationError):
            v3.ChatContext(**base, recent_turns=[{**item, **override}])
    with pytest.raises(ValidationError):
        v3.ChatContext(**base, recent_turns=[item] * 9)


def test_actions_goal_whitelist_and_simulation():
    assert v3.StateDelta(operation="UPDATE", target="goal.target_credits", value=22).value == 22
    for target in ("identity.cohort", "memory.id", "plan.id", "goal.anything"):
        with pytest.raises(ValidationError):
            v3.StateDelta(operation="UPDATE", target=target, value=22)
    with pytest.raises(ValidationError):
        v3.StateDelta(operation="UPDATE", target="goal.target_credits", value=True)
    with pytest.raises(ValidationError):
        v3.BusinessAction(action="CONFIRM_PLAN", target_id="plan")
    action = v3.BusinessAction(action="SWITCH_CURRICULUM", curriculum=KEY)
    assert v3.IntentResult(**{**BASE, "intent_type": action.action}, business_action=action)
    with pytest.raises(ValidationError):
        v3.IntentResult(**{**BASE, "intent_type": action.action}, business_action=action,
                        needs_clarification=True, clarification_question="还缺什么")
    with pytest.raises(ValidationError):
        v3.IntentResult(**{**BASE, "intent_type": "SCENARIO_SIMULATION"},
                        state_delta=[dict(operation="UPDATE", target="goal.target_credits", value=20)])


def test_qwen_metadata_uses_provider_and_is_required():
    native = NativeIntent.model_validate({"operation": "QUERY_CREDITS", "request_id": "rx",
                                          "source": "qwen", "model": "from-model-output",
                                          "prompt_version": "from-model-output"})
    server = v3.ChatContext(request_id="rx")
    with pytest.raises(ValueError):
        project_to_v3(native)
    record = ModelResponse("{}", "rx", "configured-model", "qwen", "")
    public = v3.IntentResult.model_validate(project_to_v3(
        native, context=server, execution=record, prompt_version="configured-prompt",
    ).payload)
    assert (public.request_id, public.model, public.prompt_version, public.confidence) == (
        "rx", "configured-model", "configured-prompt", None,
    )
    assert v3.ChatTurnResponse(request_id="rx", status="ok", source="qwen", curriculum=KEY,
                               coverage="PENDING", message="模拟测试", intent=public)
    with pytest.raises(ValidationError):
        v3.ChatTurnResponse(request_id="rx", status="ok", source="qwen", curriculum=KEY,
                            coverage="PENDING", message="模拟测试")


def test_coverage_evidence_and_planner_projection():
    assert v3.ChatTurnResponse.model_fields["coverage"].annotation is v3.CoverageStatus
    assert v3.CreditAuditResult.model_fields["coverage"].annotation is v3.CoverageStatus
    planner = PlannerIssue(rule_id="R1", code="TEST", status="UNKNOWN",
                           message="Missing evidence", evidence_level="UNKNOWN",
                           curriculum_id="sim-a", source_ref="synthetic:test")
    issue = planner.to_v3_rule_issue(v3.CurriculumKey(**KEY))
    assert (issue.source_ref, issue.unknown_reason, issue.verified_at) == (
        "synthetic:test", "Missing evidence", None,
    )
    with pytest.raises(ValidationError):
        v3.RuleIssue(rule_id="R1", status="PASS", message="ok", verified_at="2026-01-01T00:00:00Z")
    issue = v3.RuleIssue(rule_id="R1", status="PASS", message="ok", curriculum=KEY,
                         source_ref="synthetic:test", verified_at="2026-01-01T00:00:00Z")
    evidence = dict(curriculum=KEY, rule_issues=[issue], evidence_refs=["synthetic:test"],
                    audited_at="2026-01-01T00:00:00Z", coverage="VERIFIED")
    audit = v3.CreditAuditResult(**evidence)
    base = dict(request_id="rx", status="ok", curriculum=KEY, coverage="VERIFIED", message="fixture")
    assert v3.ChatTurnResponse(**base, source="system", audit=audit).coverage == "VERIFIED"
    with pytest.raises(ValidationError):
        v3.ChatTurnResponse(**base, source="mock", audit=audit)
    with pytest.raises(ValidationError):
        v3.CreditAuditResult(**evidence, simulated=True)


@pytest.mark.parametrize("code,http,public", [
    (errors.HTTP_ERROR, 502, "UPSTREAM_ERROR"),
    (errors.REQUEST_TIMEOUT, 504, "GATEWAY_TIMEOUT"),
    (errors.NO_CREDENTIAL, 503, "SERVICE_UNAVAILABLE"),
    (errors.SCHEMA_INVALID, 502, "UPSTREAM_SCHEMA_INVALID"),
    ("REQUEST_MISMATCH", 409, "CONTEXT_CONFLICT"),
    (errors.SCOPE_VIOLATION, 403, "FORBIDDEN"),
    (errors.CROSS_CURRICULUM, 409, "CURRICULUM_MISMATCH"),
    ("STATE_VERSION_CONFLICT", 409, "STATE_VERSION_CONFLICT"),
    (errors.AMBIGUOUS_INPUT, 200, "INTENT_CLARIFICATION_REQUIRED"),
])
def test_http_error_mapping_is_redacted(code, http, public):
    app = FastAPI()
    app.add_exception_handler(errors.AIError, ai_error_response)

    @app.get("/")
    def fail(request: Request):
        request.state.request_id = "server-request"
        raise errors.AIError(code, "private-internal-value", detail={"internal": "private-internal-value"})

    response = TestClient(app).get("/")
    assert response.status_code == http
    body = v3.ChatTurnResponse.model_validate(response.json())
    assert (body.source, body.request_id, body.error.code) == ("system", "server-request", public)
    assert "private-internal-value" not in response.text


def test_release_examples_validate_against_snapshot_and_models():
    examples = json.loads((ROOT / "artifacts/contracts-v3-rc1/examples.json").read_text(encoding="utf8"))
    schema = domain_schema()
    for name, payload in examples.items():
        getattr(v3, name).model_validate(payload)
        Draft202012Validator({**schema, "$ref": f"#/$defs/{name}"}).validate(payload)


@pytest.mark.parametrize("field", ["rule_id", "message"])
@pytest.mark.parametrize("blank", ["", " \t "])
def test_rule_issue_rejects_blank_identifiers_and_messages(field, blank):
    payload = {"rule_id": "R1", "status": "UNKNOWN", "message": "awaiting evidence"}
    payload[field] = blank
    with pytest.raises(ValidationError):
        v3.RuleIssue.model_validate(payload)

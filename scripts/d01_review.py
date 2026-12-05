"""Run against a locally started Uvicorn and record the D01 review evidence."""

import json
import argparse
from pathlib import Path
from uuid import UUID

import httpx
from jsonschema import Draft202012Validator
from pydantic.json_schema import models_json_schema

from backend.app.contracts import v3

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "artifacts/d01-review"
ORIGIN = "http://127.0.0.1:8765"
MODELS = (
    v3.StudentProfile, v3.CurriculumKey, v3.IntentResult, v3.StateDelta,
    v3.Memory, v3.PlanVersion, v3.ChatTurnResponse, v3.ChatTurnRequest,
    v3.ChatContext, v3.RuleIssue, v3.ErrorDetail, v3.CreditAuditResult,
    v3.CompletedCourseRecord,
)


def domain_schema():
    _, schema = models_json_schema(
        [(model, "validation") for model in MODELS], title="PathPilot V3 D01",
    )
    return schema


def validate_response(schema, payload):
    response_schema = {**schema, "$ref": "#/$defs/ChatTurnResponse"}
    Draft202012Validator(response_schema, format_checker=Draft202012Validator.FORMAT_CHECKER).validate(payload)
    return v3.ChatTurnResponse.model_validate(payload)


def verify_http():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    schema = domain_schema()
    records = []
    request_ids = set()
    with httpx.Client(base_url=ORIGIN, timeout=5, trust_env=False) as client:
        health = client.get("/health")
        assert health.status_code == 200 and health.json()["contract_version"] == "v3"
        records.append({"path": "/health", "http_status": health.status_code, "response": health.json()})
        curricula = client.get("/curricula")
        curricula.raise_for_status()
        key = v3.CurriculumKey.model_validate(curricula.json()[0]).model_dump()
        cases = [
            ("mock", key, 200, "mock", None),
            ("ambiguous", {"program_track": "standard"}, 200, "clarify", "CURRICULUM_AMBIGUOUS"),
            ("not-found", {"major_code": "SIMULATED-ABSENT"}, 200, "clarify", "CURRICULUM_NOT_FOUND"),
            ("conflict", {**key, "cohort": 2025}, 200, "clarify", "CURRICULUM_MISMATCH"),
            ("track-required", {**key, "program_track": None}, 200, "clarify", "PROGRAM_TRACK_REQUIRED"),
            ("invalid", key, 422, "error", "INVALID_REQUEST"),
            ("untrusted-student", key, 422, "error", "INVALID_REQUEST"),
        ]
        for name, selector, expected_http, expected_status, expected_code in cases:
            payload = {"message": [] if name == "invalid" else "模拟验收", "curriculum": selector}
            if name == "untrusted-student":
                payload["student_id"] = "simulated-client-assertion"
            response = client.post("/chat/turn", json=payload)
            assert response.status_code == expected_http
            parsed = validate_response(schema, response.json())
            assert parsed.status == expected_status and parsed.source == "mock"
            assert parsed.student_id is None
            assert (parsed.error.code if parsed.error else None) == expected_code
            assert UUID(parsed.request_id).version == 4 and parsed.request_id not in request_ids
            request_ids.add(parsed.request_id)
            records.append({
                "case": name, "path": "/chat/turn", "request": payload,
                "http_status": response.status_code, "response": response.json(),
            })
        openapi = client.get("/openapi.json")
        openapi.raise_for_status()

    for name, value in (
        ("http-results.json", records), ("contracts-schema.json", schema), ("openapi.json", openapi.json()),
    ):
        (EVIDENCE / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(records)} real HTTP cases passed, including 7 response schema validations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=EVIDENCE)
    parser.add_argument("--schemas-only", action="store_true")
    options = parser.parse_args()
    EVIDENCE = options.output
    if options.schemas_only:
        from backend.app.main import app

        EVIDENCE.mkdir(parents=True, exist_ok=True)
        for name, value in (("contracts-schema.json", domain_schema()), ("openapi.json", app.openapi())):
            (EVIDENCE / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        verify_http()

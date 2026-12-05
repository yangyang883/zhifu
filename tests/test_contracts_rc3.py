import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.app.contracts.v3 import ChatTurnResponse, CompletedCourseRecord, PlanVersion
from backend.app.db.connection import ConflictError, ScopeError, connect
from backend.app.db.importer import import_bundle
from backend.app.db.migration_runner import DEMO, apply_migration, migrate
from backend.app.db.repository import CourseRecordRepository, StagedCurriculumRepository
from backend.app.db.seed_demo import DEMO_KEYS
from backend.app.db.transactions import transaction
from planning.adapter import completed_input, planning_payload, prerequisite_input
from planning.contracts import (
    Course, CurriculumContext, PlanRequest, PlanResult, RelaxationSuggestion, ScenarioDiff,
)
from planning.hard_rules import _check_prerequisite_met
from planning.solver import solve

KEY = DEMO_KEYS[0]
REQUEST = PlanRequest(request_id="rc3", student_id="sim-a", curriculum=KEY,
                      candidate_courses=["C1", "C2"])
CONTEXT = CurriculumContext(curriculum=KEY, courses=[
    Course(course_code=code, course_name=code, credits=3, course_group="fixture",
           curriculum_id=KEY.curriculum_id)
    for code in REQUEST.candidate_courses
])
RESP = dict(request_id="rc3", student_id="sim-a", curriculum=KEY, status="mock",
            coverage="PENDING", message="Synthetic planning candidate")


def test_solver_response_preserves_details_and_scope():
    result = solve(REQUEST, CONTEXT)
    planning = planning_payload(result, REQUEST, scenario=ScenarioDiff(summary="Synthetic delta"))
    response = ChatTurnResponse(**RESP, planning=planning)
    parsed = ChatTurnResponse.model_validate_json(response.model_dump_json())
    candidate = parsed.planning.plan_candidates[0]
    assert candidate.soft_score_detail == planning.plan_candidates[0].soft_score_detail
    assert candidate.has_unknown and candidate.unknown_count
    assert candidate.hard_issues[0].code and candidate.hard_issues[0].evidence_level
    assert candidate.hard_issues[0].curriculum == KEY
    assert any(issue.course_codes for issue in candidate.hard_issues)
    assert parsed.planning.enumerated_count == result.enumerated_count
    assert parsed.planning.scenario_diff.summary == "Synthetic delta"
    for change in ({"student_id": "other"}, {"request_id": "other"},
                   {"curriculum": KEY.model_copy(update={"curriculum_version": "v2"})},
                   {"curriculum": KEY.model_copy(update={"cohort": 2025})}):
        with pytest.raises(ValidationError):
            ChatTurnResponse(**(RESP | change), planning=planning)
    version = PlanVersion(plan_id="p", student_id="sim-a", curriculum=KEY, version=1,
                          status="confirmed", created_at="2026-01-01T00:00:00Z")
    with pytest.raises(ValidationError):
        planning_payload(result, REQUEST, version=version)


def test_truncated_unknown_and_exhaustive_unsat_are_distinct():
    result = PlanResult(request_id="rc3", student_id="sim-a", curriculum=KEY, status="UNKNOWN",
                        truncated=True, enumerated_count=3, infeasibility_detail={
                            "status": "UNKNOWN", "summary": "Search incomplete", "truncated": True,
                            "enumerated_count": 3,
                        })
    payload = planning_payload(result, REQUEST)
    assert payload.truncated and payload.enumerated_count == 3
    assert payload.infeasibility.status == "UNKNOWN"
    with pytest.raises(ValidationError):
        type(payload).model_validate(payload.model_dump() | {"planning_status": "UNSAT"})
    suggestion = RelaxationSuggestion(suggestion_id="r", action_type="REMOVE_CANDIDATE_COURSE",
                                      description="Synthetic relaxation", verified_valid_candidate_count=1)
    result = PlanResult.model_validate(result.model_dump() | {
        "status": "UNSAT", "truncated": False,
        "infeasibility_detail": {"status": "UNSAT", "summary": "Exhaustive test"},
    })
    assert planning_payload(result, REQUEST, relaxations=[suggestion]).relaxations[0].suggestion_id == "r"


@pytest.mark.parametrize("status, expected", [("PASSED", "PASS"), ("FAILED", "FAIL"),
                                             ("IN_PROGRESS", "UNKNOWN")])
def test_completed_course_effect(status, expected):
    fields = dict(student_id="sim-a", curriculum=KEY, course_code="C0", confirmed=True,
                  source_type="USER_DECLARED")
    for invalid in ({}, {"completion_status": "UNKNOWN"}, {
        "completion_status": status, "source_type": "VERIFIED",
    }):
        with pytest.raises(ValidationError):
            CompletedCourseRecord.model_validate(fields | invalid)
    record = CompletedCourseRecord(**fields, completion_status=status)
    courses = completed_input([record], REQUEST)
    assert courses[0].source_type == "USER_DECLARED"
    context = CONTEXT.model_copy(update={"prerequisites": [prerequisite_rule(["C0"])]})
    request = REQUEST.model_copy(update={"completed_courses": courses})
    assert _check_prerequisite_met(["C1"], KEY.curriculum_id, request, context).status == expected


def prerequisite_rule(required_courses):
    from planning.contracts import PrerequisiteRule
    return PrerequisiteRule(rule_id="p1", course_code="C1", curriculum_id=KEY.curriculum_id,
                            required_courses=required_courses, evidence_state="VERIFIED")


def test_legacy_record_is_retained_but_only_explicit_status_reaches_planner(tmp_path):
    path = tmp_path / "legacy.sqlite"
    with connect(path) as db:
        assert migrate(db) == [1]
        assert apply_migration(db, 2, "demo_persistence", DEMO.read_text())
        db.execute("INSERT INTO demo_tracks VALUES (?, ?)", (KEY.major_code, KEY.program_track))
        db.execute("INSERT INTO curricula VALUES (1, ?, ?, ?, ?, ?, 1)", tuple(KEY.model_dump().values()))
        db.execute("INSERT INTO students(student_id, cohort, major_code, program_track, curriculum_fk)"
                   " VALUES ('sim-a', ?, ?, ?, 1)", (KEY.cohort, KEY.major_code, KEY.program_track))
        db.execute("INSERT INTO chat_sessions(student_id, session_id, curriculum_fk) VALUES ('sim-a','s',1)")
        db.execute("INSERT INTO course_records VALUES ('sim-a','s',1,'legacy','user',1)")
        db.commit()
        assert migrate(db, demo=True) == [3]
        repo = CourseRecordRepository(db)
        assert repo.list("sim-a", KEY)[0]["completion_status"] is None
        assert repo.completed("sim-a", KEY, include_simulated=True) == []
        with pytest.raises(ConflictError), transaction(db):
            db.execute("INSERT INTO course_records(student_id, session_id, curriculum_fk, "
                       "course_code, source) VALUES ('sim-a','s',1,'missing','user')")
        with transaction(db):
            repo.add("sim-a", "s", "C0", completion_status="FAILED", source="user", simulated=True)
        assert migrate(db, demo=True) == []
    with connect(path) as db:
        repo = CourseRecordRepository(db)
        assert repo.completed("sim-a", KEY) == []
        result, = repo.completed("sim-a", KEY, include_simulated=True)
        assert (result.completion_status, result.source_type) == ("FAILED", "SIMULATED")


def test_verified_empty_prerequisite_round_trip(tmp_path):
    fixture = b"synthetic fixture for official validation path"
    (tmp_path / "fixture.pdf").write_bytes(fixture)
    evidence = dict(file="fixture.pdf", page=1, excerpt="Fixture explicitly says no prerequisite",
                    extraction="manual", verification="verified")
    path = tmp_path / "bundle.json"
    rule = dict(rule_id="r", curriculum=KEY.model_dump(), course_code="C1",
                required_courses=[], evidence_state="VERIFIED", evidence=evidence)
    data = dict(schema_version=1, kind="official", sources=[
        dict(file="fixture.pdf", sha256=hashlib.sha256(fixture).hexdigest(), pages=1)
    ], curricula=[dict(key=KEY.model_dump(), major_name="Fixture", coverage="PARTIAL",
                       evidence=evidence, gaps=["Fixture lacks schedule"], rules=[],
                       courses=[dict(code="C1", name="Fixture", evidence=evidence)],
                       prerequisites=[rule])])
    database = tmp_path / "stage.sqlite"

    def save():
        path.write_text(json.dumps(data), encoding="utf8")

    save()
    with connect(database) as db:
        assert import_bundle(db, path, tmp_path)["records"][0]["result"] == "would_stage"
        assert not db.execute("SELECT name FROM sqlite_master").fetchall()
        assert import_bundle(db, path, tmp_path, apply=True)["records"][0]["result"] == "staged"
        assert import_bundle(db, path, tmp_path, apply=True)["records"][0]["result"] == "unchanged"
        rule["evidence"] = evidence | {"excerpt": "Distinct fixture evidence"}
        save()
        with pytest.raises(ConflictError):
            import_bundle(db, path, tmp_path, apply=True)
        rule["evidence"] = evidence
        rule["curriculum"] = DEMO_KEYS[-1].model_dump()
        save()
        with pytest.raises(ValueError, match="crosses curriculum"):
            import_bundle(db, path, tmp_path)
        rule["curriculum"] = KEY.model_dump()
        data["sources"] = []
        save()
        with pytest.raises(ValueError, match="Unknown source"):
            import_bundle(db, path, tmp_path)
    with connect(database) as db:
        repo = StagedCurriculumRepository(db)
        records = repo.prerequisites(KEY)
        assert json.loads(records[0].model_dump_json())["required_courses"] == []
        assert repo.prerequisites(DEMO_KEYS[-1]) == []
        with pytest.raises(ScopeError):
            prerequisite_input(records, CurriculumContext(curriculum=DEMO_KEYS[-1]))
        for items, expected in (
            (records, "PASS"), ([], "UNKNOWN"),
            ([records[0].model_copy(update={"evidence_state": "PENDING"})], "UNKNOWN"),
        ):
            context = CONTEXT.model_copy(update={"prerequisites": prerequisite_input(items, CONTEXT)})
            assert _check_prerequisite_met(["C1"], KEY.curriculum_id, REQUEST, context).status == expected


@pytest.mark.parametrize("level", ["COMPUTED", "SOURCE_BACKED", "USER_DECLARED", "UNKNOWN"])
def test_rule_evidence_levels_are_independent_of_coverage(level):
    from backend.app.contracts.v3 import RuleIssue
    issue = RuleIssue(rule_id="check", code="CHECK", status="UNKNOWN", message="awaiting proof",
                      course_codes=["C1"], evidence_level=level, unknown_reason="missing proof")
    assert issue.evidence_level == level
    for field in ("code", "rule_id", "message"):
        with pytest.raises(ValidationError):
            RuleIssue.model_validate(issue.model_dump() | {field: " "})


@pytest.mark.parametrize("channel", ["mock", "qwen", "system", "user"])
def test_processing_channel_is_not_a_verified_completed_source(channel):
    fields = dict(student_id="sim-a", curriculum=KEY, course_code="C1",
                  completion_status="PASSED", confirmed=True)
    with pytest.raises(ValidationError):
        CompletedCourseRecord(**fields, source_type=channel)
    verified = CompletedCourseRecord(**fields, source_type="VERIFIED", source_ref="school-record:fixture")
    assert verified.source_type == "VERIFIED"


def test_unconfirmed_declaration_does_not_filter_candidate():
    from planning.validators import validate_plan_input

    record = CompletedCourseRecord(student_id="sim-a", curriculum=KEY, course_code="C1",
                                   completion_status="PASSED", source_type="USER_DECLARED")
    request = REQUEST.model_copy(update={"completed_courses": completed_input([record], REQUEST)})
    validation = validate_plan_input(request, CONTEXT)
    assert "C1" in validation.filtered_candidates
    assert "completed_course:C1" not in validation.verified_data_items


def test_published_examples_validate():
    from backend.app.contracts.v3 import ChatTurnRequest
    from scripts.d01_review import domain_schema, validate_response

    path = Path(__file__).resolve().parents[1]
    examples = json.loads((path / "artifacts/contracts-v3-rc3/examples.json").read_text(encoding="utf8"))
    ChatTurnRequest.model_validate(examples["mock_chat_request"])
    assert validate_response(domain_schema(), examples["synthetic_planning_response"]).planning

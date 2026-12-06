import hashlib
import json
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.app.contracts.v3 import CompletedCourseRecord
from backend.app.credit_totals import recognized_credit_totals
from backend.app.db.connection import ConflictError, connect
from backend.app.db.course_prereq_sample import CoursePrereqSample, stage_sample
from backend.app.db.import_validation import ImportBundle
from backend.app.db.importer import import_bundle
from backend.app.db.repository import StagedCurriculumRepository
from backend.app.db.seed_demo import DEMO_KEYS
from planning.adapter import completed_input, prerequisite_input
from planning.contracts import Course, CurriculumContext, PlanRequest
from planning.hard_rules import _check_prerequisite_met

KEY = DEMO_KEYS[0]


def test_sample_staging_rollback_on_second_group_conflict(tmp_path):
    def group(year):
        return dict(cohort=year, source_file=f"{year}/fixture.txt", total_courses=1,
                    coverage=dict(total=1, has_prereq=0, explicit_none=0, unmentioned=1),
                    courses=[dict(course_code="SYN", course_name="Synthetic", prereq_status="UNMENTIONED",
                                  required_courses=None, evidence_state="PENDING", evidence=None)])

    initial = dict(version="synthetic", note="synthetic", cohorts={"2025": group("2025")})
    db_path = tmp_path / "data.sqlite"
    with connect(db_path) as db:
        raw = json.dumps(initial).encode()
        assert stage_sample(db, raw)["groups"][0]["result"] == "would_stage"
        assert db.total_changes == 0
        stage_sample(db, raw, apply=True)
        expanded = {**initial, "cohorts": {"2024": group("2024"), **initial["cohorts"]}, "note": "modified"}
        with pytest.raises(ConflictError):
            stage_sample(db, json.dumps(expanded).encode(), apply=True)
        assert db.execute("SELECT count(*) FROM curriculum_import_stage").fetchone()[0] == 1
        assert StagedCurriculumRepository(db).prerequisites(KEY) == []
    with connect(db_path) as db:
        assert stage_sample(db, raw, apply=True)["groups"][0]["result"] == "unchanged"

    initial["cohorts"]["2025"]["courses"][0]["required_courses"] = []
    with pytest.raises(ValidationError, match="UNMENTIONED"):
        CoursePrereqSample.model_validate(initial)


def test_v2_file_round_trip_and_planner(tmp_path):
    source = b"synthetic evidence fixture"
    (tmp_path / "synthetic.pdf").write_bytes(source)
    evidence = dict(file="synthetic.pdf", page=1, excerpt="Synthetic explicit evidence",
                    extraction="manual", verification="verified")

    def rule(code, status, required, state="VERIFIED", proof=evidence):
        return dict(rule_id=code, curriculum=KEY.model_dump(), course_code=code, course_name=code,
                    prereq_status=status, required_courses=required, evidence_state=state, evidence=proof)

    codes = ("A", "B", "C", "D", "E", "P")
    rules = [rule("A", "HAS_PREREQ", ["P"]), rule("B", "EXPLICIT_NONE", []),
             rule("C", "UNMENTIONED", None, "PENDING", None),
             rule("E", "HAS_PREREQ", ["P"], "PARTIAL",
                  {**evidence, "excerpt": "Synthetic unresolved alternative", "verification": "pending"})]
    bundle = dict(schema_version=2, kind="official",
                  sources=[dict(file="synthetic.pdf", sha256=hashlib.sha256(source).hexdigest(), pages=1)],
                  curricula=[dict(key=KEY.model_dump(), major_name="Synthetic", evidence=evidence,
                                   coverage="PARTIAL", rules=[], gaps=["Synthetic fixture"],
                                   courses=[dict(code=code, name=code, evidence=evidence) for code in codes],
                                   prerequisites=rules)])
    payload = tmp_path / "bundle.json"
    payload.write_text(json.dumps(bundle), encoding="utf-8")
    db_path = tmp_path / "formal.sqlite"
    with connect(db_path) as db:
        assert import_bundle(db, payload, tmp_path, apply=True)["records"][0]["result"] == "staged"
    with connect(db_path) as db:
        records = StagedCurriculumRepository(db).prerequisites(KEY)
    assert {r.course_code: r.required_courses for r in records} == {"A": ["P"], "B": [], "C": None, "E": ["P"]}
    request = PlanRequest(request_id="fixture", student_id="synthetic", curriculum=KEY)
    context = CurriculumContext(curriculum=KEY, courses=[
        Course(course_code=code, course_name=code, credits=3, course_group="fixture",
               curriculum_id=KEY.curriculum_id) for code in codes
    ])
    context.prerequisites = prerequisite_input(records, context)

    def status(code, req=request, ctx=context):
        return _check_prerequisite_met([code], KEY.curriculum_id, req, ctx).status

    for state, expected in (("PASSED", "PASS"), ("FAILED", "FAIL"), ("IN_PROGRESS", "UNKNOWN")):
        record = completed("P", state)
        scoped_request = request.model_copy(update={"completed_courses": completed_input([record], request)})
        assert status("A", scoped_request) == expected
    assert [status(code) for code in "BCDE"] == ["PASS", "UNKNOWN", "UNKNOWN", "UNKNOWN"]
    missing_catalog = context.model_copy(update={"courses": context.courses[:-1]})
    missing_catalog.prerequisites = prerequisite_input(records, missing_catalog)
    assert status("A", ctx=missing_catalog) == "UNKNOWN"
    rules[2]["required_courses"] = []
    with pytest.raises(ValidationError, match="UNMENTIONED"):
        ImportBundle.model_validate(bundle)


def completed(code, state):
    return CompletedCourseRecord(student_id="synthetic", curriculum=KEY, course_code=code,
                                 completion_status=state, source_type="VERIFIED",
                                 confirmed=True, source_ref="synthetic-school-record")


def test_recognized_credits_do_not_sum_retakes_or_failed_courses():
    records = [completed("A", "PASSED"), completed("A", "PASSED"), completed("A", "IN_PROGRESS"),
               completed("B", "IN_PROGRESS"), completed("B", "IN_PROGRESS"), completed("C", "FAILED"),
               completed("D", "PASSED")]
    assert recognized_credit_totals(
        records, student_id="synthetic", curriculum=KEY, recognized_credits={"A": 3, "B": 2.5, "C": 4},
    ) == (Decimal(3), Decimal("2.5"))


def test_published_data_schemas_match_models():
    root = Path(__file__).resolve().parents[1] / "artifacts/course-prereq-integration"
    for name, model in (("course-prereq-sample-v1", CoursePrereqSample), ("curriculum-import-v2", ImportBundle)):
        assert json.loads((root / f"{name}.schema.json").read_text(encoding="utf-8")) == model.model_json_schema()

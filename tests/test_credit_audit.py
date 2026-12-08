import json
from pathlib import Path

import jsonschema
import pytest

from backend.app.audit import audit_credit
from backend.app.contracts.v3 import CreditAuditResult

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "data" / "curriculum_target.json"
SCHEMA = ROOT / "data" / "curriculum-structured" / "schema.json"


@pytest.fixture(scope="module")
def bundle():
    return json.loads(TARGET.read_text(encoding="utf-8"))


def _curriculum(bundle, curriculum_id):
    for c in bundle["curricula"]:
        if c["key"]["curriculum_id"] == curriculum_id:
            return c
    raise AssertionError(f"missing curriculum {curriculum_id}")


def _issue(result, prefix):
    for i in result.rule_issues:
        if i.rule_id.startswith(prefix):
            return i
    raise AssertionError(f"missing rule {prefix}: {[i.rule_id for i in result.rule_issues]}")


def test_bundle_matches_import_schema(bundle):
    jsonschema.validate(bundle, json.loads(SCHEMA.read_text(encoding="utf-8")))


def test_audit_passes_when_requirements_met(bundle):
    c = _curriculum(bundle, "uibe-2024-120102-none")
    codes = [x["code"] for x in c["courses"]]
    result = audit_credit(c, codes, practice_credits=28)
    assert isinstance(result, CreditAuditResult)
    assert _issue(result, "grad-course_credits").status == "PASS"
    assert _issue(result, "grad-practice_credits").status == "PASS"
    assert _issue(result, "grad-min_total_credits").status == "PASS"
    # 通识课程未完整列入本培养方案课程目录，分类规则应显式 UNKNOWN，而不是判通过
    assert _issue(result, "cat-通识课程").status == "UNKNOWN"
    assert result.coverage == "PARTIAL"


def test_audit_fails_when_total_credits_short(bundle):
    c = _curriculum(bundle, "uibe-2025-080910T-none")
    codes = [x["code"] for x in c["courses"]]
    result = audit_credit(c, codes, practice_credits=28)
    issue = _issue(result, "grad-min_total_credits")
    assert issue.status == "FAIL"
    assert "尚差" in issue.message


def test_external_credits_can_close_the_gap(bundle):
    c = _curriculum(bundle, "uibe-2024-080910T-none")
    codes = [x["code"] for x in c["courses"]]
    short = audit_credit(c, codes, practice_credits=28)
    base = sum(float(x["credits"] or 0) for x in c["courses"])
    gap = 170 - (base + 28)
    assert gap > 0
    assert _issue(short, "grad-min_total_credits").status == "FAIL"
    result = audit_credit(c, codes, practice_credits=28, external_credits=gap)
    assert _issue(result, "grad-min_total_credits").status == "PASS"


def test_missing_practice_credits_yields_unknown(bundle):
    c = _curriculum(bundle, "uibe-2025-080910T-none")
    codes = [x["code"] for x in c["courses"]]
    result = audit_credit(c, codes)
    assert _issue(result, "grad-practice_credits").status == "UNKNOWN"
    assert _issue(result, "grad-min_total_credits").status == "UNKNOWN"
    assert result.coverage == "PARTIAL"


def test_unmapped_course_is_reported_not_ignored(bundle):
    c = _curriculum(bundle, "uibe-2025-080910T-none")
    result = audit_credit(c, ["XXX999"], practice_credits=28)
    issue = _issue(result, "audit-completed-courses")
    assert issue.status == "UNKNOWN"
    assert issue.code == "UNKNOWN_COURSE"
    assert "XXX999" in issue.course_codes


def test_prereq_rules():
    c = {
        "key": {
            "cohort": 2024,
            "major_code": "050201",
            "program_track": "none",
            "curriculum_id": "uibe-2024-050201-none",
            "curriculum_version": "1",
        },
        "coverage": "VERIFIED",
        "courses": [
            {"code": "ENG186", "name": "英语听说", "credits": 2, "category": "专业课程"},
            {"code": "ENG184", "name": "英语写作", "credits": 2, "category": "专业课程"},
        ],
        "rules": [],
        "prerequisites": [{
            "rule_id": "prereq-ENG186",
            "target_course": {"code": "ENG186"},
            "required_courses": [{"code": "ENG184"}],
            "evidence_state": "VERIFIED",
            "evidence": {"file": "2024/05_英语学院.pdf", "page": 13},
        }],
        "gaps": [],
    }
    fail = audit_credit(c, ["ENG186"])
    assert _issue(fail, "prereq-ENG186").status == "FAIL"
    assert "ENG184" in _issue(fail, "prereq-ENG186").course_codes

    ok = audit_credit(c, ["ENG186", "ENG184"])
    assert _issue(ok, "prereq-ENG186").status == "PASS"

    untouched = audit_credit(c, ["ENG184"])
    assert not [i for i in untouched.rule_issues if i.rule_id.startswith("prereq-")]

    staged = c["prerequisites"][0]
    staged.update(course_code="ENG186", curriculum=c["key"], required_courses=["ENG184"],
                  prereq_status="HAS_PREREQ")
    del staged["target_course"]
    assert _issue(audit_credit(c, ["ENG186", "ENG184"]), "prereq-ENG186").status == "PASS"
    assert _issue(audit_credit(c, ["ENG186"]), "prereq-ENG186").status == "FAIL"
    staged.update(required_courses=[], prereq_status="EXPLICIT_NONE")
    assert _issue(audit_credit(c, ["ENG186"]), "prereq-ENG186").status == "PASS"
    staged.update(required_courses=None, prereq_status="UNMENTIONED", evidence_state="PENDING", evidence=None)
    assert _issue(audit_credit(c, ["ENG186"]), "prereq-ENG186").status == "UNKNOWN"
    staged["curriculum"] = c["key"] | {"curriculum_version": "other"}
    with pytest.raises(ValueError, match="different curriculum"):
        audit_credit(c, ["ENG186"])

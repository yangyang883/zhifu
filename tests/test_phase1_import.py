import json
from contextlib import closing
from pathlib import Path

import pytest

from backend.app.contracts.v3 import CurriculumKey
from backend.app.db.connection import ConflictError, connect
from backend.app.db.importer import import_bundle
from backend.app.db.repository import StagedCurriculumRepository

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/curriculum-source"
SAMPLE = ROOT / "data/course_prereq.sample.json"
ENGLISH_SAMPLE = ROOT / "data/course_prereq.english.sample.json"


@pytest.mark.parametrize(
    ("sample", "curriculum_count", "course_count", "stated_prerequisites"),
    [
        pytest.param(SAMPLE, 11, 752, 0, id="information-school"),
        pytest.param(ENGLISH_SAMPLE, 6, 641, 34, id="legacy-english-school"),
    ],
)
def test_phase1_file_database(tmp_path, sample, curriculum_count, course_count, stated_prerequisites):
    database = tmp_path / "stage.sqlite"
    with connect(database) as connection:
        first = import_bundle(connection, sample, SOURCE, apply=True)
        assert [r["result"] for r in first["records"]] == ["staged"] * curriculum_count

    with connect(database) as connection:
        repeat = import_bundle(connection, sample, SOURCE, apply=True)
        assert [r["result"] for r in repeat["records"]] == ["unchanged"] * curriculum_count
        repository = StagedCurriculumRepository(connection)
        keys = [CurriculumKey.model_validate(r["key"]) for r in repeat["records"]]
        rows = [rule for key in keys for rule in repository.prerequisites(key)]
        assert {key.cohort for key in keys} == {2024, 2025}
        assert len(rows) == course_count
        assert sum(rule.required_courses is not None for rule in rows) == stated_prerequisites
        assert repository.prerequisites(keys[0].model_copy(update={"curriculum_version": "missing"})) == []

        raw = json.loads(sample.read_bytes())
        raw["curricula"][0]["key"]["curriculum_version"] = "rollback-test"
        raw["curricula"][1]["gaps"].append("Causes a conflict after the first insert")
        changed = tmp_path / "changed.json"
        changed.write_text(json.dumps(raw), encoding="utf-8")
        with pytest.raises(ConflictError, match="Staged content conflicts"):
            import_bundle(connection, changed, SOURCE, apply=True)
        assert connection.execute("SELECT count(*) FROM curriculum_import_stage").fetchone()[0] == curriculum_count


def test_information_sample_preserves_official_scope_and_unknown_prerequisites():
    raw = json.loads(SAMPLE.read_text(encoding="utf-8"))
    assert len(raw["curricula"]) == 11
    assert {source["file"] for source in raw["sources"]} == {
        "2024/09_信息学院本科培养方案.pdf",
        "2025/09_人工智能与数据科学学院本科培养方案.pdf",
    }
    counts = {2024: 0, 2025: 0}
    for curriculum in raw["curricula"]:
        key = curriculum["key"]
        assert key["major_code"] in {"080910T", "080717T", "080907T", "110209W", "120102"}
        assert curriculum["coverage"] == "PARTIAL"
        assert curriculum["prerequisites"] == []
        coverage = curriculum["prereq_coverage"]
        assert coverage == {
            "total": curriculum["course_count"], "has_prereq": 0,
            "explicit_none": 0, "unmentioned": curriculum["course_count"],
        }
        counts[key["cohort"]] += curriculum["course_count"]
        for course in curriculum["courses"]:
            assert course["catalog_evidence_state"] == "VERIFIED"
            assert course["catalog_evidence"]["page"] > 0
            assert course["prereq_status"] == "UNMENTIONED"
            assert course["required_courses"] is None
            assert course["prereq_evidence_state"] == "PENDING"
            assert course["prereq_evidence"] is None
            assert course["rule_id"] is None
    assert counts == {2024: 385, 2025: 367}


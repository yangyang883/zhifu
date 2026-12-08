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


def test_phase1_file_database(tmp_path):
    database = tmp_path / "stage.sqlite"
    with connect(database) as connection:
        first = import_bundle(connection, SAMPLE, SOURCE, apply=True)
        assert [r["result"] for r in first["records"]] == ["staged"] * 6

    with connect(database) as connection:
        repeat = import_bundle(connection, SAMPLE, SOURCE, apply=True)
        assert [r["result"] for r in repeat["records"]] == ["unchanged"] * 6
        repository = StagedCurriculumRepository(connection)
        keys = [CurriculumKey.model_validate(r["key"]) for r in repeat["records"]]
        rows = [rule for key in keys for rule in repository.prerequisites(key)]
        assert {key.cohort for key in keys} == {2024, 2025}
        assert len(rows) == 641
        assert sum(rule.required_courses is not None for rule in rows) == 34
        assert repository.prerequisites(keys[0].model_copy(update={"curriculum_version": "missing"})) == []

        raw = json.loads(SAMPLE.read_bytes())
        raw["curricula"][0]["key"]["curriculum_version"] = "rollback-test"
        raw["curricula"][1]["gaps"].append("Causes a conflict after the first insert")
        changed = tmp_path / "changed.json"
        changed.write_text(json.dumps(raw), encoding="utf-8")
        with pytest.raises(ConflictError, match="Staged content conflicts"):
            import_bundle(connection, changed, SOURCE, apply=True)
        assert connection.execute("SELECT count(*) FROM curriculum_import_stage").fetchone()[0] == 6


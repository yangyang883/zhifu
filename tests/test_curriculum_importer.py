import hashlib
import json

import pytest

from backend.app.db.connection import ConflictError, connect
from backend.app.db.importer import import_bundle


@pytest.fixture
def bundle(tmp_path):
    source = b"synthetic evidence"
    (tmp_path / "fixture.pdf").write_bytes(source)
    path = tmp_path / "bundle.json"
    evidence = dict(file="fixture.pdf", page=1, excerpt="fixture",
                    extraction="manual", verification="pending")
    key = dict(cohort=2024, major_code="TEST", program_track="none",
               curriculum_id="TEST-2024", curriculum_version="1")
    return path, dict(schema_version=1, kind="synthetic", sources=[
        dict(file="fixture.pdf", sha256=hashlib.sha256(source).hexdigest(), pages=1)
    ], curricula=[dict(key=key, major_name="Test", evidence=evidence, coverage="PENDING",
                       courses=[], rules=[], gaps=["fixture gap"])])


def write(bundle):
    path, payload = bundle
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_dry_run_and_idempotent_apply(tmp_path, bundle):
    path = write(bundle)
    with connect(":memory:") as db:
        assert import_bundle(db, path, tmp_path)["records"][0]["result"] == "would_stage"
        assert not db.execute("SELECT name FROM sqlite_master").fetchall()
        assert import_bundle(db, path, tmp_path, apply=True)["records"][0]["result"] == "staged"
        assert import_bundle(db, path, tmp_path, apply=True)["records"][0]["result"] == "unchanged"
        bundle[1]["kind"] = "official"
        import_bundle(db, write(bundle), tmp_path, apply=True)
        assert db.execute("SELECT count(*) FROM curriculum_import_stage").fetchone()[0] == 2


@pytest.mark.parametrize("invalid", ["source", "version", "hash", "page", "coverage"])
def test_rejects_invalid_bundle(tmp_path, bundle, invalid):
    _, payload = bundle
    curriculum = payload["curricula"][0]
    if invalid == "source":
        payload["sources"] = []
    elif invalid == "version":
        del curriculum["key"]["curriculum_version"]
    elif invalid == "hash":
        payload["sources"][0]["sha256"] = "0" * 64
    elif invalid == "page":
        curriculum["evidence"]["page"] = 2
    else:
        curriculum["coverage"] = "VERIFIED"
    with connect(":memory:") as db, pytest.raises(ValueError):
        import_bundle(db, write(bundle), tmp_path, apply=True)


def test_late_conflict_rolls_back(tmp_path, bundle):
    import copy

    with connect(":memory:") as db:
        import_bundle(db, write(bundle), tmp_path, apply=True)
        records = bundle[1]["curricula"]
        first = copy.deepcopy(records[0])
        first["key"]["curriculum_version"] = "2"
        records[0]["gaps"] = ["changed content"]
        records.insert(0, first)
        with pytest.raises(ConflictError):
            import_bundle(db, write(bundle), tmp_path, apply=True)
        assert db.execute("SELECT count(*) FROM curriculum_import_stage").fetchone()[0] == 1

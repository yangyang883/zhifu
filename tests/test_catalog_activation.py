import pytest

from backend.app.business_http import TARGET_KEY, initialize_dev
from backend.app.catalog_activation import activate_catalog, catalog_binding_status, migrate_catalog_activation
from backend.app.contracts.v3 import StudentProfile
from backend.app.db.connection import ScopeError, connect
from backend.app.db.migration_runner import migrate, migrate_conversation, migrate_memory_lifecycle
from backend.app.db.repository import CurriculumRepository, StudentRepository
from backend.app.db.seed_demo import DEMO_KEYS, seed_demo
from backend.app.db.transactions import transaction
from backend.app.plan_candidates import migrate_candidates


def test_legacy_binding_upgrade_reopen_and_rollback(tmp_path):
    database = tmp_path / "legacy.sqlite"
    with connect(database) as db:
        migrate(db, demo=True)
        migrate_conversation(db)
        migrate_memory_lifecycle(db)
        migrate_candidates(db)
        seed_demo(db)
        curricula = CurriculumRepository(db)
        with transaction(db, immediate=True):
            curricula.register_demo_track(TARGET_KEY.major_code, TARGET_KEY.program_track)
            key_id = curricula.add(TARGET_KEY)
            StudentRepository(db).add(StudentProfile(student_id="workflow-demo", cohort=2024,
                major_code=TARGET_KEY.major_code, program_track=TARGET_KEY.program_track, curriculum=TARGET_KEY))
            db.execute("INSERT INTO official_catalog_bindings VALUES (?)", (key_id,))
        historic = tuple(tuple(row) for row in db.execute("SELECT * FROM student_memory ORDER BY memory_id"))
        assert historic and all(row[-2] for row in historic)
        assert migrate_catalog_activation(db)
        assert not migrate_catalog_activation(db)
        assert catalog_binding_status(db, TARGET_KEY, key_id) is False

    initialize_dev(database, phase2=True)
    initialize_dev(database, phase2=True)
    with connect(database) as db:
        assert catalog_binding_status(db, TARGET_KEY, key_id) is True
        assert catalog_binding_status(db, DEMO_KEYS[0], CurriculumRepository(db).find(DEMO_KEYS[0])["id"]) is None
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("SELECT simulated FROM curricula WHERE id=?", (key_id,)).fetchone()[0] == 1
        assert tuple(tuple(row) for row in db.execute("SELECT * FROM student_memory ORDER BY memory_id")) == historic
        with pytest.raises(ScopeError, match="activation scope"):
            with transaction(db, immediate=True):
                activate_catalog(db, DEMO_KEYS[0])
        with pytest.raises(ScopeError, match="content changed"):
            with transaction(db, immediate=True):
                db.execute("""UPDATE curriculum_import_stage SET payload=payload || ' '
                              WHERE json_extract(payload,'$.curriculum.key.curriculum_id')=?""",
                           (TARGET_KEY.curriculum_id,))
                assert catalog_binding_status(db, TARGET_KEY, key_id) is False
                activate_catalog(db, TARGET_KEY)
        assert catalog_binding_status(db, TARGET_KEY, key_id) is True

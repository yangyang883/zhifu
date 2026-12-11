"""Activation of the approved Phase 2 catalogs for scoped preference handling."""
import hashlib
import json
from functools import lru_cache

from .contracts.v3 import CurriculumKey
from .db.connection import ScopeError
from .db.importer import _canonical
from .db.migration_runner import ROOT, apply_migration

@lru_cache(maxsize=1)
def approved_catalog():
    bundle = json.loads((ROOT / "data/curriculum_target.json").read_bytes())
    sources = {row["file"]: row for row in bundle["sources"]}
    return {_canonical(row["key"]): (row["evidence"]["file"], sources[row["evidence"]["file"]])
            for row in bundle["curricula"] if row["evidence"]["verification"] == "verified"}


def migrate_catalog_activation(db):
    path = ROOT / "db/demo_migrations/007_catalog_activation.sql"
    return apply_migration(db, 7, "catalog_activation", path.read_text(encoding="utf-8"))


def _stage(db, key):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='curriculum_import_stage'").fetchone() is None:
        return None
    return db.execute("""SELECT payload FROM curriculum_import_stage
                         WHERE kind='official' AND curriculum_key=?""",
                      (_canonical(key.model_dump(mode="json")),)).fetchone()


def activate_catalog(db, key):
    if not db.in_transaction:
        raise ScopeError("Catalog activation requires a transaction")
    approved = approved_catalog().get(_canonical(key.model_dump(mode="json")))
    if approved is None:
        raise ScopeError("Curriculum is outside the approved Phase 2 activation scope")
    row = _stage(db, key)
    if row is None:
        raise ScopeError("No official staged catalog is available")
    data = json.loads(row["payload"])
    curriculum = data["curriculum"]
    source = curriculum["evidence"]["file"]
    if (CurriculumKey.model_validate(curriculum["key"]) != key or source != approved[0]
            or curriculum["evidence"]["verification"] != "verified" or data["sources"].get(source) != approved[1]):
        raise ScopeError("Catalog activation evidence does not match the approved curriculum")
    from .db.repository import CurriculumRepository

    key_id = CurriculumRepository(db)._require(key)
    digest = hashlib.sha256(row["payload"].encode()).hexdigest()
    db.execute("INSERT OR IGNORE INTO official_catalog_bindings VALUES (?)", (key_id,))
    changed = db.execute(
        """INSERT INTO official_catalog_evidence (curriculum_fk, payload_sha256) VALUES (?, ?)
           ON CONFLICT(curriculum_fk) DO UPDATE SET payload_sha256=excluded.payload_sha256
           WHERE official_catalog_evidence.payload_sha256=excluded.payload_sha256""",
        (key_id, digest),
    )
    if changed.rowcount != 1:
        raise ScopeError("Activated catalog content changed under the same version")


def catalog_binding_status(db, key, key_id):
    """Return None for a legacy/demo registration, False for an invalid activation."""
    migrated = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone() and db.execute(
        "SELECT 1 FROM schema_migrations WHERE version=7 AND name='catalog_activation'"
    ).fetchone()
    if not migrated:
        return None
    binding = db.execute("SELECT e.payload_sha256 FROM official_catalog_bindings b LEFT JOIN official_catalog_evidence e USING(curriculum_fk) WHERE b.curriculum_fk=?",
                         (key_id,)).fetchone()
    if binding is None:
        return None
    row = _stage(db, key)
    return row is not None and binding[0] == hashlib.sha256(row["payload"].encode()).hexdigest()

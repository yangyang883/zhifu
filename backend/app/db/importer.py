"""Validate and stage a structured curriculum bundle without activating it."""
import argparse
import hashlib
import json
from pathlib import Path

from .connection import ConflictError, connect
from .import_validation import ImportBundle
from .transactions import transaction
from .phase1 import PHASE1, phase1_bundle

TABLE = """
CREATE TABLE IF NOT EXISTS curriculum_import_stage (
    kind TEXT NOT NULL,
    curriculum_key TEXT NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (kind, curriculum_key)
)
"""


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def import_bundle(connection, bundle_path, source_root, *, apply=False):
    raw = Path(bundle_path).read_bytes()
    decoded = json.loads(raw)
    bundle = (phase1_bundle(decoded) if isinstance(decoded, dict) and decoded.get('schema_version') == PHASE1
              else ImportBundle.model_validate_json(raw))
    root = Path(source_root).resolve()
    sources = {}
    for source in bundle.sources:
        path = (root / source.file).resolve()
        if source.file in sources or not path.is_relative_to(root) or not path.is_file():
            raise ValueError(f"Duplicate, missing or out-of-scope source: {source.file}")
        with path.open("rb") as stream:
            digest = hashlib.sha256(stream.read()).hexdigest()
        if digest != source.sha256:
            raise ValueError(f"Source hash mismatch: {source.file}")
        sources[source.file] = source

    records = {}
    for curriculum in bundle.curricula:
        key = _canonical(curriculum.key.model_dump(mode="json"))
        if key in records:
            raise ValueError(f"Duplicate curriculum key: {key}")
        for items, field in ((curriculum.courses, "code"), (curriculum.rules, "rule_id"),
                             (curriculum.prerequisites, "rule_id")):
            if len({getattr(item, field) for item in items}) != len(items):
                raise ValueError(f"Duplicate {field} in {key}")
        if (curriculum.key.program_track == "none") != (curriculum.track_name is None):
            raise ValueError(f"Track dictionary entry does not match curriculum key: {key}")
        codes = {course.code for course in curriculum.courses}
        for rule in curriculum.prerequisites:
            if rule.curriculum != curriculum.key:
                raise ValueError(f"Prerequisite crosses curriculum scope: {rule.rule_id}")
            if not {rule.course_code, *(rule.required_courses or ())} <= codes:
                raise ValueError(f"Unknown course in prerequisite: {rule.rule_id}")
            if bundle.kind == "synthetic" and rule.evidence_state == "VERIFIED":
                raise ValueError("Synthetic imports cannot claim official prerequisite verification")
        evidence = [curriculum.evidence]
        evidence.extend(item.evidence for item in (*curriculum.courses, *curriculum.rules, *curriculum.prerequisites)
                        if item.evidence is not None)
        used = {}
        for entry in evidence:
            source = sources.get(entry.file)
            if source is None or entry.page > source.pages:
                raise ValueError(f"Unknown source or out-of-range page: {entry.file}:{entry.page}")
            used[entry.file] = source.model_dump(mode="json")
        if curriculum.coverage == "PARTIAL" and (
            bundle.kind != "official" or not any(e.verification == "verified" for e in evidence)
        ):
            raise ValueError("PARTIAL requires verified official evidence")
        data = curriculum.model_dump(mode="json")
        for item in data["courses"]:
            for field in ("hours", "course_note"):
                if item[field] is None:
                    del item[field]
        evidence_rows = [data["evidence"]]
        evidence_rows.extend(item["evidence"] for field in ("courses", "rules", "prerequisites")
                             for item in data[field] if item["evidence"] is not None)
        for item in evidence_rows:
            for field in ("source_id", "txt_file", "txt_line"):
                if item[field] is None:
                    del item[field]
        data["courses"].sort(key=lambda course: course["code"])
        data["rules"].sort(key=lambda rule: rule["rule_id"])
        # Empty legacy bundles keep their existing canonical bytes and remain idempotent.
        if data["prerequisites"]:
            if bundle.schema_version == 1:
                for rule in data["prerequisites"]:
                    rule.pop("prereq_status", None)
                    rule.pop("course_name", None)
            data["prerequisites"].sort(key=lambda rule: rule["rule_id"])
        else:
            data.pop("prerequisites", None)
        data["gaps"].sort()
        records[key] = _canonical({"curriculum": data, "sources": used})

    report = {"mode": "apply" if apply else "dry-run", "kind": bundle.kind, "records": []}
    with transaction(connection, immediate=apply):
        if apply:
            connection.execute(TABLE)
        stage_exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='curriculum_import_stage'"
        ).fetchone()
        for key, payload in records.items():
            existing = connection.execute(
                "SELECT payload FROM curriculum_import_stage WHERE kind=? AND curriculum_key=?",
                (bundle.kind, key),
            ).fetchone() if stage_exists else None
            if existing and existing[0] != payload:
                raise ConflictError(f"Staged content conflicts for curriculum key {key}")
            if apply and existing is None:
                connection.execute(
                    "INSERT INTO curriculum_import_stage VALUES (?, ?, ?)",
                    (bundle.kind, key, payload),
                )
            report["records"].append({
                "key": json.loads(key),
                "result": "unchanged" if existing else "staged" if apply else "would_stage",
                "gaps": json.loads(payload)["curriculum"]["gaps"],
            })
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle")
    parser.add_argument("--source-root", required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    database = Path(args.db)
    read_only = not args.apply and database.exists()
    if read_only:
        path = database.resolve().as_uri() + "?mode=ro"
    else:
        path = database if args.apply else ":memory:"
    with connect(path, uri=read_only) as connection:
        print(json.dumps(import_bundle(connection, args.bundle, args.source_root, apply=args.apply),
                         ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

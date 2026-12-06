"""Validate and stage the unbound course prerequisite extract."""
import argparse
import json
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import Field, model_validator

from .connection import ConflictError, connect
from .import_validation import Record, Text
from .importer import TABLE, _canonical
from .transactions import transaction

SCHEMA_VERSION = "course-prereq-sample-v1"
STAGE_KIND = "unbound-course-prereq"


class SampleEvidence(Record):
    source_file: Text
    page: int | None = Field(gt=0)
    line: int = Field(gt=0)


class SampleCourse(Record):
    course_code: Text
    course_name: Text
    prereq_status: Literal["HAS_PREREQ", "EXPLICIT_NONE", "UNMENTIONED"]
    required_courses: list[Text] | None
    evidence_state: Literal["VERIFIED", "PARTIAL", "PENDING"]
    evidence: SampleEvidence | None

    @model_validator(mode="after")
    def check_prerequisites(self):
        required = self.required_courses
        if self.prereq_status == "UNMENTIONED":
            if required is not None or self.evidence_state != "PENDING" or self.evidence is not None:
                raise ValueError("UNMENTIONED requires null references and PENDING without evidence")
            return self
        if required is None or bool(required) != (self.prereq_status == "HAS_PREREQ"):
            raise ValueError("Prerequisite status does not match the reference array")
        if self.course_code in required or len(set(required)) != len(required):
            raise ValueError("Self references and repeated prerequisites are invalid")
        if self.evidence_state == "VERIFIED" and (self.evidence is None or self.evidence.page is None):
            raise ValueError("VERIFIED requires a PDF page locator")
        if self.prereq_status == "EXPLICIT_NONE" and self.evidence_state != "VERIFIED":
            raise ValueError("EXPLICIT_NONE requires explicit verified evidence")
        return self


class SampleCoverage(Record):
    total: int = Field(ge=0)
    has_prereq: int = Field(ge=0)
    explicit_none: int = Field(ge=0)
    unmentioned: int = Field(ge=0)


class SampleCohort(Record):
    cohort: Literal["2024", "2025"]
    source_file: Text
    total_courses: int = Field(ge=0)
    coverage: SampleCoverage
    courses: list[SampleCourse]

    @model_validator(mode="after")
    def check_group(self):
        path = PurePosixPath(self.source_file)
        if (len(path.parts) != 2 or path.parts[0] != self.cohort or path.suffix != ".txt"
                or "\\" in self.source_file or ":" in self.source_file):
            raise ValueError("Expected a cohort-relative TXT path")
        counts = Counter(row.prereq_status.lower() for row in self.courses)
        counts["total"] = len(self.courses)
        if self.total_courses != len(self.courses) or self.coverage.model_dump() != {
            name: counts[name] for name in SampleCoverage.model_fields
        }:
            raise ValueError("Declared coverage does not match the rows")
        if any(row.evidence and row.evidence.source_file != self.source_file for row in self.courses):
            raise ValueError("Row evidence cites a different source")
        return self


class CoursePrereqSample(Record):
    version: Text
    note: Text
    cohorts: dict[Literal["2024", "2025"], SampleCohort] = Field(min_length=1)

    @model_validator(mode="after")
    def check_cohorts(self):
        if any(cohort != group.cohort for cohort, group in self.cohorts.items()):
            raise ValueError("Cohort key does not match its group")
        return self


def stage_sample(connection, raw: bytes, *, apply=False):
    sample = CoursePrereqSample.model_validate_json(raw)
    original = json.loads(raw)
    report = {"schema_version": SCHEMA_VERSION, "groups": [], "activation": "BLOCKED",
              "missing_key_fields": ["major_code", "program_track", "curriculum_id", "curriculum_version"]}
    with transaction(connection, immediate=apply):
        if apply:
            connection.execute(TABLE)
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='curriculum_import_stage'"
        ).fetchone()
        for cohort, group in sample.cohorts.items():
            key = _canonical([SCHEMA_VERSION, sample.version, cohort, group.source_file])
            pdf = str(PurePosixPath(group.source_file).with_suffix(".pdf"))
            payload = _canonical({
                "version": original["version"], "note": original["note"], "group": original["cohorts"][cohort],
                "source": {"text_file": group.source_file, "pdf_candidate": pdf},
            })
            previous = connection.execute(
                "SELECT payload FROM curriculum_import_stage WHERE kind=? AND curriculum_key=?",
                (STAGE_KIND, key),
            ).fetchone() if exists else None
            if previous is not None and previous[0] != payload:
                raise ConflictError(f"Sample content conflicts for {key}")
            if apply and previous is None:
                connection.execute("INSERT INTO curriculum_import_stage VALUES (?, ?, ?)", (STAGE_KIND, key, payload))
            codes = Counter(row.course_code for row in group.courses)
            report["groups"].append({
                "cohort": cohort, "rows": len(group.courses), "unique_codes": len(codes),
                "duplicates": sorted(code for code, count in codes.items() if count > 1),
                "missing_references": sorted({(row.course_code, ref) for row in group.courses
                                              for ref in row.required_courses or () if ref not in codes}),
                "status": group.coverage.model_dump(),
                "evidence_states": Counter(row.evidence_state for row in group.courses),
                "pdf_candidate": pdf, "text_file": group.source_file,
                "result": "unchanged" if previous else "staged" if apply else "would_stage",
            })
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    read_only = not args.apply and args.db.exists()
    database = args.db.resolve().as_uri() + "?mode=ro" if read_only else args.db if args.apply else ":memory:"
    with connect(database, uri=read_only) as connection:
        print(json.dumps(stage_sample(connection, args.sample.read_bytes(), apply=args.apply),
                         ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

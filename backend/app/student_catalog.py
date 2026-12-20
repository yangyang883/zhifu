"""Verified, additive course-table metadata for student self-review."""
import json
import re
from functools import lru_cache

from .audit_workflow import DATA, source_matches


@lru_cache(maxsize=1)
def supplement():
    path = DATA / "student_catalog.json"
    return json.loads(path.read_bytes()) if path.exists() else {"cohorts": [], "curricula": [], "sources": []}


def expanded_common(cohort):
    row = next((r for r in supplement()["cohorts"] if r["cohort"] == cohort), None)
    return row if row and source_matches(row["source"]["file"], row["source"]["sha256"]) else None


def program_metadata(key):
    row = next((r for r in supplement()["curricula"] if r["key"] == key.model_dump()), None)
    if not row:
        return {"modules": [], "course_groups": {}, "categories": {}}
    files = {m["evidence"]["file"] for m in row["modules"]}
    sources = {s["file"]: s["sha256"] for s in supplement()["sources"]}
    if any(not source_matches(f, sources.get(f)) for f in files):
        return {"modules": [], "course_groups": {}, "categories": {}}
    return row


def enrich_catalog(key, catalog):
    groups = program_metadata(key)["course_groups"]
    common = expanded_common(key.cohort)
    result = {code: dict(row, group=groups.get(code) or row.get("group", "")) for code, row in catalog.items()}
    for row in (common or {}).get("courses", []):
        result.setdefault(row["code"], row)
        if row["code"] in result and result[row["code"]].get("category") != "专业课程":
            # Professional applicability takes precedence over school-wide elective membership.
            result[row["code"]] = dict(result[row["code"]], group=row["group"])
    return result


def matches_module(course, module):
    group = re.sub(r"\s+|课程|课|基础", "", course.get("group") or "")
    name = re.sub(r"\s+|课程|课|基础", "", module["name"])
    if course.get("category") != module["category"]:
        return False
    if name == "其他选修通识":
        return "选修通识" in group and not any(t in group for t in ("美育", "劳动", "艺术"))
    if name == "美育":
        return "选修通识" in group and any(t in group for t in ("美育", "艺术"))
    if name == "经管法":
        return "经管法" in group
    if name == "信息技术":
        return "信息技术" in group
    return bool(name and name in group)

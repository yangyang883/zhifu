"""Convert the scoped member 2 Phase 1 extract to the staging protocol."""
from .import_validation import ImportBundle

PHASE1 = "contracts-v3.0-rc3-candidate"


def phase1_bundle(raw):
    if raw["schema_version"] != PHASE1 or raw["is_simulated"] is not False:
        raise ValueError("Expected a real Phase 1 curriculum extract")

    def evidence(item, state):
        if item is None:
            return None
        return {
            **item, "extraction": "extracted",
            "verification": "verified" if state == "VERIFIED" else "pending",
        }

    curricula = []
    for group in raw["curricula"]:
        if group["is_simulated"] is not False or not group["courses"]:
            raise ValueError("Expected a nonempty real catalog")
        courses, prerequisites = [], []
        for row in group["courses"]:
            if row["is_simulated"] is not False:
                raise ValueError("Simulated course in official extract")
            code, name = row["course_code"], row["course_name"]
            courses.append(dict(
                code=code, name=name, credits=row["credits"], hours=row["hours"],
                suggested_term=row["suggested_term"], category=row["course_group"],
                course_note=row["course_note"],
                evidence=evidence(row["catalog_evidence"], row["catalog_evidence_state"]),
            ))
            prerequisites.append(dict(
                rule_id=row["rule_id"] or f"unmentioned:{code}", curriculum=group["key"],
                course_code=code, course_name=name, prereq_status=row["prereq_status"],
                required_courses=row["required_courses"], evidence_state=row["prereq_evidence_state"],
                evidence=evidence(row["prereq_evidence"], row["prereq_evidence_state"]),
            ))
        listed = {rule["rule_id"]: {k: v for k, v in rule.items() if k != "curriculum"}
                  for rule in group["prerequisites"]}
        stated = {
            row["rule_id"]: dict(
                rule_id=row["rule_id"], course_code=row["course_code"],
                required_courses=row["required_courses"], evidence_state=row["prereq_evidence_state"],
                evidence=row["prereq_evidence"],
            )
            for row in group["courses"] if row["rule_id"]
        }
        if listed != stated or len(listed) != len(group["prerequisites"]):
            raise ValueError(f"Inconsistent prerequisite records for {group['key']}")
        if len(courses) != group["course_count"]:
            raise ValueError(f"Inconsistent course count for {group['key']}")
        curricula.append(dict(
            key=group["key"], major_name=group["major_name"], track_name=group.get("track_name"),
            evidence=courses[0]["evidence"], coverage=group["coverage"], courses=courses,
            prerequisites=prerequisites, rules=group["rules"], gaps=group["gaps"],
        ))
    return ImportBundle.model_validate(dict(
        schema_version=2, kind="official", curricula=curricula,
        sources=[{k: s[k] for k in ("file", "sha256", "pages")} for s in raw["sources"]],
    ))


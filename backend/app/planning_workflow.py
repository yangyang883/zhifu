"""Build a scoped solver request from a persisted conversation and staged data."""
import json
from pathlib import Path

from planning.adapter import completed_input, planning_payload, prerequisite_input
from planning.contracts import Course, CurriculumContext, PlanRequest, SoftPreferences
from planning.relaxation import suggest_relaxations
from planning.solver import solve

from .contracts.v3 import RuleIssue
from .db.repository import CourseRecordRepository, StagedCurriculumRepository


def planning_workflow(db, context, intent, state, *, synthetic_catalog=None, audit=None):
    key = context.curriculum
    repo = StagedCurriculumRepository(db)
    staged = repo.payload(key)
    simulation = intent.source == "mock" or intent.intent_type == "SCENARIO_SIMULATION"
    if synthetic_catalog is not None and synthetic_catalog.curriculum == key:
        catalog = synthetic_catalog
        simulation = True
    else:
        courses = [
            Course(course_code=row["code"], course_name=row["name"], credits=row["credits"],
                   course_group=row["category"], curriculum_id=key.curriculum_id,
                   evidence_state="VERIFIED" if row["evidence"]["verification"] == "verified" else "PENDING",
                   source_ref=f"{row['evidence']['file']}#page={row['evidence']['page']}",
                   is_simulated=False)
            for row in (staged or {}).get("courses", [])
            if row.get("credits") is not None and row.get("category")
        ]
        catalog = CurriculumContext(curriculum=key, courses=courses, is_simulated=False,
                                    catalog_evidence_state=(staged or {}).get("coverage", "PENDING"))
        catalog = catalog.model_copy(update={"prerequisites": prerequisite_input(repo.prerequisites(key), catalog)})

    preferences = {item.key: item.params.get("value", True)
                   for item in context.effective_state if item.scope == "long_term"}
    for name in ("avoid_early_class", "avoid_friday"):
        if f"constraints.{name}" in state:
            preferences[name] = state[f"constraints.{name}"].get("value", True)
    request = PlanRequest(
        request_id=context.request_id, student_id=context.student_id, curriculum=key,
        candidate_courses=[course.course_code for course in catalog.courses],
        is_simulated=simulation,
        soft_preferences=SoftPreferences(
            target_credits=state.get("goal.target_credits"),
            avoid_early_morning=state.get("preferences.avoid_early_morning", preferences.get("avoid_early_class", False)),
            prefer_free_friday=state.get("preferences.prefer_free_friday", preferences.get("avoid_friday", False)),
        ),
    )
    records = CourseRecordRepository(db).completed(context.student_id, key, include_simulated=simulation)
    request = request.model_copy(update={"completed_courses": completed_input(records, request)})
    result = solve(request, catalog)
    if audit is not None:
        if audit.curriculum != request.curriculum:
            raise ValueError("Audit belongs to a different curriculum")
        if audit.unknown_reason:
            result = result.model_copy(update={"warnings": [*result.warnings, audit.unknown_reason]})
    relaxations = suggest_relaxations(request, catalog) if result.status == "UNSAT" else []
    return planning_payload(result, request, relaxations=relaxations)


def audit_unavailable(key):
    return RuleIssue(rule_id="graduation-audit", status="UNKNOWN", curriculum=key,
                     code="AUDIT_UNAVAILABLE", evidence_level="UNKNOWN",
                     message="缺少适用的毕业规则审核服务，无法核定毕业条件。",
                     unknown_reason="CREDIT_AUDIT_SERVICE_MISSING")


def demo_catalog():
    path = Path(__file__).resolve().parents[2] / "planning/fixtures/plan_2024_cs.json"
    return CurriculumContext.model_validate(json.loads(path.read_bytes())["context"])

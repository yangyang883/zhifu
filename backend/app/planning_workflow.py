"""Build a scoped solver request from a persisted conversation and staged data."""
import json
from pathlib import Path

from planning.adapter import completed_input, planning_payload, prerequisite_input
from planning.contracts import Course, CurriculumContext, HardConstraints, PlanRequest, ScenarioChange, SoftPreferences
from planning.relaxation import suggest_relaxations
from planning.solver import solve
from planning.scenario import simulate_scenario
from .db.connection import ScopeError

from .contracts.v3 import RuleIssue
from .db.repository import CourseRecordRepository, StagedCurriculumRepository


def planning_workflow(db, context, intent, state, *, synthetic_catalog=None, audit=None, change=None):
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
    bounds = state.get("constraints.credit_bounds", {})
    target = preferences.get("target_credits")
    if type(target) not in (int, float) or not 0 <= target <= 40:
        target = None
    early = preferences.get("avoid_early_morning", preferences.get("avoid_early_class"))
    friday = preferences.get("prefer_free_friday", preferences.get("avoid_friday"))
    categories = state.get("preferences.preferred_course_groups", preferences.get("preferred_course_groups"))
    catalog_groups = {course.course_group for course in catalog.courses}
    omit = set(state.get("advice.omit", ()))
    candidate_scope = set(state.get("constraints.candidate_scope", ()))
    if omit.intersection(state.get("constraints.course_selection",{}).get("required_courses",[])):
        raise ScopeError("Required course already passed or in progress")
    request = PlanRequest(
        request_id=context.request_id, student_id=context.student_id, curriculum=key,
        candidate_courses=[course.course_code for course in catalog.courses
                           if course.course_code not in omit
                           and (not candidate_scope or course.course_code in candidate_scope)],
        is_simulated=simulation,
        hard_constraints=HardConstraints(**bounds, credit_bounds_is_hard=bool(bounds),
                                         **state.get("constraints.course_selection", {})),
        soft_preferences=SoftPreferences(
            target_credits=state.get("goal.target_credits", target),
            preferred_course_groups=[group for group in categories if isinstance(group, str) and group in catalog_groups]
            if isinstance(categories, list) else [],
            avoid_early_morning=state.get("preferences.avoid_early_morning", early is True),
            prefer_free_friday=state.get("preferences.prefer_free_friday", friday is True),
        ),
    )
    records = CourseRecordRepository(db).completed(context.student_id, key, include_simulated=simulation and intent.source == "mock")
    request = request.model_copy(update={"completed_courses": completed_input(records, request)})
    order = tuple(dict.fromkeys(c for c in state.get("advice.goal_courses", ()) if c in request.candidate_courses))
    gaps = frozenset(g for g in state.get("advice.gap_groups", ()) if g in catalog_groups)
    diff = None
    if intent.intent_type == "SCENARIO_SIMULATION":
        if change is None:
            goal = intent.entities.get("goal") or {}
            scenario_target = goal.get("target_credits")
            if type(scenario_target) not in (int, float) or not 0 <= scenario_target <= 40:
                raise ScopeError("This scenario requires an explicit supported credit target")
            change = ScenarioChange(change_type="UPDATE_TARGET_CREDITS", target_credits=scenario_target)
        scenario = simulate_scenario(request, catalog, change, goal_order=order, gap_groups=gaps)
        result, diff = scenario.simulated_result, scenario.diff
    else:
        result = (solve(request, catalog, goal_courses=frozenset(order), goal_order=order, gap_groups=gaps)
                  if order or gaps else solve(request, catalog))
    if audit is not None:
        if audit.curriculum != request.curriculum:
            raise ValueError("Audit belongs to a different curriculum")
        if audit.unknown_reason:
            result = result.model_copy(update={"warnings": [*result.warnings, audit.unknown_reason]})
    relaxations = suggest_relaxations(request, catalog) if result.status == "UNSAT" and diff is None else []
    payload = planning_payload(result, request, relaxations=relaxations, scenario=diff)
    return validate_candidates(payload, request, catalog)


def validate_candidates(payload, request, catalog):
    from math import fsum, isclose
    credits = {c.course_code: c.credits for c in catalog.courses}
    hard = request.hard_constraints
    for candidate in payload.plan_candidates:
        codes = candidate.course_codes
        total = fsum(credits[c] for c in codes if c in credits)
        if (not getattr(candidate, "valid", True) or not codes or len(codes) != len(set(codes)) or set(codes) - credits.keys()
                or set(getattr(hard, "required_courses", ())) - set(codes)
                or set(getattr(hard, "excluded_courses", ())) & set(codes)
                or set(codes) - set(getattr(request, "candidate_courses", codes))
                or not isclose(total, candidate.total_credits, abs_tol=1e-8)
                or (hard.credit_bounds_is_hard and (
                    hard.max_credits is not None and total > hard.max_credits
                    or hard.min_credits is not None and total < hard.min_credits))):
            return payload.model_copy(update=dict(plan_candidates=[], planning_status="UNKNOWN",
                infeasibility=None, scenario_diff=None, relaxations=[],
                warnings=["候选课程或学分边界复核未通过，本轮未发布方案。"]))
    return payload


def audit_unavailable(key):
    return RuleIssue(rule_id="graduation-audit", status="UNKNOWN", curriculum=key,
                     code="AUDIT_UNAVAILABLE", evidence_level="UNKNOWN",
                     message="缺少适用的毕业规则审核服务，无法核定毕业条件。",
                     unknown_reason="CREDIT_AUDIT_SERVICE_MISSING")


def demo_catalog():
    path = Path(__file__).resolve().parents[2] / "planning/fixtures/plan_2024_cs.json"
    return CurriculumContext.model_validate(json.loads(path.read_bytes())["context"])

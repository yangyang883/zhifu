"""Reference bridge for trusted planner invocations and curriculum-scoped inputs."""
from backend.app.contracts.v3 import PlanningResultPayload
from backend.app.db.connection import ScopeError
from planning.contracts import CompletedCourse, PrerequisiteRule


def completed_input(records, request):
    for record in records:
        if record.student_id != request.student_id or record.curriculum != request.curriculum:
            raise ScopeError("Completed course does not belong to the planning request")
    return [
        CompletedCourse(
            course_code=record.course_code, completion_status=record.completion_status,
            source_type=record.source_type, confirmed=record.confirmed,
            curriculum_id=record.curriculum.curriculum_id,
        )
        for record in records
        if request.is_simulated or record.source_type != "SIMULATED"
    ]


def prerequisite_input(records, context):
    for record in records:
        if record.curriculum != context.curriculum:
            raise ScopeError("Prerequisite does not belong to the planning context")
    catalog = {course.course_code for course in context.courses
               if course.curriculum_id == context.curriculum.curriculum_id}
    return [
        PrerequisiteRule(
            rule_id=record.rule_id, course_code=record.course_code,
            required_courses=record.required_courses, curriculum_id=record.curriculum.curriculum_id,
            evidence_state=(record.evidence_state if set(record.required_courses) <= catalog else "PENDING"),
            source_ref=f"{record.evidence.file}#page={record.evidence.page}",
        )
        for record in records if record.required_courses is not None
    ]


def planning_payload(result, request, *, version=None, relaxations=(), scenario=None):
    if (result.request_id, result.student_id, result.curriculum) != (
        request.request_id, request.student_id, request.curriculum
    ):
        raise ScopeError("Solver result does not belong to the planning request")
    if (request.is_simulated or scenario is not None) and not result.is_simulated:
        raise ScopeError("Simulated request requires a simulated result")
    candidates = []
    for candidate in result.candidates:
        payload = candidate.model_dump()
        payload["hard_issues"] = [issue.to_v3_rule_issue(request.curriculum)
                                  for issue in candidate.hard_issues]
        candidates.append(payload)
    return PlanningResultPayload(
        request_id=request.request_id, student_id=request.student_id, curriculum=request.curriculum,
        plan_version=version, is_simulated=result.is_simulated, plan_candidates=candidates,
        planning_status=result.status, truncated=result.truncated,
        enumerated_count=result.enumerated_count, errors=[
            issue.to_v3_rule_issue(request.curriculum) for issue in result.errors
        ],
        warnings=result.warnings,
        infeasibility=(result.infeasibility_detail.model_dump()
                       if result.infeasibility_detail is not None else None),
        relaxations=[suggestion.model_dump() for suggestion in relaxations],
        scenario_diff=scenario.model_dump() if scenario is not None else None,
    )

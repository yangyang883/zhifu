"""智辅（PathPilot）Mock 规划求解器（D1）。

职责：
- 接收 PlanRequest 与 CurriculumContext，先执行基础方案键与输入校验；
- 对合法请求固定返回两个课程组合明显不同的模拟候选方案（MOCK-A、MOCK-B）；
- 保证同一输入多次调用结果完全一致（编号、课程顺序、内容均稳定）；
- 所有结果显式携带 label="MOCK" 与 is_simulated=True，避免与真实求解混淆。
"""

from __future__ import annotations

from planning.contracts import (
    CurriculumContext,
    PlanCandidate,
    PlanRequest,
    PlanResult,
    resolve_completed_course_map,
)
from planning.hard_rules import check_hard_constraints, summarize_hard_issues
from planning.validators import validate_plan_input


def _build_two_distinct_combos(
    filtered_candidates: list[str],
    context: CurriculumContext,
    completed_codes: set[str],
) -> tuple[list[str], list[str]]:
    """根据过滤后的待选课程确定性地构造两组明显不同的模拟课程组合。"""
    count = len(filtered_candidates)
    if count >= 3:
        # 方案 A 取前半部分（至少 2 门），方案 B 取后半部分，保证两套组合明显不同
        mid = max(2, (count + 1) // 2)
        combo_a = filtered_candidates[:mid]
        combo_b = filtered_candidates[1:]
        if combo_a == combo_b:
            combo_b = filtered_candidates[-2:]
        return combo_a, combo_b

    if count == 2:
        # 仅有 2 门待选时，方案 A 取全部 2 门，方案 B 取首门课程以保证组合不同
        return list(filtered_candidates), [filtered_candidates[0]]

    # 仅有 1 门待选时，尝试从当前方案其余未修课程中补充一门构造差异组合，否则方案 B 留空
    only_code = filtered_candidates[0]
    other_codes = [
        c.course_code
        for c in context.courses
        if c.curriculum_id == context.curriculum.curriculum_id
        and c.course_code != only_code
        and c.course_code not in completed_codes
    ]
    if other_codes:
        return [only_code], [only_code, other_codes[0]]
    return [only_code], []


def solve_mock(
    request: PlanRequest,
    context: CurriculumContext,
) -> PlanResult:
    """D1 空骨架 Mock 求解器入口。

    不会修改传入的 request 与 context。
    """
    validation = validate_plan_input(request, context)
    if not validation.is_valid:
        return PlanResult(
            request_id=request.request_id,
            student_id=request.student_id,
            curriculum=request.curriculum,
            status="INVALID",
            candidates=[],
            errors=validation.errors,
            warnings=validation.warnings,
            is_simulated=True,
        )

    catalog_by_code = {
        c.course_code: c
        for c in context.courses
        if c.curriculum_id == context.curriculum.curriculum_id
    }
    completed_codes = {
        code
        for code, comp in resolve_completed_course_map(request.completed_courses).items()
        if comp.completion_status == "PASSED"
        and not (comp.source_type == "USER_DECLARED" and not comp.confirmed)
    }

    combo_a, combo_b = _build_two_distinct_combos(
        validation.filtered_candidates,
        context,
        completed_codes,
    )

    candidates: list[PlanCandidate] = []
    for suffix, course_codes in (("A", combo_a), ("B", combo_b)):
        hard_issues = check_hard_constraints(course_codes, request, context)
        valid, has_unknown, unknown_count = summarize_hard_issues(hard_issues)
        total_credits = round(
            sum(catalog_by_code[c].credits for c in course_codes if c in catalog_by_code),
            2,
        )
        evidence_refs = sorted(
            {
                issue.source_ref
                for issue in hard_issues
                if issue.source_ref
            }
        )
        candidates.append(
            PlanCandidate(
                candidate_id=f"{request.request_id}-MOCK-{suffix}",
                course_codes=course_codes,
                total_credits=total_credits,
                valid=valid,
                has_unknown=has_unknown,
                unknown_count=unknown_count,
                hard_issues=hard_issues,
                soft_score=None,
                evidence_refs=evidence_refs,
                label="MOCK",
                is_simulated=True,
            )
        )

    return PlanResult(
        request_id=request.request_id,
        student_id=request.student_id,
        curriculum=request.curriculum,
        candidates=candidates,
        errors=[],
        warnings=validation.warnings,
        is_simulated=True,
    )

"""D3 硬约束检查第一版测试（课程存在、已修排除、先修满足、时间冲突）。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from planning.contracts import (
    CompletedCourse,
    Course,
    CurriculumContext,
    Offering,
    PlanRequest,
    PrerequisiteRule,
    TimeSlot,
)
from planning.hard_rules import check_hard_constraints, summarize_hard_issues

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "planning" / "fixtures"


def _load_plan_fixture(filename: str) -> tuple[PlanRequest, CurriculumContext]:
    """加载模拟方案 fixture。"""
    raw = json.loads((FIXTURES_DIR / filename).read_text(encoding="utf-8"))
    return PlanRequest.model_validate(raw["sample_request"]), CurriculumContext.model_validate(raw["context"])


def _issue_by_code(issues: list, code: str):
    """按检查项代码提取唯一一条 RuleIssue。"""
    matched = [i for i in issues if i.code == code]
    assert len(matched) == 1
    return matched[0]


def test_all_four_checks_pass_when_verified_and_consistent() -> None:
    """四项约束数据均已核实且无冲突时，应全部返回 PASS，valid 为 True 且无 UNKNOWN。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    issues = check_hard_constraints(["SIM-CS201", "SIM-CS202"], req, ctx)

    assert len(issues) == 4
    for code in ("COURSE_EXISTS", "ALREADY_COMPLETED", "PREREQUISITE_MET", "TIME_CONFLICT"):
        assert _issue_by_code(issues, code).status == "PASS"

    valid, has_unknown, unknown_count = summarize_hard_issues(issues)
    assert valid is True
    assert has_unknown is False
    assert unknown_count == 0


def test_verified_prerequisite_violation_marks_candidate_invalid() -> None:
    """违反已核实先修规则时，PREREQUISITE_MET 为 FAIL 且候选 valid 为 False。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    # SIM-CS301 的已核实先修课是 SIM-CS202，学生仅修了 SIM-CS101
    issues = check_hard_constraints(["SIM-CS301"], req, ctx)

    prereq_issue = _issue_by_code(issues, "PREREQUISITE_MET")
    assert prereq_issue.status == "FAIL"
    assert "SIM-CS202" in prereq_issue.message
    assert prereq_issue.source_ref is not None

    valid, _, _ = summarize_hard_issues(issues)
    assert valid is False


def test_unverified_prerequisite_returns_unknown_not_fail() -> None:
    """先修规则处于 PARTIAL 或 PENDING 状态时不得当作硬约束，应返回 UNKNOWN。"""
    req_fin, ctx_fin = _load_plan_fixture("plan_2024_fin.json")
    issues = check_hard_constraints(["SIM-FIN201", "SIM-FIN202"], req_fin, ctx_fin)

    prereq_issue = _issue_by_code(issues, "PREREQUISITE_MET")
    assert prereq_issue.status == "UNKNOWN"
    assert "PARTIAL" in prereq_issue.message or "PENDING" in prereq_issue.message

    valid, has_unknown, unknown_count = summarize_hard_issues(issues)
    assert valid is True
    assert has_unknown is True
    assert unknown_count >= 1


def test_verified_time_conflict_returns_fail() -> None:
    """已核实上课时间重叠时（SIM-CS201 与 SIM-CS203 均为周一第4节重叠），应返回 FAIL。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    issues = check_hard_constraints(["SIM-CS201", "SIM-CS203"], req, ctx)

    time_issue = _issue_by_code(issues, "TIME_CONFLICT")
    assert time_issue.status == "FAIL"
    assert "SIM-CS201" in time_issue.message
    assert "SIM-CS203" in time_issue.message

    valid, _, _ = summarize_hard_issues(issues)
    assert valid is False


def test_missing_schedule_returns_unknown_without_fabricating_times() -> None:
    """缺少上课时间时时间冲突检查必须返回 UNKNOWN，且结果中不出现补出的时间或“无早八/无时间冲突”。"""
    req_fin, ctx_fin = _load_plan_fixture("plan_2024_fin.json")
    issues = check_hard_constraints(["SIM-FIN201", "SIM-FIN202"], req_fin, ctx_fin)

    time_issue = _issue_by_code(issues, "TIME_CONFLICT")
    assert time_issue.status == "UNKNOWN"
    assert "无早八" not in time_issue.message
    assert "无时间冲突" not in time_issue.message
    assert "周" not in time_issue.message  # 确认没有伪造具体周几节次


def test_course_exists_pending_catalog_and_unconfirmed_completed() -> None:
    """课程目录为 PENDING 时 COURSE_EXISTS 为 UNKNOWN；未确认的用户声明已修课使 ALREADY_COMPLETED 为 UNKNOWN。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    pending_ctx = ctx.model_copy(update={"catalog_evidence_state": "PENDING"})
    unconfirmed_req = req.model_copy(
        update={
            "completed_courses": [
                CompletedCourse(
                    course_code="SIM-CS201",
                    source_type="USER_DECLARED",
                    confirmed=False,
                )
            ]
        }
    )

    issues = check_hard_constraints(["SIM-CS201"], unconfirmed_req, pending_ctx)
    assert _issue_by_code(issues, "COURSE_EXISTS").status == "UNKNOWN"
    assert _issue_by_code(issues, "ALREADY_COMPLETED").status == "UNKNOWN"


def test_cross_curriculum_course_and_prerequisite_rule_fail_with_owner_id() -> None:
    """跨方案课程或跨方案先修规则必须判为 FAIL，且中文说明写明所属方案编号。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")

    foreign_course = Course(
        course_code="SIM-DS999",
        course_name="模拟课程：跨方案注入课程",
        credits=2.0,
        course_group="专业选修",
        curriculum_id="sim-ds-2025",
        evidence_state="VERIFIED",
        is_simulated=True,
    )
    foreign_prereq = PrerequisiteRule(
        rule_id="sim-prereq-foreign",
        course_code="SIM-CS201",
        required_courses=["SIM-DS101"],
        curriculum_id="sim-ds-2025",
        evidence_state="VERIFIED",
    )
    polluted_ctx = ctx.model_copy(
        update={
            "courses": [*ctx.courses, foreign_course],
            "prerequisites": [foreign_prereq],
        }
    )

    issues = check_hard_constraints(["SIM-CS201", "SIM-DS999"], req, polluted_ctx)
    exists_issue = _issue_by_code(issues, "COURSE_EXISTS")
    prereq_issue = _issue_by_code(issues, "PREREQUISITE_MET")

    assert exists_issue.status == "FAIL"
    assert "sim-ds-2025" in exists_issue.message
    assert prereq_issue.status == "FAIL"
    assert "sim-ds-2025" in prereq_issue.message


def test_hard_constraints_does_not_mutate_inputs() -> None:
    """检查函数不得修改传入的 candidate_courses、PlanRequest 与 CurriculumContext。"""
    req, ctx = _load_plan_fixture("plan_2025_ds.json")
    candidates = ["SIM-DS201", "SIM-DS202", "SIM-DS301"]

    req_snapshot = copy.deepcopy(req.model_dump())
    ctx_snapshot = copy.deepcopy(ctx.model_dump())
    cand_snapshot = list(candidates)

    _ = check_hard_constraints(candidates, req, ctx)

    assert candidates == cand_snapshot
    assert req.model_dump() == req_snapshot
    assert ctx.model_dump() == ctx_snapshot


def test_course_exists_partial_catalog_returns_unknown() -> None:
    """ISSUE-01：课程目录状态为 PARTIAL 时，课程存在性检查应返回 UNKNOWN。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    partial_ctx = ctx.model_copy(update={"catalog_evidence_state": "PARTIAL"})
    issues = check_hard_constraints(["SIM-CS201"], req, partial_ctx)
    exists_issue = _issue_by_code(issues, "COURSE_EXISTS")
    assert exists_issue.status == "UNKNOWN"
    assert "PARTIAL" in exists_issue.message


def test_course_exists_partial_course_returns_unknown() -> None:
    """ISSUE-01：目录为 VERIFIED 但单门候选课程证据状态为 PARTIAL 时，应返回 UNKNOWN。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    updated_courses = [
        c.model_copy(update={"evidence_state": "PARTIAL"}) if c.course_code == "SIM-CS201" else c
        for c in ctx.courses
    ]
    partial_course_ctx = ctx.model_copy(update={"courses": updated_courses})
    issues = check_hard_constraints(["SIM-CS201"], req, partial_course_ctx)
    exists_issue = _issue_by_code(issues, "COURSE_EXISTS")
    assert exists_issue.status == "UNKNOWN"
    assert "SIM-CS201" in exists_issue.message


def test_course_exists_pending_course_returns_unknown() -> None:
    """ISSUE-01：目录为 VERIFIED 但单门候选课程证据状态为 PENDING 时，应返回 UNKNOWN。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    updated_courses = [
        c.model_copy(update={"evidence_state": "PENDING"}) if c.course_code == "SIM-CS201" else c
        for c in ctx.courses
    ]
    pending_course_ctx = ctx.model_copy(update={"courses": updated_courses})
    issues = check_hard_constraints(["SIM-CS201"], req, pending_course_ctx)
    exists_issue = _issue_by_code(issues, "COURSE_EXISTS")
    assert exists_issue.status == "UNKNOWN"
    assert "SIM-CS201" in exists_issue.message


def test_completed_course_completion_status_passed_failed_in_progress() -> None:
    """ISSUE-05：区分 PASSED/FAILED/IN_PROGRESS 对先修检查与已修剔除的不同影响，默认值为 PASSED。"""
    from planning.validators import validate_plan_input

    req, ctx = _load_plan_fixture("plan_2024_cs.json")

    default_comp = CompletedCourse(course_code="SIM-CS101", source_type="VERIFIED", confirmed=True)
    assert default_comp.completion_status == "PASSED"

    req_failed = req.model_copy(
        update={
            "completed_courses": [
                CompletedCourse(
                    course_code="SIM-CS101",
                    source_type="VERIFIED",
                    confirmed=True,
                    completion_status="FAILED",
                )
            ],
            "candidate_courses": ["SIM-CS101", "SIM-CS201"],
        }
    )
    val_failed = validate_plan_input(req_failed, ctx)
    assert val_failed.is_valid is True
    assert "SIM-CS101" in val_failed.filtered_candidates
    assert any("SIM-CS101" in w and "重修" in w for w in val_failed.warnings)

    issues_failed_prereq = check_hard_constraints(["SIM-CS201"], req_failed, ctx)
    assert _issue_by_code(issues_failed_prereq, "PREREQUISITE_MET").status == "FAIL"
    issues_failed_retake = check_hard_constraints(["SIM-CS101"], req_failed, ctx)
    assert _issue_by_code(issues_failed_retake, "ALREADY_COMPLETED").status == "PASS"

    req_prog = req.model_copy(
        update={
            "completed_courses": [
                CompletedCourse(
                    course_code="SIM-CS101",
                    source_type="VERIFIED",
                    confirmed=True,
                    completion_status="IN_PROGRESS",
                )
            ],
            "candidate_courses": ["SIM-CS101", "SIM-CS201"],
        }
    )
    val_prog = validate_plan_input(req_prog, ctx)
    assert val_prog.is_valid is True
    assert "SIM-CS101" in val_prog.filtered_candidates
    assert any("SIM-CS101" in w and "正在修读" in w for w in val_prog.warnings)

    issues_prog = check_hard_constraints(["SIM-CS201"], req_prog, ctx)
    prereq_prog = _issue_by_code(issues_prog, "PREREQUISITE_MET")
    assert prereq_prog.status == "UNKNOWN"
    assert "正在修读" in prereq_prog.message
    assert "待核实" in prereq_prog.message


def test_retake_passed_satisfies_prerequisite_even_if_failed_record_comes_later() -> None:
    """同课号既有 PASSED 又有 FAILED（且 FAILED 在后）时，应归并为 PASSED：满足先修且不可重复选修。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    retake_req = req.model_copy(
        update={
            "completed_courses": [
                CompletedCourse(
                    course_code="SIM-CS101",
                    source_type="VERIFIED",
                    confirmed=True,
                    completion_status="PASSED",
                ),
                CompletedCourse(
                    course_code="SIM-CS101",
                    source_type="VERIFIED",
                    confirmed=True,
                    completion_status="FAILED",
                ),
            ]
        }
    )

    issues_prereq = check_hard_constraints(["SIM-CS201"], retake_req, ctx)
    assert _issue_by_code(issues_prereq, "PREREQUISITE_MET").status == "PASS"

    issues_dup = check_hard_constraints(["SIM-CS101"], retake_req, ctx)
    assert _issue_by_code(issues_dup, "ALREADY_COMPLETED").status == "FAIL"


def test_mixed_same_and_cross_curriculum_offerings_still_fails_time_conflict() -> None:
    """同一门候选课程同时存在本方案与跨方案教学班时，TIME_CONFLICT 仍必须判为 FAIL。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    foreign_offering = Offering(
        offering_id="SIM-OFF-FOREIGN-01",
        course_code="SIM-CS201",
        curriculum_id="sim-ds-2025",
        time_slots=[TimeSlot(day_of_week=3, start_period=3, end_period=4)],
        evidence_state="VERIFIED",
        is_simulated=True,
    )
    polluted_ctx = ctx.model_copy(update={"offerings": [*ctx.offerings, foreign_offering]})

    issues = check_hard_constraints(["SIM-CS201"], req, polluted_ctx)
    time_issue = _issue_by_code(issues, "TIME_CONFLICT")
    assert time_issue.status == "FAIL"
    assert "sim-ds-2025" in time_issue.message

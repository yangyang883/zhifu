"""D4 候选枚举、多教学班选择、A/B 差异说明与截断机制测试。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from planning.contracts import (
    CompletedCourse,
    Course,
    CurriculumContext,
    CurriculumKey,
    HardConstraints,
    Offering,
    PlanRequest,
    PrerequisiteRule,
    SoftPreferences,
    TimeSlot,
)
from planning.solver import solve

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "planning" / "fixtures"


def _load_fixture(filename: str) -> tuple[PlanRequest, CurriculumContext]:
    """读取模拟方案 fixture。"""
    raw = json.loads((FIXTURES_DIR / filename).read_text(encoding="utf-8"))
    return (
        PlanRequest.model_validate(raw["sample_request"]),
        CurriculumContext.model_validate(raw["context"]),
    )


def test_solve_is_deterministic_and_free_of_fail_or_completed() -> None:
    """同一输入多次调用返回完全一致，且每个候选不含 FAIL、不含已修课程、不含其他方案课程。"""
    req, ctx = _load_fixture("plan_2024_cs.json")
    completed_codes = {c.course_code for c in req.completed_courses}
    catalog_codes = {c.course_code for c in ctx.courses}

    res1 = solve(req, ctx)
    res2 = solve(req, ctx)

    assert res1.model_dump() == res2.model_dump()
    assert res1.solver_mode == "ENUMERATE"
    assert res1.status == "OK"
    assert len(res1.candidates) == 2

    for cand in res1.candidates:
        assert cand.valid is True
        assert all(issue.status != "FAIL" for issue in cand.hard_issues)
        assert not (set(cand.course_codes) & completed_codes)
        assert set(cand.course_codes).issubset(catalog_codes)


def test_ab_candidates_are_distinct_and_diff_summary_matches() -> None:
    """A 和 B 的课程组合必须不同，且差异说明与实际的课程增减完全一致。"""
    req, ctx = _load_fixture("plan_2024_cs.json")
    res = solve(req, ctx)

    assert len(res.candidates) == 2
    cand_a, cand_b = res.candidates
    assert cand_a.label == "PLAN-A"
    assert cand_b.label == "PLAN-B"
    # 手推预期：plan_2024_cs.json 目标 9.0 学分且避开早八，SIM-CS201 与 SIM-CS203 冲突，
    # 7 学分的 [SIM-CS201, SIM-CS202]（85.0分）为 A，6 学分的 [SIM-CS202, SIM-CS203]（77.5分）为 B
    assert cand_a.course_codes == ["SIM-CS201", "SIM-CS202"]
    assert cand_b.course_codes == ["SIM-CS202", "SIM-CS203"]
    assert set(cand_a.course_codes) != set(cand_b.course_codes)

    added = sorted(set(cand_b.course_codes) - set(cand_a.course_codes))
    removed = sorted(set(cand_a.course_codes) - set(cand_b.course_codes))
    assert cand_a.diff_summary is not None
    assert cand_b.diff_summary == cand_a.diff_summary
    for code in added:
        assert code in cand_b.diff_summary
    for code in removed:
        assert code in cand_b.diff_summary


def test_insufficient_candidates_when_only_one_or_zero_valid() -> None:
    """可行组合只有一个或没有时，如实返回实际数量与原因，不拿含 FAIL 的组合凑数。"""
    req, ctx = _load_fixture("plan_2024_cs.json")

    # 仅给 1 门可修候选课（SIM-CS201）和 1 门先修未满足的课（SIM-CS301），有效组合只有 1 个
    req_one = req.model_copy(update={"candidate_courses": ["SIM-CS201", "SIM-CS301"]})
    res_one = solve(req_one, ctx)
    assert res_one.status == "INSUFFICIENT_CANDIDATES"
    assert len(res_one.candidates) == 1
    assert res_one.candidates[0].course_codes == ["SIM-CS201"]
    assert res_one.insufficiency_reason is not None

    # 只给先修未满足的 SIM-CS301，有效组合为 0
    req_zero = req.model_copy(update={"candidate_courses": ["SIM-CS301"]})
    res_zero = solve(req_zero, ctx)
    assert res_zero.status == "UNSAT"
    assert res_zero.candidates == []
    assert res_zero.infeasibility_reason is not None


def test_multi_offering_selects_non_conflicting_and_fails_when_all_conflict() -> None:
    """一门课有两个已核实教学班时应选中不冲突的那个并写入 offering_id；全部冲突时判为 FAIL。"""
    req, ctx = _load_fixture("plan_2024_cs.json")

    # SIM-CS203 原有教学班 SIM-OFF-CS203-01 与 SIM-CS201 冲突，新增不冲突的 SIM-OFF-CS203-02
    alt_offering = Offering(
        offering_id="SIM-OFF-CS203-02",
        course_code="SIM-CS203",
        curriculum_id="sim-cs-2024",
        time_slots=[TimeSlot(day_of_week=3, start_period=3, end_period=4)],
        evidence_state="VERIFIED",
        source_ref="sim-schedule:cs-2024-alt",
        is_simulated=True,
    )
    ctx_multi = ctx.model_copy(update={"offerings": [*ctx.offerings, alt_offering]})
    req_pair = req.model_copy(
        update={
            "candidate_courses": ["SIM-CS201", "SIM-CS203"],
            "hard_constraints": HardConstraints(
                min_credits=7.0,
                max_credits=7.0,
                credit_bounds_is_hard=True,
            ),
        }
    )

    res_ok = solve(req_pair, ctx_multi)
    assert len(res_ok.candidates) == 1
    cand = res_ok.candidates[0]
    assert cand.course_codes == ["SIM-CS201", "SIM-CS203"]
    assert cand.selected_offerings["SIM-CS201"] == "SIM-OFF-CS201-01"
    assert cand.selected_offerings["SIM-CS203"] == "SIM-OFF-CS203-02"

    # 若新增的第二个教学班也与 SIM-CS201 冲突，则两门课组合应全部判为 FAIL（无解）
    conflict_offering = Offering(
        offering_id="SIM-OFF-CS203-03",
        course_code="SIM-CS203",
        curriculum_id="sim-cs-2024",
        time_slots=[TimeSlot(day_of_week=1, start_period=3, end_period=4)],
        evidence_state="VERIFIED",
        source_ref="sim-schedule:cs-2024-conflict",
        is_simulated=True,
    )
    ctx_all_conflict = ctx.model_copy(update={"offerings": [*ctx.offerings, conflict_offering]})
    res_fail = solve(req_pair, ctx_all_conflict)
    assert res_fail.status == "UNSAT"
    assert res_fail.candidates == []


def test_truncation_triggered_when_combinations_exceed_limit() -> None:
    """组合总数超过上限时应停止枚举、标记 truncated=True 并写明实际枚举数量。"""
    key = CurriculumKey(
        cohort=2024,
        major_code="SIM-LARGE",
        program_track="standard",
        curriculum_id="sim-large-2024",
        curriculum_version="sim-v1",
    )
    courses = [
        Course(
            course_code=f"SIM-L{i:03d}",
            course_name=f"模拟课程：规模测试{i}",
            credits=2.0,
            course_group="专业选修",
            curriculum_id="sim-large-2024",
            evidence_state="VERIFIED",
            is_simulated=True,
        )
        for i in range(1, 16)
    ]
    prereqs = [
        PrerequisiteRule(
            rule_id=f"sim-pr-{i:03d}",
            course_code=f"SIM-L{i:03d}",
            required_courses=[],
            curriculum_id="sim-large-2024",
            evidence_state="VERIFIED",
        )
        for i in range(1, 16)
    ]
    ctx = CurriculumContext(
        curriculum=key,
        catalog_evidence_state="VERIFIED",
        courses=courses,
        prerequisites=prereqs,
        offerings=[],
        is_simulated=True,
    )
    req = PlanRequest(
        request_id="req-trunc-001",
        student_id="sim-stu-trunc",
        curriculum=key,
        completed_courses=[],
        candidate_courses=[c.course_code for c in courses],
        soft_preferences=SoftPreferences(target_credits=6.0),
        is_simulated=True,
    )

    # 15 门课总组合数为 2^15 - 1 = 32767，超过默认上限 20000（这里用 500 快速验证截断语义）
    res = solve(req, ctx, max_combinations=500)
    assert res.truncated is True
    assert res.enumerated_count == 500
    assert any("500" in w and "上限" in w for w in res.warnings)
    assert len(res.candidates) == 2
    assert res.candidates[0].total_credits == 6.0


def test_solve_does_not_mutate_request_or_context() -> None:
    """调用 solve 前后 PlanRequest 和 CurriculumContext 的内容必须完全一致。"""
    req, ctx = _load_fixture("plan_2025_ds.json")
    req_before = copy.deepcopy(req.model_dump())
    ctx_before = copy.deepcopy(ctx.model_dump())

    _ = solve(req, ctx)

    assert req.model_dump() == req_before
    assert ctx.model_dump() == ctx_before


def test_hard_credit_bounds_eliminates_out_of_range_candidates() -> None:
    """明确声明为硬性学分上下限时，仅保留满足上下限的组合，证据等级记为 USER_DECLARED。"""
    req, ctx = _load_fixture("plan_2024_cs.json")
    req_hard = req.model_copy(
        update={
            "completed_courses": [
                CompletedCourse(course_code="SIM-CS101", source_type="VERIFIED", confirmed=True)
            ],
            "candidate_courses": ["SIM-CS201", "SIM-CS202"],
            "hard_constraints": HardConstraints(
                min_credits=6.0,
                max_credits=8.0,
                credit_bounds_is_hard=True,
            ),
        }
    )
    res = solve(req_hard, ctx)
    assert len(res.candidates) == 1
    cand = res.candidates[0]
    assert cand.total_credits == 7.0
    credit_issue = next(i for i in cand.hard_issues if i.code == "CREDIT_BOUNDS")
    assert credit_issue.status == "PASS"
    assert credit_issue.evidence_level == "USER_DECLARED"


def test_twenty_courses_truncation_reaches_target_credits_18() -> None:
    """ISSUE-03：20 门 3 学分课程、目标学分 18 触发截断时，应返回 18 学分（6 门）而非 15 学分（5 门）。"""
    key = CurriculumKey(
        cohort=2024,
        major_code="SIM-T20",
        program_track="standard",
        curriculum_id="sim-t20-2024",
        curriculum_version="sim-v1",
    )
    courses = [
        Course(
            course_code=f"SIM-X{i:02d}",
            course_name=f"模拟课程：二十门测试{i}",
            credits=3.0,
            course_group="专业选修",
            curriculum_id="sim-t20-2024",
            evidence_state="VERIFIED",
            is_simulated=True,
        )
        for i in range(1, 21)
    ]
    prereqs = [
        PrerequisiteRule(
            rule_id=f"sim-pr-x{i:02d}",
            course_code=f"SIM-X{i:02d}",
            required_courses=[],
            curriculum_id="sim-t20-2024",
            evidence_state="VERIFIED",
        )
        for i in range(1, 21)
    ]
    ctx = CurriculumContext(
        curriculum=key,
        catalog_evidence_state="VERIFIED",
        courses=courses,
        prerequisites=prereqs,
        offerings=[],
        is_simulated=True,
    )
    req = PlanRequest(
        request_id="req-issue-03-20",
        student_id="sim-stu-20",
        curriculum=key,
        completed_courses=[],
        candidate_courses=[c.course_code for c in courses],
        soft_preferences=SoftPreferences(target_credits=18.0),
        is_simulated=True,
    )

    res = solve(req, ctx)
    assert res.truncated is True
    assert res.enumerated_count == 20_000
    assert res.candidates[0].total_credits == 18.0
    assert len(res.candidates[0].course_codes) == 6
    assert 6 in res.size_completion


def test_hard_credit_pruning_excludes_out_of_range_when_over_limit() -> None:
    """ISSUE-03：16 门课（总组合 65535 > 20000）带硬性学分上下限 [6, 6] 时，仅计入 120 个合法组合。"""
    key = CurriculumKey(
        cohort=2024,
        major_code="SIM-PRUNE",
        program_track="standard",
        curriculum_id="sim-prune-2024",
        curriculum_version="sim-v1",
    )
    courses = [
        Course(
            course_code=f"SIM-P{i:02d}",
            course_name=f"模拟课程：剪枝测试{i}",
            credits=3.0,
            course_group="专业选修",
            curriculum_id="sim-prune-2024",
            evidence_state="VERIFIED",
            is_simulated=True,
        )
        for i in range(1, 17)
    ]
    prereqs = [
        PrerequisiteRule(
            rule_id=f"sim-pr-p{i:02d}",
            course_code=f"SIM-P{i:02d}",
            required_courses=[],
            curriculum_id="sim-prune-2024",
            evidence_state="VERIFIED",
        )
        for i in range(1, 17)
    ]
    ctx = CurriculumContext(
        curriculum=key,
        catalog_evidence_state="VERIFIED",
        courses=courses,
        prerequisites=prereqs,
        offerings=[],
        is_simulated=True,
    )
    req = PlanRequest(
        request_id="req-issue-03-prune",
        student_id="sim-stu-prune",
        curriculum=key,
        completed_courses=[],
        candidate_courses=[c.course_code for c in courses],
        hard_constraints=HardConstraints(
            min_credits=6.0,
            max_credits=6.0,
            credit_bounds_is_hard=True,
        ),
        is_simulated=True,
    )

    res = solve(req, ctx)
    assert res.truncated is False
    # C(16, 2) = 120，超出范围的组合不生成也不计入枚举数量
    assert res.enumerated_count == 120
    assert res.valid_candidate_count == 120
    assert all(res.size_completion.values())


def test_multi_offering_prefers_non_early_morning_and_order_independent() -> None:
    """ISSUE-04：开启避开早八时应优先选非早八教学班；不开启时选编号最小者；调换课程顺序结果不变。"""
    from planning.hard_rules import select_non_conflicting_offerings

    key = CurriculumKey(
        cohort=2025,
        major_code="SIM-MO",
        program_track="standard",
        curriculum_id="sim-mo-2025",
        curriculum_version="sim-v1",
    )
    courses = [
        Course(
            course_code="SIM-M1",
            course_name="模拟课程：多教学班测试A",
            credits=3.0,
            course_group="专业选修",
            curriculum_id="sim-mo-2025",
            evidence_state="VERIFIED",
            is_simulated=True,
        ),
        Course(
            course_code="SIM-M2",
            course_name="模拟课程：多教学班测试B",
            credits=3.0,
            course_group="专业选修",
            curriculum_id="sim-mo-2025",
            evidence_state="VERIFIED",
            is_simulated=True,
        ),
    ]
    prereqs = [
        PrerequisiteRule(
            rule_id=f"pr-{c.course_code}",
            course_code=c.course_code,
            required_courses=[],
            curriculum_id="sim-mo-2025",
            evidence_state="VERIFIED",
        )
        for c in courses
    ]
    offerings = [
        Offering(
            offering_id="SIM-OFF-M1-01",
            course_code="SIM-M1",
            curriculum_id="sim-mo-2025",
            time_slots=[TimeSlot(day_of_week=1, start_period=1, end_period=2)],  # 早八
            evidence_state="VERIFIED",
            is_simulated=True,
        ),
        Offering(
            offering_id="SIM-OFF-M1-02",
            course_code="SIM-M1",
            curriculum_id="sim-mo-2025",
            time_slots=[TimeSlot(day_of_week=2, start_period=3, end_period=4)],  # 周二非早八
            evidence_state="VERIFIED",
            is_simulated=True,
        ),
        Offering(
            offering_id="SIM-OFF-M2-01",
            course_code="SIM-M2",
            curriculum_id="sim-mo-2025",
            time_slots=[TimeSlot(day_of_week=3, start_period=5, end_period=6)],
            evidence_state="VERIFIED",
            is_simulated=True,
        ),
    ]
    ctx = CurriculumContext(
        curriculum=key,
        catalog_evidence_state="VERIFIED",
        courses=courses,
        prerequisites=prereqs,
        offerings=offerings,
        is_simulated=True,
    )

    # 1. 开启避开早八 -> 选中周二的非早八教学班 SIM-OFF-M1-02
    req_avoid = PlanRequest(
        request_id="req-mo-avoid",
        student_id="sim-stu-mo",
        curriculum=key,
        candidate_courses=["SIM-M1"],
        soft_preferences=SoftPreferences(target_credits=3.0, avoid_early_morning=True),
        is_simulated=True,
    )
    res_avoid = solve(req_avoid, ctx)
    assert res_avoid.candidates[0].selected_offerings["SIM-M1"] == "SIM-OFF-M1-02"
    assert res_avoid.candidates[0].soft_score_detail is not None
    assert res_avoid.candidates[0].soft_score_detail.total_score == 100.0

    # 2. 不开启偏好 -> 保持按编号选择最小的 SIM-OFF-M1-01
    req_no_pref = req_avoid.model_copy(
        update={"soft_preferences": SoftPreferences(target_credits=3.0, avoid_early_morning=False)}
    )
    res_no_pref = solve(req_no_pref, ctx)
    assert res_no_pref.candidates[0].selected_offerings["SIM-M1"] == "SIM-OFF-M1-01"

    # 3. 调换课程传入顺序，select_non_conflicting_offerings 结果完全一致
    sel_ab, ok_ab = select_non_conflicting_offerings(
        ["SIM-M1", "SIM-M2"], "sim-mo-2025", ctx, soft_preferences=req_avoid.soft_preferences
    )
    sel_ba, ok_ba = select_non_conflicting_offerings(
        ["SIM-M2", "SIM-M1"], "sim-mo-2025", ctx, soft_preferences=req_avoid.soft_preferences
    )
    assert ok_ab is True and ok_ba is True
    assert sel_ab == sel_ba

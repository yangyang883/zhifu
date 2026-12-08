"""D6 无解解释、最小放宽建议与只读情景模拟测试。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from backend.app.contracts.v3 import PlanningResultPayload
from planning.adapter import (
    build_v3_planning_payload,
    export_plan_result,
    planning_payload,
)
from planning.contracts import (
    CompletedCourse,
    Course,
    CurriculumContext,
    CurriculumKey,
    HardConstraints,
    Offering,
    PlanRequest,
    PrerequisiteRule,
    ScenarioChange,
    TimeSlot,
)
from planning.relaxation import explain_infeasible, suggest_relaxations
from planning.scenario import simulate_scenario
from planning.solver import solve

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "planning" / "fixtures"


def _load_fixture(filename: str) -> tuple[PlanRequest, CurriculumContext]:
    """加载模拟方案 fixture。"""
    raw = json.loads((FIXTURES_DIR / filename).read_text(encoding="utf-8"))
    return (
        PlanRequest.model_validate(raw["sample_request"]),
        CurriculumContext.model_validate(raw["context"]),
    )


def test_unsat_explanation_and_verified_relaxations_for_conflict_and_hard_credits() -> None:
    """所有组合均违反已核实规则时，输出无解原因，且每条放宽建议经重算至少产生 1 个有效候选。"""
    req, ctx = _load_fixture("plan_2024_cs.json")
    # SIM-CS201（4学分）与 SIM-CS203（3学分）已核实时间重叠，且硬性要求至少 7 学分 -> 所有组合均无解
    unsat_req = req.model_copy(
        update={
            "candidate_courses": ["SIM-CS201", "SIM-CS203"],
            "hard_constraints": HardConstraints(
                min_credits=7.0,
                max_credits=10.0,
                credit_bounds_is_hard=True,
            ),
        }
    )

    res = solve(unsat_req, ctx)
    assert res.status == "UNSAT"
    assert res.candidates == []
    assert res.infeasibility_detail is not None
    assert res.infeasibility_detail.status == "UNSAT"
    assert "TIME_CONFLICT" in res.infeasibility_detail.failed_check_counts
    assert "CREDIT_BOUNDS" in res.infeasibility_detail.failed_check_counts
    assert any("SIM-CS201" in p and "SIM-CS203" in p for p in res.infeasibility_detail.top_conflict_pairs)

    suggestions = suggest_relaxations(unsat_req, ctx)
    assert len(suggestions) >= 1
    assert all(s.step_count == 1 for s in suggestions)
    # 验证按改动从小到大排序（先看去掉课程数，再看放宽幅度）
    sort_keys = [
        (s.removed_courses_count, s.relaxation_magnitude, s.suggestion_id)
        for s in suggestions
    ]
    assert sort_keys == sorted(sort_keys)

    # 验证每一条建议重新求解后确实至少有 1 个有效候选
    for sug in suggestions:
        assert sug.verified_valid_candidate_count >= 1
        assert "跳过先修" not in sug.description
        mod_req = copy.deepcopy(unsat_req)
        if sug.action_type == "RELAX_CREDIT_MIN":
            mod_req.hard_constraints.min_credits = sug.new_min_credits
        elif sug.action_type == "RELAX_CREDIT_MAX":
            mod_req.hard_constraints.max_credits = sug.new_max_credits
        elif sug.action_type == "REMOVE_CANDIDATE_COURSE":
            mod_req.candidate_courses = [
                c for c in mod_req.candidate_courses if c not in sug.target_courses
            ]
        re_res = solve(mod_req, ctx)
        assert re_res.valid_candidate_count >= 1


def test_prerequisite_failure_only_suggests_dropping_course_never_skip_prereq() -> None:
    """校方先修规则导致的失败，只能建议暂不修该课程，绝不能建议跳过先修。"""
    req, ctx = _load_fixture("plan_2024_cs.json")
    # 要求必选先修未满足的 SIM-CS301，同时可选 SIM-CS201
    unsat_req = req.model_copy(
        update={
            "candidate_courses": ["SIM-CS201", "SIM-CS301"],
            "hard_constraints": HardConstraints(required_courses=["SIM-CS301"]),
        }
    )
    res = solve(unsat_req, ctx)
    assert res.status == "UNSAT"

    suggestions = suggest_relaxations(unsat_req, ctx)
    assert len(suggestions) >= 1
    assert all(s.step_count == 1 for s in suggestions)
    assert any("SIM-CS301" in s.target_courses and "不修" in s.description for s in suggestions)
    assert all("跳过先修" not in s.description for s in suggestions)


def test_truncated_unsat_says_within_enumerated_scope() -> None:
    """枚举被截断且无解时，结论只能写“在已枚举的组合范围内无解”，不能写成整体无解。"""
    key = CurriculumKey(
        cohort=2024,
        major_code="SIM-UNSAT",
        program_track="standard",
        curriculum_id="sim-unsat-2024",
        curriculum_version="sim-v1",
    )
    courses = [
        Course(
            course_code=f"SIM-U{i:02d}",
            course_name=f"模拟课程：冲突课程{i}",
            credits=2.0,
            course_group="专业选修",
            curriculum_id="sim-unsat-2024",
            evidence_state="VERIFIED",
            is_simulated=True,
        )
        for i in range(1, 8)
    ]
    prereqs = [
        PrerequisiteRule(
            rule_id=f"sim-pr-u{i:02d}",
            course_code=f"SIM-U{i:02d}",
            required_courses=[],
            curriculum_id="sim-unsat-2024",
            evidence_state="VERIFIED",
        )
        for i in range(1, 8)
    ]
    # 所有课程放在同一时间段，且要求硬性至少 10 学分 -> 在小上限截断下无解
    offerings = [
        Offering(
            offering_id=f"SIM-OFF-U{i:02d}",
            course_code=f"SIM-U{i:02d}",
            curriculum_id="sim-unsat-2024",
            time_slots=[TimeSlot(day_of_week=2, start_period=3, end_period=4)],
            evidence_state="VERIFIED",
            is_simulated=True,
        )
        for i in range(1, 8)
    ]
    ctx = CurriculumContext(
        curriculum=key,
        catalog_evidence_state="VERIFIED",
        courses=courses,
        prerequisites=prereqs,
        offerings=offerings,
        is_simulated=True,
    )
    req = PlanRequest(
        request_id="req-trunc-unsat",
        student_id="sim-stu-u",
        curriculum=key,
        completed_courses=[],
        candidate_courses=[c.course_code for c in courses],
        hard_constraints=HardConstraints(min_credits=10.0, credit_bounds_is_hard=True),
        is_simulated=True,
    )

    res = solve(req, ctx, max_combinations=15)
    assert res.truncated is True
    assert res.status == "UNKNOWN"
    assert res.infeasibility_detail is not None
    assert res.infeasibility_detail.status == "UNKNOWN"
    assert res.infeasibility_detail.truncated is True
    assert "在已枚举的组合范围内无解" in res.infeasibility_detail.summary


def test_truncated_zero_candidates_returns_unknown_and_passes_v3_validation() -> None:
    """截断且 0 候选时返回 UNKNOWN（同步 truncated），经适配层转出的 PlanningResultPayload 可通过 validate_result。"""
    key = CurriculumKey(
        cohort=2024,
        major_code="SIM-TRUNC",
        program_track="standard",
        curriculum_id="sim-trunc-2024",
        curriculum_version="sim-v1",
    )
    courses = [
        Course(
            course_code=f"SIM-TR{i:02d}",
            course_name=f"模拟课程：截断回归{i}",
            credits=2.0,
            course_group="专业选修",
            curriculum_id="sim-trunc-2024",
            evidence_state="VERIFIED",
            is_simulated=True,
        )
        for i in range(1, 8)
    ]
    prereqs = [
        PrerequisiteRule(
            rule_id=f"sim-pr-tr{i:02d}",
            course_code=f"SIM-TR{i:02d}",
            required_courses=[],
            curriculum_id="sim-trunc-2024",
            evidence_state="VERIFIED",
        )
        for i in range(1, 8)
    ]
    # 全部课程放在同一时间段，硬性学分下限 10.0 -> 截断且 0 个有效候选
    offerings = [
        Offering(
            offering_id=f"SIM-OFF-TR{i:02d}",
            course_code=f"SIM-TR{i:02d}",
            curriculum_id="sim-trunc-2024",
            time_slots=[TimeSlot(day_of_week=3, start_period=1, end_period=2)],
            evidence_state="VERIFIED",
            is_simulated=True,
        )
        for i in range(1, 8)
    ]
    ctx = CurriculumContext(
        curriculum=key,
        catalog_evidence_state="VERIFIED",
        courses=courses,
        prerequisites=prereqs,
        offerings=offerings,
        is_simulated=True,
    )
    req = PlanRequest(
        request_id="req-trunc-unknown-001",
        student_id="sim-stu-trunc",
        curriculum=key,
        completed_courses=[],
        candidate_courses=[c.course_code for c in courses],
        hard_constraints=HardConstraints(min_credits=10.0, credit_bounds_is_hard=True),
        is_simulated=True,
    )

    res = solve(req, ctx, max_combinations=10)
    assert res.candidates == []
    assert res.truncated is True
    assert res.status == "UNKNOWN"
    assert res.infeasibility_detail is not None
    assert res.infeasibility_detail.status == "UNKNOWN"
    assert res.infeasibility_detail.truncated is True

    # 通过兼容入口 planning_payload 与两阶段 build_v3_planning_payload 均应通过 validate_result
    payload_direct = planning_payload(res, req)
    assert isinstance(payload_direct, PlanningResultPayload)
    assert payload_direct.planning_status == "UNKNOWN"
    assert payload_direct.truncated is True
    assert payload_direct.infeasibility is not None
    assert payload_direct.infeasibility.status == "UNKNOWN"
    assert payload_direct.validate_result() is payload_direct

    exported = export_plan_result(res, req.student_id, req.curriculum)
    payload_staged = build_v3_planning_payload(exported, req.student_id, req.curriculum)
    assert payload_staged.planning_status == "UNKNOWN"
    assert payload_staged.truncated is True
    assert payload_staged.validate_result() is payload_staged

    # 场景 B：solve() 前置剪枝后未截断（0 组合），但 explain_infeasible 触发截断 -> solve() 同步 truncated=True 且返回 UNKNOWN
    req_sync = req.model_copy(
        update={
            "request_id": "req-trunc-sync-002",
            "hard_constraints": HardConstraints(
                min_credits=2.0,
                max_credits=2.0,
                credit_bounds_is_hard=True,
                required_courses=["SIM-TR06", "SIM-TR07"],
            ),
        }
    )
    res_sync = solve(req_sync, ctx, max_combinations=10)
    assert res_sync.candidates == []
    assert res_sync.truncated is True
    assert res_sync.status == "UNKNOWN"
    assert res_sync.infeasibility_detail is not None
    assert res_sync.infeasibility_detail.truncated is True
    assert res_sync.infeasibility_detail.status == "UNKNOWN"
    payload_sync = planning_payload(res_sync, req_sync)
    assert payload_sync.planning_status == "UNKNOWN"
    assert payload_sync.truncated is True
    assert payload_sync.validate_result() is payload_sync


def test_pending_catalog_returns_unknown_not_unsat() -> None:
    """课程目录为 PENDING 导致缺少判定依据时，explain_infeasible 应返回 UNKNOWN 而非无解。"""
    req, ctx = _load_fixture("plan_2024_cs.json")
    pending_ctx = ctx.model_copy(update={"catalog_evidence_state": "PENDING"})
    # 即使传入一个空候选结果，目录 PENDING 时也不输出无解
    empty_res = solve(
        req.model_copy(
            update={
                "candidate_courses": ["SIM-CS301"],
                "hard_constraints": HardConstraints(min_credits=10.0, credit_bounds_is_hard=True),
            }
        ),
        pending_ctx,
    )
    exp = explain_infeasible(empty_res, req, pending_ctx)
    assert exp.status == "UNKNOWN"
    assert "PENDING" in exp.summary


def test_scenario_simulation_readonly_and_tracks_prerequisite_impact() -> None:
    """情景模拟不得修改入参，结果带 SCENARIO 标记，且去掉先修课时能体现下游课程先修状态变化。"""
    req, ctx = _load_fixture("plan_2024_cs.json")
    base_req = req.model_copy(
        update={
            "completed_courses": [
                CompletedCourse(course_code="SIM-CS101", source_type="VERIFIED", confirmed=True)
            ],
            "candidate_courses": ["SIM-CS201", "SIM-CS202"],
        }
    )
    req_snapshot = copy.deepcopy(base_req.model_dump())
    ctx_snapshot = copy.deepcopy(ctx.model_dump())

    # 假设暂时未修 SIM-CS101（它是 SIM-CS201 和 SIM-CS202 的已核实先修课）
    change = ScenarioChange(
        change_type="REMOVE_CANDIDATE",
        course_code="SIM-CS101",
        note="假设暂未修读先修课 SIM-CS101",
    )
    sim_res = simulate_scenario(base_req, ctx, change)

    # 入参完全未变化
    assert base_req.model_dump() == req_snapshot
    assert ctx.model_dump() == ctx_snapshot

    # 情景标记与只读非持久化声明
    assert sim_res.label == "SCENARIO"
    assert sim_res.persisted is False
    assert "未写入" in sim_res.persistence_notice
    assert sim_res.simulated_result.solver_mode == "SCENARIO"

    # 变化中必须体现出依赖课程的先修检查状态发生了改变（PASS -> FAIL）
    assert any(
        "PREREQUISITE_MET" in item and ("SIM-CS201" in item or "SIM-CS202" in item)
        for item in sim_res.diff.hard_constraint_changes
    )
    assert sim_res.diff.credit_delta < 0


def test_two_step_relaxation_required_when_dropping_two_courses() -> None:
    """ISSUE-06：必须同时去掉两门必选课才有解时，应输出经重算验证的两步建议且不触碰校方规则。"""
    key = CurriculumKey(
        cohort=2024,
        major_code="SIM-TWO",
        program_track="standard",
        curriculum_id="sim-two-2024",
        curriculum_version="sim-v1",
    )
    courses = [
        Course(
            course_code="SIM-T101",
            course_name="模拟课程：正常可选课",
            credits=3.0,
            course_group="专业基础",
            curriculum_id="sim-two-2024",
            evidence_state="VERIFIED",
            is_simulated=True,
        ),
        Course(
            course_code="SIM-T201",
            course_name="模拟课程：缺先修必选课A",
            credits=3.0,
            course_group="核心必修",
            curriculum_id="sim-two-2024",
            evidence_state="VERIFIED",
            is_simulated=True,
        ),
        Course(
            course_code="SIM-T202",
            course_name="模拟课程：缺先修必选课B",
            credits=3.0,
            course_group="核心必修",
            curriculum_id="sim-two-2024",
            evidence_state="VERIFIED",
            is_simulated=True,
        ),
    ]
    prereqs = [
        PrerequisiteRule(
            rule_id="pr-t101",
            course_code="SIM-T101",
            required_courses=[],
            curriculum_id="sim-two-2024",
            evidence_state="VERIFIED",
        ),
        PrerequisiteRule(
            rule_id="pr-t201",
            course_code="SIM-T201",
            required_courses=["SIM-T000"],
            curriculum_id="sim-two-2024",
            evidence_state="VERIFIED",
        ),
        PrerequisiteRule(
            rule_id="pr-t202",
            course_code="SIM-T202",
            required_courses=["SIM-T000"],
            curriculum_id="sim-two-2024",
            evidence_state="VERIFIED",
        ),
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
        request_id="req-two-step-001",
        student_id="sim-stu-two",
        curriculum=key,
        completed_courses=[],
        candidate_courses=["SIM-T101", "SIM-T201", "SIM-T202"],
        hard_constraints=HardConstraints(required_courses=["SIM-T201", "SIM-T202"]),
        is_simulated=True,
    )

    assert solve(req, ctx).status == "UNSAT"
    suggestions = suggest_relaxations(req, ctx)
    assert len(suggestions) >= 1
    assert all(s.step_count == 2 for s in suggestions)
    assert any(
        set(s.target_courses) == {"SIM-T201", "SIM-T202"}
        and s.verified_valid_candidate_count >= 1
        for s in suggestions
    )
    assert all("跳过先修" not in s.description for s in suggestions)


def test_two_step_still_unsat_returns_empty_list_with_note() -> None:
    """ISSUE-06：单步和两步都仍无解时返回空列表，并在说明中写明已尝试单步和两步放宽。"""
    key = CurriculumKey(
        cohort=2024,
        major_code="SIM-NONE",
        program_track="standard",
        curriculum_id="sim-none-2024",
        curriculum_version="sim-v1",
    )
    courses = [
        Course(
            course_code=f"SIM-N{i}",
            course_name=f"模拟课程：全部缺先修{i}",
            credits=3.0,
            course_group="核心必修",
            curriculum_id="sim-none-2024",
            evidence_state="VERIFIED",
            is_simulated=True,
        )
        for i in range(1, 5)
    ]
    prereqs = [
        PrerequisiteRule(
            rule_id=f"pr-n{i}",
            course_code=f"SIM-N{i}",
            required_courses=["SIM-MISSING"],
            curriculum_id="sim-none-2024",
            evidence_state="VERIFIED",
        )
        for i in range(1, 5)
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
        request_id="req-all-unmet",
        student_id="sim-stu-none",
        curriculum=key,
        completed_courses=[],
        candidate_courses=[c.course_code for c in courses],
        is_simulated=True,
    )

    notes: list[str] = []
    suggestions = suggest_relaxations(req, ctx, out_notes=notes)
    assert suggestions == []
    assert any("单步" in n and "两步" in n for n in notes)

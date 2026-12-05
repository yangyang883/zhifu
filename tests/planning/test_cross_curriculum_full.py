"""D8 跨方案全流程回归测试（覆盖 multi_curriculum.json 两套及三份独立模拟方案）。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from planning.contracts import (
    CompletedCourse,
    CurriculumContext,
    HardConstraints,
    PlanRequest,
    ScenarioChange,
    SoftPreferences,
)
from planning.relaxation import explain_infeasible, suggest_relaxations
from planning.scenario import simulate_scenario
from planning.solver import solve
from planning.validators import validate_plan_input

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "planning" / "fixtures"


def _load_all_curriculum_cases() -> list[tuple[str, PlanRequest, CurriculumContext, bool]]:
    """加载全部 5 套模拟培养方案及其请求，第四项标注该方案是否缺少已核实排课时间。"""
    cases: list[tuple[str, PlanRequest, CurriculumContext, bool]] = []

    # 1 & 2: multi_curriculum.json 中的两套（2024 级与 2025 级）
    multi_raw = json.loads((FIXTURES_DIR / "multi_curriculum.json").read_text(encoding="utf-8"))
    ctx_multi_2024 = CurriculumContext.model_validate(multi_raw["curricula"][0])
    req_multi_2024 = PlanRequest(
        request_id="reg-multi-2024",
        student_id="sim-reg-stu-1",
        curriculum=ctx_multi_2024.curriculum,
        completed_courses=[CompletedCourse(course_code="SIM-CS101", source_type="VERIFIED", confirmed=True)],
        candidate_courses=["SIM-CS201", "SIM-CS202", "SIM-CS204"],
        soft_preferences=SoftPreferences(target_credits=6.0, avoid_early_morning=True),
        is_simulated=True,
    )
    cases.append(("multi_2024_cs", req_multi_2024, ctx_multi_2024, True))

    ctx_multi_2025 = CurriculumContext.model_validate(multi_raw["curricula"][1])
    req_multi_2025 = PlanRequest(
        request_id="reg-multi-2025",
        student_id="sim-reg-stu-2",
        curriculum=ctx_multi_2025.curriculum,
        completed_courses=[CompletedCourse(course_code="SIM-DS101", source_type="VERIFIED", confirmed=True)],
        candidate_courses=["SIM-DS201", "SIM-DS202", "SIM-DS204"],
        soft_preferences=SoftPreferences(target_credits=7.0, avoid_early_morning=True),
        is_simulated=True,
    )
    cases.append(("multi_2025_ds", req_multi_2025, ctx_multi_2025, True))

    # 3, 4, 5: 三份独立模拟方案 fixture
    for name, filename, has_missing_schedule in (
        ("plan_2024_cs", "plan_2024_cs.json", False),
        ("plan_2024_fin", "plan_2024_fin.json", True),
        ("plan_2025_ds", "plan_2025_ds.json", True),
    ):
        raw = json.loads((FIXTURES_DIR / filename).read_text(encoding="utf-8"))
        req = PlanRequest.model_validate(raw["sample_request"])
        ctx = CurriculumContext.model_validate(raw["context"])
        cases.append((name, req, ctx, has_missing_schedule))

    return cases


def test_full_pipeline_across_all_five_simulated_curricula() -> None:
    """对五套模拟方案逐套执行校验、求解与对 A 方案情景模拟，全面验证隔离、UNKNOWN 与只读约束。"""
    cases = _load_all_curriculum_cases()
    assert len(cases) == 5

    for _name, req, ctx, has_missing_schedule in cases:
        target_cid = ctx.curriculum.curriculum_id
        own_course_codes = {c.course_code for c in ctx.courses if c.curriculum_id == target_cid}
        own_offering_ids = {o.offering_id for o in ctx.offerings if o.curriculum_id == target_cid}

        # 1. 输入校验
        val = validate_plan_input(req, ctx)
        assert val.is_valid is True

        # 2. 真实枚举求解
        res = solve(req, ctx)
        assert res.status in {"OK", "INSUFFICIENT_CANDIDATES"}
        assert len(res.candidates) >= 1

        for cand in res.candidates:
            # 已知硬约束零违规
            assert cand.valid is True
            assert all(issue.status != "FAIL" for issue in cand.hard_issues)

            # 课程、规则与教学班严格归属当前方案 curriculum_id
            assert set(cand.course_codes).issubset(own_course_codes)
            assert all(issue.curriculum_id == target_cid for issue in cand.hard_issues)
            assert set(cand.selected_offerings.values()).issubset(own_offering_ids)

            # 缺失教学班或先修规则时必须标 UNKNOWN，且不得出现“无早八”“无时间冲突”无依据结论
            time_issue = next(i for i in cand.hard_issues if i.code == "TIME_CONFLICT")
            if has_missing_schedule and time_issue.status == "UNKNOWN":
                assert cand.has_unknown is True
                assert cand.soft_score_detail is not None
                assert "无早八" not in cand.soft_score_detail.summary
                assert "无时间冲突" not in cand.soft_score_detail.summary
                # NEW-01：仅当学生启用了时间偏好且缺排课时间时，评分说明中才出现“待核实”
                if req.soft_preferences.avoid_early_morning or req.soft_preferences.prefer_free_friday:
                    assert "待核实" in cand.soft_score_detail.summary

        # 3. 对方案 A 做一次只读情景模拟，验证入参未变且带 SCENARIO 与未持久化说明
        plan_a = res.candidates[0]
        req_snap = copy.deepcopy(req.model_dump())
        ctx_snap = copy.deepcopy(ctx.model_dump())

        change = ScenarioChange(
            change_type="REMOVE_CANDIDATE",
            course_code=plan_a.course_codes[0],
            note=f"回归测试：假设不修 {plan_a.course_codes[0]}",
        )
        sim_res = simulate_scenario(req, ctx, change)
        assert req.model_dump() == req_snap
        assert ctx.model_dump() == ctx_snap
        assert sim_res.label == "SCENARIO"
        assert sim_res.persisted is False
        assert "未写入" in sim_res.persistence_notice


def test_unsat_curriculum_pipeline_explains_and_suggests_verified_relaxations() -> None:
    """对会触发无解的方案执行无解解释与放宽建议，确保结果隔离且建议有效。"""
    raw = json.loads((FIXTURES_DIR / "plan_2024_cs.json").read_text(encoding="utf-8"))
    req = PlanRequest.model_validate(raw["sample_request"]).model_copy(
        update={
            "candidate_courses": ["SIM-CS201", "SIM-CS203"],
            "hard_constraints": HardConstraints(min_credits=7.0, credit_bounds_is_hard=True),
        }
    )
    ctx = CurriculumContext.model_validate(raw["context"])

    res = solve(req, ctx)
    assert res.status == "UNSAT"
    exp = explain_infeasible(res, req, ctx)
    assert exp.status == "UNSAT"
    assert "TIME_CONFLICT" in exp.failed_check_counts

    sugs = suggest_relaxations(req, ctx)
    assert len(sugs) >= 1
    assert all(s.verified_valid_candidate_count >= 1 for s in sugs)


def test_sequential_and_reversed_order_solving_matches_isolated_solving() -> None:
    """多套方案先后连续求解、再交换顺序求解一遍，每套结果必须与单独求解时完全一致。"""
    cases = _load_all_curriculum_cases()

    isolated = {name: solve(req, ctx).model_dump() for name, req, ctx, _ in cases}
    forward = {name: solve(req, ctx).model_dump() for name, req, ctx, _ in cases}
    reversed_run = {name: solve(req, ctx).model_dump() for name, req, ctx, _ in reversed(cases)}

    for name, expected_dump in isolated.items():
        assert forward[name] == expected_dump
        assert reversed_run[name] == expected_dump

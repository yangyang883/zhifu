"""规划适配层第一阶段测试（归属校验、无损导出、字段全覆盖与字段映射规则）。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from planning.adapter import (
    InvalidCompletedCourseError,
    OwnershipMismatchError,
    UnsupportedSourceMappingError,
    convert_completed_course,
    convert_rule_issue,
    export_plan_result,
    export_scenario_result,
    map_completed_source,
    restore_plan_result,
    restore_scenario_result,
    verify_result_ownership,
)
from planning.contracts import (
    CurriculumContext,
    CurriculumKey,
    HardConstraints,
    InfeasibilityExplanation,
    PlanCandidate,
    PlanRequest,
    PlanResult,
    RelaxationSuggestion,
    RuleIssue,
    ScenarioChange,
    ScenarioDiff,
    ScenarioResult,
    SoftScoreResult,
)
from planning.relaxation import suggest_relaxations
from planning.scenario import simulate_scenario
from planning.solver import solve

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "planning" / "fixtures"


def _load_fixture(filename: str) -> tuple[PlanRequest, CurriculumContext]:
    """读取模拟方案 fixture（全部课程代码均以 SIM- 开头）。"""
    raw = json.loads((FIXTURES_DIR / filename).read_text(encoding="utf-8"))
    return (
        PlanRequest.model_validate(raw["sample_request"]),
        CurriculumContext.model_validate(raw["context"]),
    )


def test_ownership_verification_rejects_student_and_each_curriculum_field_mismatch() -> None:
    """归属校验：学生标识不一致、五字段中任意一个不一致、或缺失时均应拒绝导出。"""
    req, ctx = _load_fixture("plan_2024_cs.json")
    res = solve(req, ctx)
    outer_key = req.curriculum

    # 1. 完全一致时可正常校验与导出，且每条规则问题携带外层完整方案键
    verify_result_ownership(res, req.student_id, outer_key)
    exported = export_plan_result(res, req.student_id, outer_key)
    assert exported["curriculum"] == outer_key.model_dump(mode="json")
    for cand in exported["candidates"]:
        for issue in cand["hard_issues"]:
            assert issue["curriculum"] == outer_key.model_dump(mode="json")

    # 2. 学生标识不一致
    with pytest.raises(OwnershipMismatchError, match="学生标识"):
        export_plan_result(res, "sim-other-student", outer_key)

    # 3. 五个方案键字段逐一测试不一致
    mutations = [
        ("cohort", 2025),
        ("major_code", "SIM-OTHER"),
        ("program_track", "honors"),
        ("curriculum_id", "sim-other-2024"),
        ("curriculum_version", "sim-v2"),
    ]
    for field_name, bad_val in mutations:
        bad_key = outer_key.model_copy(update={field_name: bad_val})
        with pytest.raises(OwnershipMismatchError, match=field_name):
            export_plan_result(res, req.student_id, bad_key)

    # 4. 学生标识缺失（外层或结果侧）
    with pytest.raises(OwnershipMismatchError, match="学生标识"):
        export_plan_result(res, "   ", outer_key)
    bad_student_res = res.model_construct(**{**res.model_dump(), "student_id": ""})
    with pytest.raises(OwnershipMismatchError, match="学生标识"):
        export_plan_result(bad_student_res, req.student_id, outer_key)

    # 5. 培养方案键缺失（外层或结果侧）
    with pytest.raises(OwnershipMismatchError, match="培养方案键"):
        export_plan_result(res, req.student_id, None)  # type: ignore[arg-type]
    bad_key_res = res.model_construct(**{**res.model_dump(), "curriculum": None})
    with pytest.raises(OwnershipMismatchError, match="培养方案键"):
        export_plan_result(bad_key_res, req.student_id, outer_key)


def test_lossless_export_and_restore_across_all_five_plan_statuses_and_scenario() -> None:
    """无损导出：对 OK / INSUFFICIENT_CANDIDATES / UNSAT / UNKNOWN / INVALID 及情景模拟做 JSON 往返均与原结果一致。"""
    req_cs, ctx_cs = _load_fixture("plan_2024_cs.json")

    # 1. OK（求解成功）
    res_ok = solve(req_cs, ctx_cs)
    assert res_ok.status == "OK"
    roundtrip_ok = restore_plan_result(
        json.loads(json.dumps(export_plan_result(res_ok, req_cs.student_id, req_cs.curriculum)))
    )
    assert roundtrip_ok == res_ok

    # 2. INSUFFICIENT_CANDIDATES（候选不足）
    req_one = req_cs.model_copy(update={"candidate_courses": ["SIM-CS201", "SIM-CS301"]})
    res_one = solve(req_one, ctx_cs)
    assert res_one.status == "INSUFFICIENT_CANDIDATES"
    roundtrip_one = restore_plan_result(
        json.loads(json.dumps(export_plan_result(res_one, req_one.student_id, req_one.curriculum)))
    )
    assert roundtrip_one == res_one

    # 3. UNSAT（无解 + 放宽建议）
    req_unsat = req_cs.model_copy(
        update={
            "candidate_courses": ["SIM-CS201", "SIM-CS203"],
            "hard_constraints": HardConstraints(min_credits=7.0, credit_bounds_is_hard=True),
        }
    )
    res_unsat = solve(req_unsat, ctx_cs)
    sugs = suggest_relaxations(req_unsat, ctx_cs)
    assert res_unsat.status == "UNSAT" and len(sugs) >= 1
    exported_unsat = json.loads(
        json.dumps(
            export_plan_result(res_unsat, req_unsat.student_id, req_unsat.curriculum, relaxations=sugs)
        )
    )
    assert len(exported_unsat["relaxations"]) == len(sugs)
    assert [RelaxationSuggestion.model_validate(r) for r in exported_unsat["relaxations"]] == sugs
    assert restore_plan_result(exported_unsat) == res_unsat

    # 4. UNKNOWN（目录待核实导致无法判定无解）
    pending_ctx = ctx_cs.model_copy(update={"catalog_evidence_state": "PENDING"})
    req_pending = req_cs.model_copy(
        update={
            "candidate_courses": ["SIM-CS301"],
            "hard_constraints": HardConstraints(min_credits=10.0, credit_bounds_is_hard=True),
        }
    )
    res_unknown = solve(req_pending, pending_ctx)
    assert res_unknown.status == "UNKNOWN"
    roundtrip_unknown = restore_plan_result(
        json.loads(
            json.dumps(export_plan_result(res_unknown, req_pending.student_id, req_pending.curriculum))
        )
    )
    assert roundtrip_unknown == res_unknown

    # 5. INVALID（输入无效：跨方案课程）
    req_invalid = req_cs.model_copy(update={"candidate_courses": ["SIM-CS201", "SIM-DS301"]})
    res_invalid = solve(req_invalid, ctx_cs)
    assert res_invalid.status == "INVALID"
    roundtrip_invalid = restore_plan_result(
        json.loads(
            json.dumps(export_plan_result(res_invalid, req_invalid.student_id, req_invalid.curriculum))
        )
    )
    assert roundtrip_invalid == res_invalid

    # 6. ScenarioResult（情景模拟往返无损）
    change = ScenarioChange(
        change_type="REMOVE_CANDIDATE",
        course_code="SIM-CS101",
        note="假设暂未修读 SIM-CS101",
    )
    sim = simulate_scenario(
        req_cs.model_copy(update={"candidate_courses": ["SIM-CS201", "SIM-CS202"]}),
        ctx_cs,
        change,
    )
    exported_sim = json.loads(
        json.dumps(export_scenario_result(sim, req_cs.student_id, req_cs.curriculum))
    )
    assert restore_scenario_result(exported_sim) == sim


def test_exported_data_covers_every_declared_model_field() -> None:
    """字段覆盖哨兵测试：逐个检查各模型定义的全部字段都出现在导出数据中，防止未来新增字段漏导出。"""
    req_cs, ctx_cs = _load_fixture("plan_2024_cs.json")

    # 覆盖 PlanResult / PlanCandidate / SoftScoreResult / RuleIssue
    res_ok = solve(req_cs, ctx_cs)
    exp_ok = export_plan_result(res_ok, req_cs.student_id, req_cs.curriculum)

    assert set(PlanResult.model_fields.keys()).issubset(exp_ok.keys())
    cand_dict = exp_ok["candidates"][0]
    assert set(PlanCandidate.model_fields.keys()).issubset(cand_dict.keys())
    assert set(SoftScoreResult.model_fields.keys()).issubset(cand_dict["soft_score_detail"].keys())

    issue_dict = cand_dict["hard_issues"][0]
    expected_rule_fields = (set(RuleIssue.model_fields.keys()) - {"curriculum_id"}) | {
        "curriculum",
        "verified_at",
        "unknown_reason",
    }
    assert expected_rule_fields.issubset(issue_dict.keys())

    # 覆盖 InfeasibilityExplanation 与 RelaxationSuggestion
    req_unsat = req_cs.model_copy(
        update={
            "candidate_courses": ["SIM-CS201", "SIM-CS203"],
            "hard_constraints": HardConstraints(min_credits=7.0, credit_bounds_is_hard=True),
        }
    )
    res_unsat = solve(req_unsat, ctx_cs)
    sugs = suggest_relaxations(req_unsat, ctx_cs)
    exp_unsat = export_plan_result(
        res_unsat, req_unsat.student_id, req_unsat.curriculum, relaxations=sugs
    )
    assert set(InfeasibilityExplanation.model_fields.keys()).issubset(
        exp_unsat["infeasibility_detail"].keys()
    )
    assert set(RelaxationSuggestion.model_fields.keys()).issubset(exp_unsat["relaxations"][0].keys())

    # 覆盖 ScenarioResult / ScenarioDiff / ScenarioChange
    sim = simulate_scenario(
        req_cs.model_copy(update={"candidate_courses": ["SIM-CS201", "SIM-CS202"]}),
        ctx_cs,
        ScenarioChange(change_type="REMOVE_CANDIDATE", course_code="SIM-CS101"),
    )
    exp_sim = export_scenario_result(sim, req_cs.student_id, req_cs.curriculum)
    assert set(ScenarioResult.model_fields.keys()).issubset(exp_sim.keys())
    assert set(ScenarioDiff.model_fields.keys()).issubset(exp_sim["diff"].keys())
    assert set(ScenarioChange.model_fields.keys()).issubset(exp_sim["change"].keys())


def test_source_mapping_covers_all_defined_and_error_combinations() -> None:
    """来源映射：覆盖规定表中的全部组合及未规定组合的报错。"""
    assert map_completed_source("user", False) == "USER_DECLARED"
    assert map_completed_source("user", True) == "USER_DECLARED"
    assert map_completed_source("mock", False) == "SIMULATED"
    assert map_completed_source("mock", True) == "SIMULATED"
    assert map_completed_source("system", True) == "VERIFIED"

    # 未规定组合必须直接报错，不自行推测
    with pytest.raises(UnsupportedSourceMappingError, match="组长确认"):
        map_completed_source("system", False)
    with pytest.raises(UnsupportedSourceMappingError, match="组长确认"):
        map_completed_source("qwen", False)
    with pytest.raises(UnsupportedSourceMappingError):
        map_completed_source("qwen", True)
    with pytest.raises(UnsupportedSourceMappingError):
        map_completed_source("unknown_source", True)


def test_completed_course_conversion_enforces_explicit_completion_status() -> None:
    """已修课程转换：三种修读状态可正确转换；缺少或非法修读状态时直接报错，不补默认值。"""
    passed = convert_completed_course(
        {
            "course_code": "SIM-CS101",
            "completion_status": "PASSED",
            "source": "system",
            "has_official_evidence": True,
        }
    )
    assert passed.completion_status == "PASSED"
    assert passed.source_type == "VERIFIED"
    assert passed.confirmed is True

    failed = convert_completed_course(
        {
            "course_code": "SIM-CS102",
            "completion_status": "FAILED",
            "source": "user",
            "has_official_evidence": False,
        }
    )
    assert failed.completion_status == "FAILED"
    assert failed.source_type == "USER_DECLARED"
    assert failed.confirmed is False

    in_prog = convert_completed_course(
        {
            "course_code": "SIM-CS103",
            "completion_status": "IN_PROGRESS",
            "source": "mock",
            "has_official_evidence": False,
        }
    )
    assert in_prog.completion_status == "IN_PROGRESS"
    assert in_prog.source_type == "SIMULATED"

    # 缺少修读状态、为 None 或取值非法时必须报错，绝不使用默认 PASSED
    with pytest.raises(InvalidCompletedCourseError, match="completion_status"):
        convert_completed_course(
            {"course_code": "SIM-CS101", "source": "user", "has_official_evidence": False}
        )
    with pytest.raises(InvalidCompletedCourseError, match="completion_status"):
        convert_completed_course(
            {
                "course_code": "SIM-CS101",
                "completion_status": None,
                "source": "user",
                "has_official_evidence": False,
            }
        )
    with pytest.raises(InvalidCompletedCourseError, match="非法"):
        convert_completed_course(
            {
                "course_code": "SIM-CS101",
                "completion_status": "WITHDRAWN",
                "source": "user",
                "has_official_evidence": False,
            }
        )


def test_rule_issue_conversion_handles_all_three_statuses_and_outer_curriculum() -> None:
    """规则问题转换：核实时间、未知原因、规则码与涉及课程均符合约定，完整方案键严格取自外层。"""
    outer_key = CurriculumKey(
        cohort=2024,
        major_code="SIM-CS",
        program_track="standard",
        curriculum_id="sim-cs-2024",
        curriculum_version="sim-v1",
    )
    ts = datetime(2026, 12, 5, 10, 0, 0, tzinfo=timezone.utc)

    # 1. PASS 且有 source_ref -> 保留 verified_at，unknown_reason 为 None
    pass_issue = RuleIssue(
        rule_id="hard-course-exists",
        code="COURSE_EXISTS",
        status="PASS",
        message="候选课程存在。",
        course_codes=["SIM-CS201"],
        evidence_level="SOURCE_BACKED",
        source_ref="sim-doc:cs-2024#catalog",
        curriculum_id="sim-cs-2024",
    )
    conv_pass = convert_rule_issue(pass_issue, outer_key, verified_at=ts)
    assert conv_pass["verified_at"] == ts.isoformat()
    assert conv_pass["unknown_reason"] is None
    assert conv_pass["code"] == "COURSE_EXISTS"
    assert conv_pass["course_codes"] == ["SIM-CS201"]
    assert conv_pass["evidence_level"] == "SOURCE_BACKED"
    assert conv_pass["curriculum"] == outer_key.model_dump(mode="json")

    # 2. FAIL 且有 source_ref -> 保留 verified_at，unknown_reason 为 None
    fail_issue = RuleIssue(
        rule_id="hard-time-conflict",
        code="TIME_CONFLICT",
        status="FAIL",
        message="周一第4节重叠。",
        course_codes=["SIM-CS201", "SIM-CS203"],
        evidence_level="SOURCE_BACKED",
        source_ref="sim-schedule:cs-2024",
        curriculum_id="sim-cs-2024",
    )
    conv_fail = convert_rule_issue(fail_issue, outer_key, verified_at=ts)
    assert conv_fail["verified_at"] == ts.isoformat()
    assert conv_fail["unknown_reason"] is None
    assert conv_fail["course_codes"] == ["SIM-CS201", "SIM-CS203"]

    # 3. PASS 但无 source_ref -> verified_at 必须为 None
    no_ref_issue = pass_issue.model_copy(update={"source_ref": None})
    conv_no_ref = convert_rule_issue(no_ref_issue, outer_key, verified_at=ts)
    assert conv_no_ref["source_ref"] is None
    assert conv_no_ref["verified_at"] is None
    assert conv_no_ref["unknown_reason"] is None

    # 4. UNKNOWN 即使传入 verified_at 与 source_ref -> verified_at 为 None，unknown_reason 取 message
    unk_issue = RuleIssue(
        rule_id="hard-prereq",
        code="PREREQUISITE_MET",
        status="UNKNOWN",
        message="先修规则为 PARTIAL，待核实。",
        course_codes=["SIM-CS204"],
        evidence_level="UNKNOWN",
        source_ref="sim-doc:draft",
        curriculum_id="sim-ignored-inner-id",
    )
    conv_unk = convert_rule_issue(unk_issue, outer_key, verified_at=ts)
    assert conv_unk["verified_at"] is None
    assert conv_unk["unknown_reason"] == unk_issue.message
    # 完整培养方案键严格取自外层上下文，不取内部 curriculum_id
    assert conv_unk["curriculum"] == outer_key.model_dump(mode="json")

"""规划适配层第一阶段测试（归属校验、无损导出、字段全覆盖与字段映射规则）。"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from backend.app.contracts.v3 import (
    ChatTurnResponse,
    CompletedCourseRecord,
    PlanningResultPayload,
)
from backend.app.contracts.v3 import (
    RuleIssue as V3RuleIssue,
)
from planning.adapter import (
    InvalidCompletedCourseError,
    OwnershipMismatchError,
    UnsupportedSourceMappingError,
    build_v3_chat_turn_response,
    build_v3_completed_course_record,
    build_v3_planning_payload,
    build_v3_rule_issue,
    build_v3_scenario_planning_payload,
    convert_completed_course,
    convert_rule_issue,
    export_plan_result,
    export_scenario_result,
    map_completed_source,
    planning_payload,
    planning_payload_to_plain_dict,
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
    ts = datetime(2026, 12, 5, 10, 0, 0, tzinfo=UTC)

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
        curriculum_id="sim-cs-2024",
    )
    conv_unk = convert_rule_issue(unk_issue, outer_key, verified_at=ts)
    assert conv_unk["verified_at"] is None
    assert conv_unk["unknown_reason"] == unk_issue.message
    # 完整培养方案键取自外层上下文，且已校验 curriculum_id 一致
    assert conv_unk["curriculum"] == outer_key.model_dump(mode="json")


def test_convert_rule_issue_rejects_mismatched_curriculum_id() -> None:
    """convert_rule_issue（及经由其导出的入口）在规则与外层方案 curriculum_id 冲突时应拒绝转换。"""
    outer_key = CurriculumKey(
        cohort=2024,
        major_code="SIM-CS",
        program_track="standard",
        curriculum_id="sim-cs-2024",
        curriculum_version="sim-v1",
    )
    foreign_issue = RuleIssue(
        rule_id="hard-prereq-foreign",
        code="PREREQUISITE_MET",
        status="FAIL",
        message="跨方案规则不应混入当前方案。",
        course_codes=["SIM-DS301"],
        evidence_level="SOURCE_BACKED",
        source_ref="sim-doc:ds-2025#prereq",
        curriculum_id="sim-ds-2025",
    )
    with pytest.raises(ValueError, match=r"^Planning rule belongs to another curriculum$"):
        convert_rule_issue(foreign_issue, outer_key)

    # 顶层结果归属一致但内部 errors 混入跨方案规则时，export_plan_result 与 planning_payload 均应拒绝
    req, _ = _load_fixture("plan_2024_cs.json")
    polluted_result = PlanResult(
        request_id=req.request_id,
        student_id=req.student_id,
        curriculum=outer_key,
        status="INVALID",
        errors=[foreign_issue],
        is_simulated=True,
    )
    with pytest.raises(ValueError, match=r"^Planning rule belongs to another curriculum$"):
        export_plan_result(polluted_result, req.student_id, outer_key)
    with pytest.raises(ValueError, match=r"^Planning rule belongs to another curriculum$"):
        planning_payload(polluted_result, req)


# =============================================================================
# 第二阶段：对接 contracts-v3.0-rc3 公共契约测试
# =============================================================================


def test_v3_contract_docking_roundtrip_across_all_five_statuses_and_scenario() -> None:
    """对 OK、INSUFFICIENT_CANDIDATES、UNSAT、UNKNOWN、INVALID 及情景模拟，构造契约结构并转回普通数据逐字段一致。"""
    req, ctx = _load_fixture("plan_2024_cs.json")
    shared_keys = (
        "request_id",
        "student_id",
        "curriculum",
        "is_simulated",
        "candidates",
        "status",
        "truncated",
        "enumerated_count",
        "infeasibility_detail",
        "errors",
        "warnings",
    )

    # 1. OK
    ok_res = solve(req, ctx)
    assert ok_res.status == "OK"
    ok_exported = export_plan_result(ok_res, req.student_id, req.curriculum)
    ok_payload = build_v3_planning_payload(ok_exported, req.student_id, req.curriculum)
    assert isinstance(ok_payload, PlanningResultPayload)
    assert ok_payload.is_simulated is True
    assert all(cand.is_simulated is True for cand in ok_payload.plan_candidates)
    ok_plain = planning_payload_to_plain_dict(ok_payload)
    for key in shared_keys:
        assert ok_plain[key] == ok_exported[key]

    # 2. INSUFFICIENT_CANDIDATES
    insuff_req = req.model_copy(
        update={
            "request_id": "req-v3-insuff",
            "candidate_courses": ["SIM-CS201"],
            "hard_constraints": HardConstraints(min_credits=3.0, max_credits=4.0),
        }
    )
    insuff_res = solve(insuff_req, ctx)
    assert insuff_res.status == "INSUFFICIENT_CANDIDATES"
    insuff_exported = export_plan_result(insuff_res, insuff_req.student_id, insuff_req.curriculum)
    insuff_payload = build_v3_planning_payload(
        insuff_exported, insuff_req.student_id, insuff_req.curriculum
    )
    assert insuff_payload.is_simulated is True
    insuff_plain = planning_payload_to_plain_dict(insuff_payload)
    for key in shared_keys:
        assert insuff_plain[key] == insuff_exported[key]

    # 3. UNSAT（含放宽建议）
    unsat_req = req.model_copy(
        update={
            "request_id": "req-v3-unsat",
            "candidate_courses": ["SIM-CS201", "SIM-CS203"],
            "hard_constraints": HardConstraints(min_credits=7.0, credit_bounds_is_hard=True),
        }
    )
    unsat_res = solve(unsat_req, ctx)
    assert unsat_res.status == "UNSAT"
    relaxations = suggest_relaxations(unsat_req, ctx)
    assert len(relaxations) >= 1
    unsat_exported = export_plan_result(
        unsat_res, unsat_req.student_id, unsat_req.curriculum, relaxations=relaxations
    )
    unsat_payload = build_v3_planning_payload(
        unsat_exported, unsat_req.student_id, unsat_req.curriculum
    )
    assert unsat_payload.is_simulated is True
    assert unsat_payload.infeasibility is not None
    assert unsat_payload.infeasibility.is_simulated is True
    assert len(unsat_payload.relaxations) == len(relaxations)
    unsat_plain = planning_payload_to_plain_dict(unsat_payload)
    for key in (*shared_keys, "relaxations"):
        assert unsat_plain[key] == unsat_exported[key]

    # 4. UNKNOWN（目录待核实）
    pending_ctx = ctx.model_copy(update={"catalog_evidence_state": "PENDING"})
    unk_req = req.model_copy(
        update={
            "request_id": "req-v3-unknown",
            "candidate_courses": ["SIM-CS301"],
            "hard_constraints": HardConstraints(min_credits=10.0, credit_bounds_is_hard=True),
        }
    )
    unk_res = solve(unk_req, pending_ctx)
    assert unk_res.status == "UNKNOWN"
    unk_exported = export_plan_result(unk_res, unk_req.student_id, unk_req.curriculum)
    unk_payload = build_v3_planning_payload(unk_exported, unk_req.student_id, unk_req.curriculum)
    assert unk_payload.is_simulated is True
    unk_plain = planning_payload_to_plain_dict(unk_payload)
    for key in shared_keys:
        assert unk_plain[key] == unk_exported[key]

    # 5. INVALID（输入无效：跨方案课程）
    inv_req = req.model_copy(
        update={"request_id": "req-v3-invalid", "candidate_courses": ["SIM-CS201", "SIM-FIN201"]}
    )
    inv_res = solve(inv_req, ctx)
    assert inv_res.status == "INVALID"
    inv_exported = export_plan_result(inv_res, inv_req.student_id, inv_req.curriculum)
    inv_payload = build_v3_planning_payload(inv_exported, inv_req.student_id, inv_req.curriculum)
    assert inv_payload.is_simulated is True
    inv_plain = planning_payload_to_plain_dict(inv_payload)
    for key in shared_keys:
        assert inv_plain[key] == inv_exported[key]

    # 6. ScenarioResult（情景模拟）
    scenario = simulate_scenario(
        req,
        ctx,
        ScenarioChange(change_type="REMOVE_CANDIDATE", course_code="SIM-CS202", note="模拟放弃 SIM-CS202"),
    )
    scen_exported = export_scenario_result(scenario, req.student_id, req.curriculum)
    scen_payload = build_v3_scenario_planning_payload(
        scen_exported, req.student_id, req.curriculum
    )
    assert scen_payload.is_simulated is True
    assert scen_payload.scenario_diff is not None
    scen_plain = planning_payload_to_plain_dict(scen_payload)
    for key in shared_keys:
        assert scen_plain[key] == scen_exported["simulated_result"][key]
    assert scen_plain["scenario_diff"] == scen_exported["diff"]


def test_v3_chat_turn_response_json_roundtrip_and_legacy_plans_preserved() -> None:
    """将结构化规划结果装入 ChatTurnResponse 后，JSON 往返内容不变，且原有 plans 文本列表可正常填写。"""
    req, ctx = _load_fixture("plan_2024_cs.json")
    ok_res = solve(req, ctx)
    exported = export_plan_result(ok_res, req.student_id, req.curriculum)
    payload = build_v3_planning_payload(exported, req.student_id, req.curriculum)

    legacy_plans = [
        "方案 A：SIM-CS201 + SIM-CS202（7.0 学分，模拟数据）",
        "方案 B：SIM-CS202 + SIM-CS203（6.0 学分，模拟数据）",
    ]
    response = build_v3_chat_turn_response(
        payload,
        message="已基于模拟培养方案生成 2 个候选选课方案。",
        coverage="PENDING",
        status="mock",
        source="mock",
        plans=legacy_plans,
        session_id="sim-session-001",
    )
    assert isinstance(response, ChatTurnResponse)
    assert response.plans == legacy_plans
    assert response.planning is not None
    assert response.planning.is_simulated is True

    # JSON 序列化与反序列化往返完全一致
    raw_json = response.model_dump_json()
    restored = ChatTurnResponse.model_validate_json(raw_json)
    assert restored == response
    assert restored.plans == legacy_plans
    assert restored.planning is not None
    assert restored.planning.is_simulated is True


def test_v3_planning_payload_rejects_ownership_mismatch_without_constructing() -> None:
    """归属校验不通过时，build_v3_planning_payload 与 build_v3_scenario_planning_payload 均不构造契约结构。"""
    req, ctx = _load_fixture("plan_2024_cs.json")
    ok_res = solve(req, ctx)
    exported = export_plan_result(ok_res, req.student_id, req.curriculum)

    with pytest.raises(OwnershipMismatchError, match="学生标识"):
        build_v3_planning_payload(exported, "stu-other", req.curriculum)

    wrong_key = req.curriculum.model_copy(update={"curriculum_id": "sim-fin-2024"})
    with pytest.raises(OwnershipMismatchError, match="curriculum_id"):
        build_v3_planning_payload(exported, req.student_id, wrong_key)

    scenario = simulate_scenario(
        req,
        ctx,
        ScenarioChange(change_type="REMOVE_CANDIDATE", course_code="SIM-CS202"),
    )
    scen_exported = export_scenario_result(scenario, req.student_id, req.curriculum)
    with pytest.raises(OwnershipMismatchError, match="major_code"):
        build_v3_scenario_planning_payload(
            scen_exported,
            req.student_id,
            req.curriculum.model_copy(update={"major_code": "SIM-FIN"}),
        )


def test_v3_rule_issue_and_completed_course_record_docking() -> None:
    """验证 RuleIssue（verified_at 为 datetime）与 CompletedCourseRecord 对接，未规定来源仍报错。"""
    outer_key = CurriculumKey(
        cohort=2024,
        major_code="SIM-CS",
        program_track="standard",
        curriculum_id="sim-cs-2024",
        curriculum_version="sim-v1",
    )
    ts = datetime(2026, 12, 5, 10, 0, 0, tzinfo=UTC)
    issue = RuleIssue(
        rule_id="hard-course-exists",
        code="COURSE_EXISTS",
        status="PASS",
        message="候选课程存在。",
        course_codes=["SIM-CS201"],
        evidence_level="SOURCE_BACKED",
        source_ref="sim-doc:cs-2024#catalog",
        curriculum_id="sim-cs-2024",
    )
    v3_issue = build_v3_rule_issue(convert_rule_issue(issue, outer_key, verified_at=ts))
    assert isinstance(v3_issue, V3RuleIssue)
    assert isinstance(v3_issue.verified_at, datetime)
    assert v3_issue.verified_at == ts
    assert v3_issue.code == "COURSE_EXISTS"
    assert v3_issue.course_codes == ["SIM-CS201"]
    assert v3_issue.evidence_level == "SOURCE_BACKED"
    assert v3_issue.curriculum == outer_key

    # CompletedCourseRecord 三种状态与已规定来源
    rec_verified = build_v3_completed_course_record(
        {
            "course_code": "SIM-CS101",
            "completion_status": "PASSED",
            "source": "system",
            "has_official_evidence": True,
            "source_ref": "sim-registrar:2024-fall",
        },
        student_id="stu-sim-001",
        curriculum=outer_key,
    )
    assert isinstance(rec_verified, CompletedCourseRecord)
    assert rec_verified.completion_status == "PASSED"
    assert rec_verified.source_type == "VERIFIED"
    assert rec_verified.confirmed is True

    rec_mock = build_v3_completed_course_record(
        {
            "course_code": "SIM-CS102",
            "completion_status": "IN_PROGRESS",
            "source": "mock",
            "has_official_evidence": False,
        },
        student_id="stu-sim-001",
        curriculum=outer_key,
    )
    assert rec_mock.completion_status == "IN_PROGRESS"
    assert rec_mock.source_type == "SIMULATED"

    # qwen 与无教务证据的 system 契约仍未规定，继续报错
    with pytest.raises(UnsupportedSourceMappingError, match="组长确认"):
        build_v3_completed_course_record(
            {
                "course_code": "SIM-CS103",
                "completion_status": "FAILED",
                "source": "qwen",
                "has_official_evidence": False,
            },
            student_id="stu-sim-001",
            curriculum=outer_key,
        )

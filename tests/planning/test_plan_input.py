"""D2 规划输入校验与待选课程过滤测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from planning.contracts import (
    CompletedCourse,
    Course,
    CurriculumContext,
    CurriculumKey,
    HardConstraints,
    PlanRequest,
)
from planning.validators import validate_plan_input

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "planning" / "fixtures"


def _load_plan_fixture(filename: str) -> tuple[PlanRequest, CurriculumContext]:
    """读取单个模拟方案 fixture 并构造 PlanRequest 与 CurriculumContext。"""
    raw = json.loads((FIXTURES_DIR / filename).read_text(encoding="utf-8"))
    assert raw["is_simulated"] is True
    context = CurriculumContext.model_validate(raw["context"])
    request = PlanRequest.model_validate(raw["sample_request"])
    return request, context


def test_three_plan_fixtures_load_cleanly() -> None:
    """三份差异明显的模拟方案 fixture（2024 级两套、2025 级一套）均应通过结构校验。"""
    for filename in ("plan_2024_cs.json", "plan_2024_fin.json", "plan_2025_ds.json"):
        req, ctx = _load_plan_fixture(filename)
        assert req.is_simulated is True
        assert ctx.is_simulated is True
        for course in ctx.courses:
            assert course.course_code.startswith("SIM-")


def test_reject_incomplete_or_mismatched_curriculum_key() -> None:
    """方案键存在空白字段或请求与上下文方案键不一致时，应直接拒绝。"""
    req_2024, ctx_2024 = _load_plan_fixture("plan_2024_cs.json")
    _, ctx_2025 = _load_plan_fixture("plan_2025_ds.json")

    # 请求与上下文方案键不一致
    mismatch_res = validate_plan_input(req_2024, ctx_2025)
    assert mismatch_res.is_valid is False
    assert any(err.code == "CURRICULUM_MISMATCH" for err in mismatch_res.errors)

    # contracts-v3.0-rc3 的 Identifier 启用了 strip_whitespace=True，直接构造纯空白键应触发 ValidationError
    with pytest.raises(ValidationError):
        CurriculumKey(
            cohort=2024,
            major_code="SIM-CS",
            program_track="standard",
            curriculum_id="   ",
            curriculum_version="sim-v1",
        )

    # 通过 model_construct 构造绕过 Pydantic 校验的纯空白键，validate_plan_input 仍应防御性拒绝
    blank_key = CurriculumKey.model_construct(
        cohort=2024,
        major_code="SIM-CS",
        program_track="standard",
        curriculum_id="   ",
        curriculum_version="sim-v1",
    )
    req_blank = req_2024.model_copy(update={"curriculum": blank_key})
    blank_res = validate_plan_input(req_blank, ctx_2024)
    assert blank_res.is_valid is False
    assert any(err.code == "CURRICULUM_KEY_INCOMPLETE" for err in blank_res.errors)


def test_reject_candidate_not_in_current_curriculum_with_details() -> None:
    """待选课程不在当前方案目录中时直接拒绝，错误信息必须包含课程代码与 curriculum_id。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    bad_req = req.model_copy(update={"candidate_courses": ["SIM-CS201", "SIM-DS301"]})

    res = validate_plan_input(bad_req, ctx)
    assert res.is_valid is False
    assert res.filtered_candidates == []
    course_errors = [err for err in res.errors if err.code == "COURSE_NOT_IN_CURRICULUM"]
    assert len(course_errors) == 1
    assert "SIM-DS301" in course_errors[0].message
    assert ctx.curriculum.curriculum_id in course_errors[0].message


def test_filter_completed_and_deduplicate_candidates() -> None:
    """已修课程应被剔除并记入警告（非错误），重复待选课程只保留一次。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    # sample_request 包含已修课程 SIM-CS101 和重复课程 SIM-CS201
    res = validate_plan_input(req, ctx)

    assert res.is_valid is True
    assert res.errors == []
    assert res.filtered_candidates == ["SIM-CS201", "SIM-CS202", "SIM-CS203"]
    assert any("SIM-CS101" in w and "剔除" in w for w in res.warnings)
    assert any("SIM-CS201" in w and "去重" in w for w in res.warnings)


def test_empty_candidates_after_filtering_returns_explicit_reason() -> None:
    """过滤后待选课程为空时，应返回明确结果与原因，不抛出未处理异常。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")

    # 情况 1：所有待选课程均已修
    all_done_req = req.model_copy(update={"candidate_courses": ["SIM-CS101"]})
    res_done = validate_plan_input(all_done_req, ctx)
    assert res_done.is_valid is False
    assert res_done.filtered_candidates == []
    assert any(err.code == "EMPTY_CANDIDATES" and "SIM-CS101" in err.message for err in res_done.errors)

    # 情况 2：原始待选列表本身为空
    empty_req = req.model_copy(update={"candidate_courses": []})
    res_empty = validate_plan_input(empty_req, ctx)
    assert res_empty.is_valid is False
    assert any(err.code == "EMPTY_CANDIDATES" for err in res_empty.errors)


def test_structural_rejection_for_negative_credits_and_bad_types() -> None:
    """学分为负数、字段类型错误等明显不合法输入应在结构校验阶段被拒绝。"""
    with pytest.raises(ValidationError):
        Course(
            course_code="SIM-BAD101",
            course_name="模拟课程：负学分测试",
            credits=-2.0,
            course_group="专业基础",
            curriculum_id="sim-cs-2024",
            is_simulated=True,
        )

    with pytest.raises(ValidationError):
        PlanRequest.model_validate(
            {
                "request_id": "req-bad-type",
                "student_id": "sim-stu-1",
                "curriculum": {
                    "cohort": "not-a-year",
                    "major_code": "SIM-CS",
                    "program_track": "standard",
                    "curriculum_id": "sim-cs-2024",
                    "curriculum_version": "sim-v1",
                },
                "candidate_courses": ["SIM-CS201"],
                "is_simulated": True,
            }
        )


def test_missing_schedule_recorded_as_unknown_and_separates_simulated_data() -> None:
    """缺少教学班上课时间时应把时间冲突记入 unknown_fields，且分开列出已核实与模拟数据。"""
    req_fin, ctx_fin = _load_plan_fixture("plan_2024_fin.json")
    res = validate_plan_input(req_fin, ctx_fin)

    assert res.is_valid is True
    assert "TIME_CONFLICT" in res.unknown_fields
    assert "offerings.SIM-FIN201.time_slots" in res.unknown_fields
    assert "offerings.SIM-FIN202.time_slots" in res.unknown_fields
    # 确认没有自行补出任何教学班
    assert ctx_fin.offerings == []
    # 模拟数据与已核实数据分开列出
    assert len(res.simulated_data_items) > 0
    assert "request:req-sim-2024-fin-001" in res.simulated_data_items
    assert "curriculum_context:sim-fin-2024" in res.simulated_data_items


def test_reject_cross_curriculum_completed_course() -> None:
    """已修课程显式携带其他方案编号时，整次请求应被拒绝。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    bad_req = req.model_copy(
        update={
            "completed_courses": [
                CompletedCourse(
                    course_code="SIM-DS101",
                    source_type="VERIFIED",
                    confirmed=True,
                    curriculum_id="sim-ds-2025",
                )
            ]
        }
    )
    res = validate_plan_input(bad_req, ctx)
    assert res.is_valid is False
    assert any(err.code == "CROSS_CURRICULUM" and "sim-ds-2025" in err.message for err in res.errors)


def test_reject_conflicting_required_and_excluded_courses() -> None:
    """同一课程同时出现在必选与排除列表时，输入校验应直接拒绝。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    bad_req = req.model_copy(
        update={
            "hard_constraints": HardConstraints(
                required_courses=["SIM-CS201"],
                excluded_courses=["SIM-CS201"],
            )
        }
    )
    res = validate_plan_input(bad_req, ctx)
    assert res.is_valid is False
    assert any(err.code == "CONFLICTING_CONSTRAINTS" and "SIM-CS201" in err.message for err in res.errors)


def test_reject_required_course_not_in_curriculum() -> None:
    """必选课程不在当前方案目录中时，输入校验应直接拒绝并写明课程号与方案号。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    bad_req = req.model_copy(
        update={
            "hard_constraints": HardConstraints(required_courses=["SIM-DS301"]),
        }
    )
    res = validate_plan_input(bad_req, ctx)
    assert res.is_valid is False
    assert any(
        err.code == "COURSE_NOT_IN_CURRICULUM"
        and "SIM-DS301" in err.message
        and ctx.curriculum.curriculum_id in err.message
        for err in res.errors
    )


def test_retake_passed_takes_precedence_over_failed_regardless_of_order() -> None:
    """同一门课同时存在 FAILED 与 PASSED 两条修读记录时，无论先后顺序均应按 PASSED 归并并剔除待选。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    passed_rec = CompletedCourse(
        course_code="SIM-CS101",
        source_type="VERIFIED",
        confirmed=True,
        completion_status="PASSED",
    )
    failed_rec = CompletedCourse(
        course_code="SIM-CS101",
        source_type="VERIFIED",
        confirmed=True,
        completion_status="FAILED",
    )

    for records in ([passed_rec, failed_rec], [failed_rec, passed_rec]):
        retake_req = req.model_copy(
            update={
                "completed_courses": records,
                "candidate_courses": ["SIM-CS101", "SIM-CS201"],
            }
        )
        res = validate_plan_input(retake_req, ctx)
        assert res.is_valid is True
        assert res.filtered_candidates == ["SIM-CS201"]
        assert any("SIM-CS101" in w and "剔除" in w for w in res.warnings)


def test_unconfirmed_user_declared_completed_is_not_filtered_out() -> None:
    """未确认的用户声明已修课程（USER_DECLARED 且 confirmed=False）不应在输入校验阶段被直接剔除。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    unconfirmed_req = req.model_copy(
        update={
            "completed_courses": [
                CompletedCourse(
                    course_code="SIM-CS101",
                    source_type="USER_DECLARED",
                    confirmed=False,
                    completion_status="PASSED",
                )
            ],
            "candidate_courses": ["SIM-CS101", "SIM-CS201"],
        }
    )
    res = validate_plan_input(unconfirmed_req, ctx)
    assert res.is_valid is True
    assert "SIM-CS101" in res.filtered_candidates
    assert "completed_courses.SIM-CS101" in res.unknown_fields
    assert "completed_course:SIM-CS101" not in res.verified_data_items
    assert any("SIM-CS101" in w and "未确认" in w for w in res.warnings)


def test_verified_data_items_only_counts_verified_completed_source() -> None:
    """verified_data_items 仅统计 source_type='VERIFIED'，不将已确认的 USER_DECLARED 或 SIMULATED 误计入。"""
    req, ctx = _load_plan_fixture("plan_2024_cs.json")
    mixed_req = req.model_copy(
        update={
            "completed_courses": [
                CompletedCourse(
                    course_code="SIM-CS101",
                    source_type="VERIFIED",
                    confirmed=True,
                    completion_status="PASSED",
                ),
                CompletedCourse(
                    course_code="SIM-CS201",
                    source_type="USER_DECLARED",
                    confirmed=True,
                    completion_status="PASSED",
                ),
                CompletedCourse(
                    course_code="SIM-CS202",
                    source_type="USER_DECLARED",
                    confirmed=False,
                    completion_status="PASSED",
                ),
                CompletedCourse(
                    course_code="SIM-CS203",
                    source_type="SIMULATED",
                    confirmed=True,
                    completion_status="PASSED",
                ),
            ],
            "candidate_courses": ["SIM-CS201", "SIM-CS202", "SIM-CS301"],
        }
    )

    res = validate_plan_input(mixed_req, ctx)
    assert res.is_valid is True
    # 1. VERIFIED -> 计入 verified_data_items
    assert "completed_course:SIM-CS101" in res.verified_data_items
    assert "completed_course:SIM-CS101" not in res.simulated_data_items
    assert "completed_courses.SIM-CS101" not in res.unknown_fields

    # 2. USER_DECLARED + confirmed=True -> 不计入 verified_data_items，也不计入 unknown_fields；已通过仍从待选剔除
    assert "completed_course:SIM-CS201" not in res.verified_data_items
    assert "completed_course:SIM-CS201" not in res.simulated_data_items
    assert "completed_courses.SIM-CS201" not in res.unknown_fields
    assert "SIM-CS201" not in res.filtered_candidates

    # 3. USER_DECLARED + confirmed=False -> 计入 unknown_fields，不计入 verified_data_items，不从待选剔除
    assert "completed_course:SIM-CS202" not in res.verified_data_items
    assert "completed_courses.SIM-CS202" in res.unknown_fields
    assert "SIM-CS202" in res.filtered_candidates

    # 4. SIMULATED -> 计入 simulated_data_items，不计入 verified_data_items
    assert "completed_course:SIM-CS203" in res.simulated_data_items
    assert "completed_course:SIM-CS203" not in res.verified_data_items
    assert "completed_courses.SIM-CS203" not in res.unknown_fields

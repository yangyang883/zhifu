"""D5 软约束评分测试（偏好变化影响排序、无目标学分不计分、权重与总分核验）。"""

from __future__ import annotations

from planning.contracts import (
    Course,
    CurriculumContext,
    CurriculumKey,
    Offering,
    PlanCandidate,
    PlanRequest,
    PrerequisiteRule,
    SoftPreferences,
    TimeSlot,
)
from planning.score import SOFT_SCORE_WEIGHTS, score_candidate
from planning.solver import solve


def _build_soft_test_env() -> tuple[PlanRequest, CurriculumContext]:
    """构造带早八课与周五下午课的模拟环境，用于验证软偏好排序与总分计算。"""
    key = CurriculumKey(
        cohort=2025,
        major_code="SIM-SOFT",
        program_track="standard",
        curriculum_id="sim-soft-2025",
        curriculum_version="sim-v1",
    )
    courses = [
        Course(
            course_code="SIM-S101",
            course_name="模拟课程：早八课程",
            credits=3.0,
            course_group="专业基础",
            curriculum_id="sim-soft-2025",
            evidence_state="VERIFIED",
            is_simulated=True,
        ),
        Course(
            course_code="SIM-S102",
            course_name="模拟课程：周五下午课程",
            credits=3.0,
            course_group="专业选修",
            curriculum_id="sim-soft-2025",
            evidence_state="VERIFIED",
            is_simulated=True,
        ),
        Course(
            course_code="SIM-S103",
            course_name="模拟课程：周三上午非早八课程",
            credits=4.0,
            course_group="核心必修",
            curriculum_id="sim-soft-2025",
            evidence_state="VERIFIED",
            is_simulated=True,
        ),
    ]
    prereqs = [
        PrerequisiteRule(
            rule_id=f"sim-pr-{c.course_code}",
            course_code=c.course_code,
            required_courses=[],
            curriculum_id="sim-soft-2025",
            evidence_state="VERIFIED",
        )
        for c in courses
    ]
    offerings = [
        Offering(
            offering_id="SIM-OFF-S101-01",
            course_code="SIM-S101",
            curriculum_id="sim-soft-2025",
            time_slots=[TimeSlot(day_of_week=1, start_period=1, end_period=2)],  # 早八
            evidence_state="VERIFIED",
            source_ref="sim-schedule:soft",
            is_simulated=True,
        ),
        Offering(
            offering_id="SIM-OFF-S102-01",
            course_code="SIM-S102",
            curriculum_id="sim-soft-2025",
            time_slots=[TimeSlot(day_of_week=5, start_period=5, end_period=6)],  # 周五下午
            evidence_state="VERIFIED",
            source_ref="sim-schedule:soft",
            is_simulated=True,
        ),
        Offering(
            offering_id="SIM-OFF-S103-01",
            course_code="SIM-S103",
            curriculum_id="sim-soft-2025",
            time_slots=[TimeSlot(day_of_week=3, start_period=3, end_period=4)],  # 非早八非周五下午
            evidence_state="VERIFIED",
            source_ref="sim-schedule:soft",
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
    req = PlanRequest(
        request_id="req-soft-001",
        student_id="sim-stu-soft",
        curriculum=key,
        completed_courses=[],
        candidate_courses=["SIM-S101", "SIM-S102", "SIM-S103"],
        soft_preferences=SoftPreferences(
            target_credits=6.0,
            avoid_early_morning=False,
            prefer_free_friday=False,
        ),
        is_simulated=True,
    )
    return req, ctx


def test_ranking_changes_when_preferences_change() -> None:
    """学生修改目标学分或避开早八/周五下午偏好后，候选排序应相应变化。"""
    req, ctx = _build_soft_test_env()

    # 目标 6 学分且无时间偏好 -> 优先选中 SIM-S101 + SIM-S102（恰好 6 学分）
    res_target_6 = solve(req, ctx)
    assert res_target_6.candidates[0].course_codes == ["SIM-S101", "SIM-S102"]

    # 开启避开早八与周五下午空闲、目标改为 4 学分 -> 优先选中 SIM-S103（无早八无周五下午）
    req_avoid = req.model_copy(
        update={
            "soft_preferences": SoftPreferences(
                target_credits=4.0,
                avoid_early_morning=True,
                prefer_free_friday=True,
            )
        }
    )
    res_avoid = solve(req_avoid, ctx)
    assert res_avoid.candidates[0].course_codes == ["SIM-S103"]
    assert res_avoid.candidates[0].course_codes != res_target_6.candidates[0].course_codes


def test_no_target_credits_skips_credit_item() -> None:
    """请求没有给出目标学分时，TARGET_CREDITS 评分项不应计分。"""
    req, ctx = _build_soft_test_env()
    req_no_target = req.model_copy(
        update={
            "soft_preferences": SoftPreferences(
                target_credits=None,
                avoid_early_morning=True,
                prefer_free_friday=False,
            )
        }
    )
    cand = PlanCandidate(
        candidate_id="cand-1",
        course_codes=["SIM-S101"],
        total_credits=3.0,
        valid=True,
        has_unknown=False,
        selected_offerings={"SIM-S101": "SIM-OFF-S101-01"},
    )
    detail = score_candidate(cand, req_no_target, ctx)
    assert "TARGET_CREDITS" not in detail.item_scores
    assert "AVOID_EARLY_MORNING" in detail.item_scores
    assert detail.based_on_simulated_schedule is True
    assert "模拟" in detail.summary
    assert any("早八" in item for item in detail.unmet_preferences)


def test_weights_and_total_score_calculation_exact() -> None:
    """权重之和与加权归一化总分计算应与公式完全一致。"""
    req, ctx = _build_soft_test_env()
    req_all = req.model_copy(
        update={
            "soft_preferences": SoftPreferences(
                target_credits=6.0,
                avoid_early_morning=True,
                prefer_free_friday=True,
            )
        }
    )
    # SIM-S101（早八2节，3学分）+ SIM-S103（无早八无周五下午，4学分）= 7学分（差1学分 -> 85分）
    # 避开早八：100 - 2*25 = 50分；周五下午空闲：100分
    cand = PlanCandidate(
        candidate_id="cand-weight",
        course_codes=["SIM-S101", "SIM-S103"],
        total_credits=7.0,
        valid=True,
        has_unknown=False,
        selected_offerings={
            "SIM-S101": "SIM-OFF-S101-01",
            "SIM-S103": "SIM-OFF-S103-01",
        },
    )
    detail = score_candidate(cand, req_all, ctx)
    assert detail.item_scores["TARGET_CREDITS"] == 85.0
    assert detail.item_scores["AVOID_EARLY_MORNING"] == 50.0
    assert detail.item_scores["FREE_FRIDAY_AFTERNOON"] == 100.0
    assert detail.weights == SOFT_SCORE_WEIGHTS

    expected_total = round((85.0 + 50.0 + 100.0) / sum(SOFT_SCORE_WEIGHTS.values()), 2)
    assert detail.total_score == expected_total
    assert len(detail.unmet_preferences) == 2

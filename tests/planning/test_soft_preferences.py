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
    # 权重表含四项，本用例只启用三项：逐项核对启用项权重，总分按启用项权重归一化
    assert detail.weights == {
        name: SOFT_SCORE_WEIGHTS[name]
        for name in ("TARGET_CREDITS", "AVOID_EARLY_MORNING", "FREE_FRIDAY_AFTERNOON")
    }

    expected_total = round((85.0 + 50.0 + 100.0) / sum(detail.weights.values()), 2)
    assert detail.total_score == expected_total
    assert len(detail.unmet_preferences) == 2


def _group_candidate(course_codes: list[str], total_credits: float) -> PlanCandidate:
    """构造课程组偏好评测用候选（不选教学班，分组计分不依赖排课）。"""
    return PlanCandidate(
        candidate_id="cand-group",
        course_codes=course_codes,
        total_credits=total_credits,
        valid=True,
        has_unknown=False,
    )


def test_preferred_groups_full_match_scores_100() -> None:
    """候选课程全部属于偏好课程组时，课程组偏好项应得 100 分。"""
    req, ctx = _build_soft_test_env()
    req_group = req.model_copy(
        update={"soft_preferences": SoftPreferences(preferred_course_groups=["专业基础"])}
    )
    detail = score_candidate(_group_candidate(["SIM-S101"], 3.0), req_group, ctx)
    assert detail.item_scores["PREFERRED_COURSE_GROUPS"] == 100.0
    assert detail.weights["PREFERRED_COURSE_GROUPS"] == 1.0
    assert detail.total_score == 100.0
    # 模拟课程目录上的得分必须如实标注
    assert detail.based_on_simulated_schedule is True
    assert "模拟课程目录" in detail.summary
    assert detail.unmet_preferences == []


def test_preferred_groups_partial_match_uses_ratio() -> None:
    """部分课程属于偏好课程组时按占比计分，并记录未满足偏好。"""
    req, ctx = _build_soft_test_env()
    req_group = req.model_copy(
        update={
            "soft_preferences": SoftPreferences(
                preferred_course_groups=["专业基础", "专业选修"]
            )
        }
    )
    cand = _group_candidate(["SIM-S101", "SIM-S102", "SIM-S103"], 10.0)
    detail = score_candidate(cand, req_group, ctx)
    assert detail.item_scores["PREFERRED_COURSE_GROUPS"] == 66.67
    assert any("1/3" in item for item in detail.unmet_preferences)


def test_preferred_groups_no_match_scores_zero() -> None:
    """候选课程全部不属于偏好课程组时得 0 分，但不应淘汰候选（软约束只排序）。"""
    req, ctx = _build_soft_test_env()
    req_group = req.model_copy(
        update={"soft_preferences": SoftPreferences(preferred_course_groups=["核心必修"])}
    )
    cand = _group_candidate(["SIM-S101", "SIM-S102"], 6.0)
    detail = score_candidate(cand, req_group, ctx)
    assert detail.item_scores["PREFERRED_COURSE_GROUPS"] == 0.0
    assert any("2/2" in item for item in detail.unmet_preferences)


def test_preferred_groups_empty_list_keeps_item_inactive() -> None:
    """未给出偏好课程组时，课程组偏好项不计分、不占权重、不记 unknown。"""
    req, ctx = _build_soft_test_env()
    detail = score_candidate(_group_candidate(["SIM-S101"], 3.0), req, ctx)
    assert "PREFERRED_COURSE_GROUPS" not in detail.item_scores
    assert "PREFERRED_COURSE_GROUPS" not in detail.weights
    assert "PREFERRED_COURSE_GROUPS" not in detail.unknown_items


def test_preferred_groups_unverified_or_missing_catalog_neutral() -> None:
    """分组证据未核实（PENDING）或目录缺课时，整项按中性分 50 计入 unknown，不脑补分组。"""
    req, ctx = _build_soft_test_env()
    req_group = req.model_copy(
        update={"soft_preferences": SoftPreferences(preferred_course_groups=["专业基础"])}
    )

    pending_courses = [
        c.model_copy(update={"evidence_state": "PENDING"}) if c.course_code == "SIM-S101" else c
        for c in ctx.courses
    ]
    ctx_pending = ctx.model_copy(update={"courses": pending_courses})
    detail_pending = score_candidate(_group_candidate(["SIM-S101"], 3.0), req_group, ctx_pending)
    assert "PREFERRED_COURSE_GROUPS" not in detail_pending.item_scores
    assert detail_pending.neutral_scored_items["PREFERRED_COURSE_GROUPS"] == 50.0
    assert "PREFERRED_COURSE_GROUPS" in detail_pending.unknown_items

    detail_missing = score_candidate(
        _group_candidate(["SIM-S101", "SIM-NOT-IN-CATALOG"], 6.0), req_group, ctx
    )
    assert detail_missing.neutral_scored_items["PREFERRED_COURSE_GROUPS"] == 50.0
    assert "PREFERRED_COURSE_GROUPS" in detail_missing.unknown_items


def test_preferred_groups_changes_ranking_between_equal_credit_candidates() -> None:
    """相同学分的候选组合，偏好课程组指向哪边，PLAN-A 就应翻转到哪边（区分度用例）。"""
    req, ctx = _build_soft_test_env()
    # SIM-S101(专业基础)+SIM-S103 与 SIM-S102(专业选修)+SIM-S103 同为 7 学分，
    # 学分接近度同分，排序差异只能来自课程组偏好
    req_a = req.model_copy(
        update={
            "soft_preferences": SoftPreferences(
                target_credits=7.0, preferred_course_groups=["专业基础"]
            )
        }
    )
    res_a = solve(req_a, ctx)
    assert res_a.candidates[0].course_codes == ["SIM-S101", "SIM-S103"]
    assert res_a.candidates[0].soft_score_detail.item_scores["PREFERRED_COURSE_GROUPS"] == 50.0

    req_b = req.model_copy(
        update={
            "soft_preferences": SoftPreferences(
                target_credits=7.0, preferred_course_groups=["专业选修"]
            )
        }
    )
    res_b = solve(req_b, ctx)
    assert res_b.candidates[0].course_codes == ["SIM-S102", "SIM-S103"]
    assert res_b.candidates[0].soft_score_detail.item_scores["PREFERRED_COURSE_GROUPS"] == 50.0
    assert res_a.candidates[0].course_codes != res_b.candidates[0].course_codes


def test_preferred_groups_normalizes_with_credit_item() -> None:
    """课程组偏好与学分接近度同时启用时，总分按两项等权归一化。"""
    req, ctx = _build_soft_test_env()
    req_both = req.model_copy(
        update={
            "soft_preferences": SoftPreferences(
                target_credits=6.0, preferred_course_groups=["专业基础"]
            )
        }
    )
    cand = _group_candidate(["SIM-S101", "SIM-S102"], 6.0)
    detail = score_candidate(cand, req_both, ctx)
    assert detail.item_scores["TARGET_CREDITS"] == 100.0
    assert detail.item_scores["PREFERRED_COURSE_GROUPS"] == 50.0
    assert detail.weights == {"TARGET_CREDITS": 1.0, "PREFERRED_COURSE_GROUPS": 1.0}
    assert detail.total_score == 75.0


def test_all_four_soft_preferences_use_equal_weights() -> None:
    req, ctx = _build_soft_test_env()
    req.soft_preferences = SoftPreferences(
        target_credits=7.0,
        avoid_early_morning=True,
        prefer_free_friday=True,
        preferred_course_groups=["专业基础"],
    )
    detail = score_candidate(_group_candidate(["SIM-S101", "SIM-S102"], 6.0), req, ctx)
    assert detail.item_scores == {
        "TARGET_CREDITS": 85.0,
        "AVOID_EARLY_MORNING": 50.0,
        "FREE_FRIDAY_AFTERNOON": 50.0,
        "PREFERRED_COURSE_GROUPS": 50.0,
    }
    assert detail.weights == dict.fromkeys(detail.item_scores, 1.0)
    assert detail.total_score == 58.75


def test_empty_candidate_skips_group_score_and_weight() -> None:
    req, ctx = _build_soft_test_env()
    req.soft_preferences = SoftPreferences(preferred_course_groups=["专业基础"])
    candidate = _group_candidate([], 0.0)
    detail = score_candidate(candidate, req, ctx)
    assert detail.item_scores == detail.neutral_scored_items == detail.weights == {}
    assert detail.unknown_items == []
    assert detail.total_score == 0.0

    req.soft_preferences.target_credits = 2.0
    detail = score_candidate(candidate, req, ctx)
    assert detail.weights == {"TARGET_CREDITS": 1.0}
    assert detail.total_score == 70.0

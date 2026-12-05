"""D5 缺失或未核实上课时间时的软评分与候选保留测试。"""

from __future__ import annotations

import json
from pathlib import Path

from planning.contracts import CurriculumContext, PlanCandidate, PlanRequest
from planning.score import score_candidate
from planning.solver import solve

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "planning" / "fixtures"


def _load_fixture(filename: str) -> tuple[PlanRequest, CurriculumContext]:
    """加载模拟方案 fixture。"""
    raw = json.loads((FIXTURES_DIR / filename).read_text(encoding="utf-8"))
    return (
        PlanRequest.model_validate(raw["sample_request"]),
        CurriculumContext.model_validate(raw["context"]),
    )


def test_missing_schedule_skips_time_preferences_and_marks_pending_verification() -> None:
    """缺少上课时间时，早八与周五两项不计分、记为无法判断，且文字说明写明“待核实”而非“无早八”。"""
    req_fin, ctx_fin = _load_fixture("plan_2024_fin.json")
    cand = PlanCandidate(
        candidate_id="cand-fin-1",
        course_codes=["SIM-FIN201", "SIM-FIN202"],
        total_credits=6.0,
        valid=True,
        has_unknown=True,
        unknown_count=2,
    )

    detail = score_candidate(cand, req_fin, ctx_fin)
    assert "AVOID_EARLY_MORNING" not in detail.item_scores
    assert "FREE_FRIDAY_AFTERNOON" not in detail.item_scores
    assert "AVOID_EARLY_MORNING" in detail.unknown_items
    assert "FREE_FRIDAY_AFTERNOON" in detail.unknown_items
    assert "待核实" in detail.summary
    assert "无早八" not in detail.summary
    assert "无时间冲突" not in detail.summary
    assert detail.based_on_simulated_schedule is False


def test_unknown_schedule_candidates_are_preserved_not_eliminated() -> None:
    """无 FAIL 但带 UNKNOWN（缺上课时间）的组合必须保留为有效候选，不被淘汰也不判无解。"""
    req_fin, ctx_fin = _load_fixture("plan_2024_fin.json")
    res = solve(req_fin, ctx_fin)

    assert res.status == "OK"
    assert len(res.candidates) == 2
    for cand in res.candidates:
        assert cand.valid is True
        assert cand.has_unknown is True
        assert cand.soft_score_detail is not None
        assert "AVOID_EARLY_MORNING" in cand.soft_score_detail.unknown_items
        assert "FREE_FRIDAY_AFTERNOON" in cand.soft_score_detail.unknown_items
        assert "无早八" not in cand.soft_score_detail.summary
        assert "无时间冲突" not in cand.soft_score_detail.summary


def test_verified_early_morning_ranks_ahead_of_missing_schedule() -> None:
    """ISSUE-02：目标学分相同且开启避开早八时，已核实含早八候选应排在缺上课时间候选之前。"""
    from planning.contracts import (
        Course,
        CurriculumKey,
        Offering,
        PrerequisiteRule,
        SoftPreferences,
        TimeSlot,
    )

    key = CurriculumKey(
        cohort=2025,
        major_code="SIM-FAIR",
        program_track="standard",
        curriculum_id="sim-fair-2025",
        curriculum_version="sim-v1",
    )
    courses = [
        Course(
            course_code="SIM-F1",
            course_name="模拟课程：缺少上课时间",
            credits=3.0,
            course_group="专业选修",
            curriculum_id="sim-fair-2025",
            evidence_state="VERIFIED",
            is_simulated=True,
        ),
        Course(
            course_code="SIM-F2",
            course_name="模拟课程：已核实含早八",
            credits=3.0,
            course_group="专业选修",
            curriculum_id="sim-fair-2025",
            evidence_state="VERIFIED",
            is_simulated=True,
        ),
    ]
    prereqs = [
        PrerequisiteRule(
            rule_id="pr-f1",
            course_code="SIM-F1",
            required_courses=[],
            curriculum_id="sim-fair-2025",
            evidence_state="VERIFIED",
        ),
        PrerequisiteRule(
            rule_id="pr-f2",
            course_code="SIM-F2",
            required_courses=[],
            curriculum_id="sim-fair-2025",
            evidence_state="VERIFIED",
        ),
    ]
    offerings = [
        Offering(
            offering_id="SIM-OFF-F2-01",
            course_code="SIM-F2",
            curriculum_id="sim-fair-2025",
            time_slots=[TimeSlot(day_of_week=1, start_period=1, end_period=2)],
            evidence_state="VERIFIED",
            source_ref="sim-schedule:fair",
            is_simulated=True,
        )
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
        request_id="req-issue-02",
        student_id="sim-stu-fair",
        curriculum=key,
        completed_courses=[],
        candidate_courses=["SIM-F1", "SIM-F2"],
        soft_preferences=SoftPreferences(target_credits=3.0, avoid_early_morning=True),
        is_simulated=True,
    )

    res = solve(req, ctx)
    assert len(res.candidates) == 2
    first, second = res.candidates[0], res.candidates[1]
    assert first.course_codes == ["SIM-F2"]
    assert second.course_codes == ["SIM-F1"]
    assert first.soft_score_detail is not None
    assert second.soft_score_detail is not None
    assert first.soft_score_detail.total_score == 75.0
    assert second.soft_score_detail.total_score == 75.0
    assert second.soft_score_detail.neutral_scored_items == {"AVOID_EARLY_MORNING": 50.0}
    assert "中性分" in second.soft_score_detail.summary
    assert "无早八" not in second.soft_score_detail.summary


def test_disabled_time_preferences_not_added_to_unknown_items() -> None:
    """NEW-01：未启用时间偏好时缺上课时间不计入 unknown_items；启用后才记入并按中性分计入。"""
    from planning.contracts import SoftPreferences

    req_fin, ctx_fin = _load_fixture("plan_2024_fin.json")
    cand = PlanCandidate(
        candidate_id="cand-new-01",
        course_codes=["SIM-FIN201", "SIM-FIN202"],
        total_credits=6.0,
        valid=True,
        has_unknown=True,
        unknown_count=2,
    )

    # 1. 不启用任何时间偏好 -> unknown_items 与 neutral_scored_items 均为空，说明不提早八/周五
    req_disabled = req_fin.model_copy(
        update={
            "soft_preferences": SoftPreferences(
                target_credits=6.0,
                avoid_early_morning=False,
                prefer_free_friday=False,
            )
        }
    )
    detail_disabled = score_candidate(cand, req_disabled, ctx_fin)
    assert detail_disabled.unknown_items == []
    assert detail_disabled.neutral_scored_items == {}
    assert detail_disabled.total_score == 100.0
    assert "早八" not in detail_disabled.summary
    assert "周五" not in detail_disabled.summary

    # 2. 启用两项时间偏好 -> 两项均记入 unknown_items 和 neutral_scored_items
    req_enabled = req_fin.model_copy(
        update={
            "soft_preferences": SoftPreferences(
                target_credits=6.0,
                avoid_early_morning=True,
                prefer_free_friday=True,
            )
        }
    )
    detail_enabled = score_candidate(cand, req_enabled, ctx_fin)
    assert detail_enabled.unknown_items == ["AVOID_EARLY_MORNING", "FREE_FRIDAY_AFTERNOON"]
    assert detail_enabled.neutral_scored_items == {
        "AVOID_EARLY_MORNING": 50.0,
        "FREE_FRIDAY_AFTERNOON": 50.0,
    }

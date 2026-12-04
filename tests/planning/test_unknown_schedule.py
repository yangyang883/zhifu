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

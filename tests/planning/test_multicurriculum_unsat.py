"""D6 多方案无解与放宽建议隔离测试：两套不同方案各跑一次，结果互不混用。"""

from __future__ import annotations

import json
from pathlib import Path

from planning.contracts import CurriculumContext, HardConstraints, PlanRequest
from planning.relaxation import suggest_relaxations
from planning.solver import solve

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "planning" / "fixtures"


def _load_fixture(filename: str) -> tuple[PlanRequest, CurriculumContext]:
    """加载模拟方案 fixture。"""
    raw = json.loads((FIXTURES_DIR / filename).read_text(encoding="utf-8"))
    return (
        PlanRequest.model_validate(raw["sample_request"]),
        CurriculumContext.model_validate(raw["context"]),
    )


def test_multicurriculum_unsat_and_relaxation_isolated() -> None:
    """2024 级与 2025 级两套方案各自触发无解与放宽建议，结果严格隔离、互不混用。"""
    req_2024, ctx_2024 = _load_fixture("plan_2024_cs.json")
    req_2025, ctx_2025 = _load_fixture("plan_2025_ds.json")

    # 2024 级无解场景：SIM-CS201 与 SIM-CS203 时间冲突，但硬性要求 >= 7 学分
    unsat_2024 = req_2024.model_copy(
        update={
            "candidate_courses": ["SIM-CS201", "SIM-CS203"],
            "hard_constraints": HardConstraints(min_credits=7.0, credit_bounds_is_hard=True),
        }
    )
    # 2025 级无解场景：SIM-DS201(3) + SIM-DS202(4) = 7 学分，但硬性要求 >= 10 学分
    unsat_2025 = req_2025.model_copy(
        update={
            "candidate_courses": ["SIM-DS201", "SIM-DS202"],
            "hard_constraints": HardConstraints(min_credits=10.0, credit_bounds_is_hard=True),
        }
    )

    res_2024 = solve(unsat_2024, ctx_2024)
    res_2025 = solve(unsat_2025, ctx_2025)

    assert res_2024.status == "UNSAT"
    assert res_2025.status == "UNSAT"
    assert res_2024.curriculum.curriculum_id == "sim-cs-2024"
    assert res_2025.curriculum.curriculum_id == "sim-ds-2025"

    # 确认两套无解说明中的课程互不污染
    assert res_2024.infeasibility_detail is not None
    assert res_2025.infeasibility_detail is not None
    assert all(c.startswith("SIM-CS") for c in res_2024.infeasibility_detail.most_involved_courses)
    assert all(c.startswith("SIM-DS") for c in res_2025.infeasibility_detail.most_involved_courses)

    sugs_2024 = suggest_relaxations(unsat_2024, ctx_2024)
    sugs_2025 = suggest_relaxations(unsat_2025, ctx_2025)
    assert len(sugs_2024) >= 1
    assert len(sugs_2025) >= 1

    for s in sugs_2024:
        assert "SIM-DS" not in s.description
    for s in sugs_2025:
        assert "SIM-CS" not in s.description

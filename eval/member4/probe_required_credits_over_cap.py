"""最小复现脚本：核实「硬必选课程学分和 > 硬学分上限」时的求解器输出语义（UNSAT vs UNKNOWN）。

说明：
- 本脚本只读调用 planning.solver.solve 与 planning.relaxation.suggest_relaxations，
  不修改任何 planning/ 生产代码，不修改仓库数据或 sparse-checkout 规则。
- 用例 1–5 使用合成小目录（VERIFIED，无时间冲突、无未满足先修），排除规模截断与数据缺失干扰。
- 用例 6 直接加载仓库已检出的 data/curriculum_target.json 中真实目录
  uibe-2024-080910T-none@1（34 门课，与 backend/app/planning_workflow.py 构造一致），
  复刻 RC 48693d83 项 3 场景 B 的真实过约束输入（CMP330+BDT209+BDT213=10.0 > max 8.0），
  并额外输出同目录改为 VERIFIED 状态的对照结果，以排除 PARTIAL 干扰。
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.contracts.v3 import CurriculumKey
from planning.contracts import (
    Course,
    CurriculumContext,
    HardConstraints,
    Offering,
    PlanRequest,
    PrerequisiteRule,
    TimeSlot,
)
from planning.relaxation import suggest_relaxations
from planning.solver import MAX_ENUMERATED_COMBINATIONS, solve


def _build_synthetic_context(
    curriculum_id: str,
    course_specs: list[tuple[str, str, float]],
) -> CurriculumContext:
    """构造无冲突、先修为空且全部 VERIFIED 的合成小目录。"""
    key = CurriculumKey(
        cohort=2024,
        major_code="SIM-PROBE",
        program_track="standard",
        curriculum_id=curriculum_id,
        curriculum_version="sim-v1",
    )
    courses: list[Course] = []
    prereqs: list[PrerequisiteRule] = []
    offerings: list[Offering] = []
    for idx, (code, name, credits) in enumerate(course_specs):
        courses.append(
            Course(
                course_code=code,
                course_name=name,
                credits=credits,
                course_group="专业课程",
                curriculum_id=curriculum_id,
                evidence_state="VERIFIED",
                source_ref=f"synthetic:{curriculum_id}",
                is_simulated=True,
            )
        )
        prereqs.append(
            PrerequisiteRule(
                rule_id=f"pr-{code}",
                course_code=code,
                required_courses=[],
                curriculum_id=curriculum_id,
                evidence_state="VERIFIED",
                source_ref=f"synthetic:{curriculum_id}",
            )
        )
        day = (idx % 5) + 1
        start = 1 + (idx // 5) * 2
        offerings.append(
            Offering(
                offering_id=f"OFF-{code}",
                course_code=code,
                curriculum_id=curriculum_id,
                time_slots=[TimeSlot(day_of_week=day, start_period=start, end_period=start + 1)],
                evidence_state="VERIFIED",
                source_ref=f"synthetic:{curriculum_id}",
                is_simulated=True,
            )
        )
    return CurriculumContext(
        curriculum=key,
        catalog_evidence_state="VERIFIED",
        courses=courses,
        prerequisites=prereqs,
        offerings=offerings,
        is_simulated=True,
    )


def _load_real_uibe_2024_context(override_evidence_state: str | None = None) -> CurriculumContext:
    """按 backend/app/planning_workflow.py 同样口径加载真实目录 uibe-2024-080910T-none@1。"""
    target_path = REPO_ROOT / "data" / "curriculum_target.json"
    bundle = json.loads(target_path.read_text(encoding="utf-8"))
    entry = next(
        c for c in bundle["curricula"] if c["key"]["curriculum_id"] == "uibe-2024-080910T-none"
    )
    key = CurriculumKey.model_validate(entry["key"])
    courses = [
        Course(
            course_code=row["code"],
            course_name=row["name"],
            credits=row["credits"],
            course_group=row["category"],
            curriculum_id=key.curriculum_id,
            evidence_state="VERIFIED" if row["evidence"]["verification"] == "verified" else "PENDING",
            source_ref=f"{row['evidence']['file']}#page={row['evidence']['page']}",
            is_simulated=False,
        )
        for row in entry.get("courses", [])
        if row.get("credits") is not None and row.get("category")
    ]
    return CurriculumContext(
        curriculum=key,
        catalog_evidence_state=(
            override_evidence_state
            if override_evidence_state is not None
            else entry.get("coverage", "PENDING")
        ),
        courses=courses,
        prerequisites=[],
        offerings=[],
        is_simulated=False,
    )


def _run_case(
    case_id: str,
    title: str,
    context: CurriculumContext,
    required_courses: list[str],
    min_credits: float,
    max_credits: float,
    *,
    probe_direct_relaxations_when_unknown: bool = False,
) -> dict[str, Any]:
    """执行单条用例并采集求解状态、枚举截断与放宽建议信息。"""
    credits_map = {c.course_code: c.credits for c in context.courses}
    req_credit_sum = round(sum(credits_map.get(c, 0.0) for c in required_courses), 2)
    request = PlanRequest(
        request_id=f"probe-{case_id}",
        student_id="probe-student",
        curriculum=context.curriculum,
        completed_courses=[],
        candidate_courses=[c.course_code for c in context.courses],
        hard_constraints=HardConstraints(
            min_credits=min_credits,
            max_credits=max_credits,
            credit_bounds_is_hard=True,
            required_courses=required_courses,
        ),
        is_simulated=context.is_simulated,
    )

    result = solve(request, context, max_combinations=MAX_ENUMERATED_COMBINATIONS)

    # 与 backend/app/planning_workflow.py:84 保持一致的放宽门禁：仅 status == "UNSAT" 时触发
    workflow_relaxations = (
        suggest_relaxations(request, context, max_combinations=MAX_ENUMERATED_COMBINATIONS)
        if result.status == "UNSAT"
        else []
    )

    direct_relaxations = None
    if probe_direct_relaxations_when_unknown and result.status == "UNKNOWN":
        direct_relaxations = suggest_relaxations(
            request, context, max_combinations=MAX_ENUMERATED_COMBINATIONS
        )

    inf = result.infeasibility_detail
    record: dict[str, Any] = {
        "case_id": case_id,
        "title": title,
        "catalog_size": len(context.courses),
        "catalog_evidence_state": context.catalog_evidence_state,
        "required_courses": required_courses,
        "required_credits_sum": req_credit_sum,
        "bounds": [min_credits, max_credits],
        "status": result.status,
        "candidates_returned": len(result.candidates),
        "valid_candidate_count": result.valid_candidate_count,
        "candidate_combos": [
            {"label": c.label, "courses": c.course_codes, "credits": c.total_credits}
            for c in result.candidates
        ],
        "result_truncated": result.truncated,
        "result_enumerated_count": result.enumerated_count,
        "enumeration_strategy": result.enumeration_strategy,
        "infeasibility_status": inf.status if inf else None,
        "infeasibility_truncated": inf.truncated if inf else None,
        "infeasibility_enumerated_count": inf.enumerated_count if inf else None,
        "infeasibility_failed_checks": inf.failed_check_counts if inf else None,
        "infeasibility_summary": inf.summary if inf else None,
        "workflow_relaxation_triggered": result.status == "UNSAT",
        "workflow_relaxation_count": len(workflow_relaxations),
        "workflow_relaxation_samples": [
            {
                "action_type": s.action_type,
                "step_count": s.step_count,
                "description": s.description,
            }
            for s in workflow_relaxations[:4]
        ],
    }
    if direct_relaxations is not None:
        record["direct_relaxation_count_if_unblocked"] = len(direct_relaxations)
        record["direct_relaxation_samples_if_unblocked"] = [
            {
                "action_type": s.action_type,
                "step_count": s.step_count,
                "description": s.description,
            }
            for s in direct_relaxations[:4]
        ]
    return record


def main() -> None:
    small_5 = _build_synthetic_context(
        "sim-probe-5",
        [
            ("CMP330", "程序设计基础(合成)", 4.0),
            ("BDT209", "数据结构与算法分析(合成)", 4.0),
            ("BDT213", "数据科学与人工智能导论(合成)", 2.0),
            ("OPT101", "选修课A(合成)", 2.0),
            ("OPT102", "选修课B(合成)", 2.0),
        ],
    )
    small_4 = _build_synthetic_context(
        "sim-probe-4",
        [
            ("REQ01", "必选大课1(合成)", 5.0),
            ("REQ02", "必选大课2(合成)", 5.0),
            ("OPT01", "选修课1(合成)", 2.0),
            ("OPT02", "选修课2(合成)", 2.0),
        ],
    )
    small_2 = _build_synthetic_context(
        "sim-probe-2",
        [
            ("BIG10", "单门10学分课(合成)", 10.0),
            ("OPT06", "单门6学分课(合成)", 6.0),
        ],
    )
    real_ctx_partial = _load_real_uibe_2024_context()
    real_ctx_verified = _load_real_uibe_2024_context(override_evidence_state="VERIFIED")

    cases = [
        _run_case(
            "case1",
            "小目录(5门)：必选3门共10学分，min=6, max=8",
            small_5,
            required_courses=["CMP330", "BDT209", "BDT213"],
            min_credits=6.0,
            max_credits=8.0,
        ),
        _run_case(
            "case2",
            "小目录(4门)：必选2门共10学分，min=6, max=8",
            small_4,
            required_courses=["REQ01", "REQ02"],
            min_credits=6.0,
            max_credits=8.0,
        ),
        _run_case(
            "case3",
            "小目录(2门)：必选1门10学分，min=6, max=8（最小规模）",
            small_2,
            required_courses=["BIG10"],
            min_credits=6.0,
            max_credits=8.0,
        ),
        _run_case(
            "case4",
            "小目录(5门)：必选2门共8学分 == max=8（边界可行）",
            small_5,
            required_courses=["CMP330", "BDT209"],
            min_credits=6.0,
            max_credits=8.0,
        ),
        _run_case(
            "case5",
            "小目录(5门)：必选1门4学分 < min=6 但可加课补足至6-8（应可行）",
            small_5,
            required_courses=["CMP330"],
            min_credits=6.0,
            max_credits=8.0,
        ),
        _run_case(
            "case6",
            "真实目录(uibe-2024-080910T-none@1, 34门, PARTIAL)：必选CMP330+BDT209+BDT213=10学分，min=6, max=8",
            real_ctx_partial,
            required_courses=["CMP330", "BDT209", "BDT213"],
            min_credits=6.0,
            max_credits=8.0,
            probe_direct_relaxations_when_unknown=True,
        ),
        _run_case(
            "case6_ctrl_verified",
            "对照：同34门真实目录改为VERIFIED：必选CMP330+BDT209+BDT213=10学分，min=6, max=8",
            real_ctx_verified,
            required_courses=["CMP330", "BDT209", "BDT213"],
            min_credits=6.0,
            max_credits=8.0,
        ),
    ]

    print(
        f"{'Case':<20} | {'N':>2} | {'ReqSum':>6} | {'Bounds':<9} | "
        f"{'Status':<23} | {'Cand':>4} | {'Trunc':<5} | {'SolveEnum':>9} | "
        f"{'InfEnum':>7} | {'WFRelax':>7}"
    )
    print("-" * 124)
    for rec in cases:
        bounds_str = f"[{rec['bounds'][0]:g},{rec['bounds'][1]:g}]"
        inf_enum = "-" if rec["infeasibility_enumerated_count"] is None else str(rec["infeasibility_enumerated_count"])
        print(
            f"{rec['case_id']:<20} | {rec['catalog_size']:>2} | {rec['required_credits_sum']:>6.1f} | "
            f"{bounds_str:<9} | {rec['status']:<23} | {rec['candidates_returned']:>4} | "
            f"{str(rec['result_truncated']):<5} | {rec['result_enumerated_count']:>9} | "
            f"{inf_enum:>7} | {rec['workflow_relaxation_count']:>7}"
        )

    print("\n=== 详细 JSON 输出 ===")
    print(json.dumps(cases, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

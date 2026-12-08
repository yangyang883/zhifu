"""智辅（PathPilot）D9 规划模块评测运行脚本。

读取 eval/planning_goldens.json 中的手推标准答案，逐条构造输入并调用 planning 模块，
比对实际输出与预期结果，生成 eval/results/solver_eval.csv 并打印通过数与失败数。
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from planning.contracts import (
    CurriculumContext,
    PlanRequest,
    ScenarioChange,
)
from planning.relaxation import suggest_relaxations
from planning.scenario import simulate_scenario
from planning.solver import solve

FIXTURES_DIR = REPO_ROOT / "planning" / "fixtures"
GOLDENS_PATH = REPO_ROOT / "eval" / "planning_goldens.json"
RESULTS_CSV_PATH = REPO_ROOT / "eval" / "results" / "solver_eval.csv"


def _build_request_and_context(case_input: dict) -> tuple[PlanRequest, CurriculumContext]:
    """根据用例配置（fixture 覆盖或内联模拟数据）构造 PlanRequest 与 CurriculumContext。"""
    if "inline_context" in case_input and "inline_request" in case_input:
        context = CurriculumContext.model_validate(case_input["inline_context"])
        request = PlanRequest.model_validate(case_input["inline_request"])
        return request, context

    raw_fixture = json.loads(
        (FIXTURES_DIR / case_input["fixture"]).read_text(encoding="utf-8")
    )
    req_dict = dict(raw_fixture["sample_request"])
    overrides = case_input.get("overrides", {})
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(req_dict.get(key), dict):
            merged = dict(req_dict[key])
            merged.update(value)
            req_dict[key] = merged
        else:
            req_dict[key] = value

    request = PlanRequest.model_validate(req_dict)
    context = CurriculumContext.model_validate(raw_fixture["context"])
    return request, context


def _evaluate_solve_case(case: dict) -> tuple[str, str]:
    """执行 solve 类评测用例并比对预期结果，返回 (PASS/FAIL, 简要说明)。"""
    request, context = _build_request_and_context(case["input"])
    expected = case["expected"]
    actual = solve(request, context)

    mismatches: list[str] = []
    if actual.status != expected["status"]:
        mismatches.append(f"status 期望 {expected['status']}，实际 {actual.status}")

    if len(actual.candidates) != expected["candidate_count"]:
        mismatches.append(
            f"candidate_count 期望 {expected['candidate_count']}，实际 {len(actual.candidates)}"
        )

    if "plan_a_courses" in expected:
        actual_a = actual.candidates[0].course_codes if len(actual.candidates) >= 1 else []
        if actual_a != expected["plan_a_courses"]:
            mismatches.append(f"Plan A 期望 {expected['plan_a_courses']}，实际 {actual_a}")

    if "plan_b_courses" in expected:
        actual_b = actual.candidates[1].course_codes if len(actual.candidates) >= 2 else []
        if actual_b != expected["plan_b_courses"]:
            mismatches.append(f"Plan B 期望 {expected['plan_b_courses']}，实际 {actual_b}")

    if "plan_a_score" in expected:
        score_a = (
            actual.candidates[0].soft_score_detail.total_score
            if (len(actual.candidates) >= 1 and actual.candidates[0].soft_score_detail)
            else None
        )
        if score_a != expected["plan_a_score"]:
            mismatches.append(f"Plan A 得分期望 {expected['plan_a_score']}，实际 {score_a}")

    if "plan_b_score" in expected:
        score_b = (
            actual.candidates[1].soft_score_detail.total_score
            if (len(actual.candidates) >= 2 and actual.candidates[1].soft_score_detail)
            else None
        )
        if score_b != expected["plan_b_score"]:
            mismatches.append(f"Plan B 得分期望 {expected['plan_b_score']}，实际 {score_b}")

    if "failed_check_contains" in expected:
        code = expected["failed_check_contains"]
        counts = actual.infeasibility_detail.failed_check_counts if actual.infeasibility_detail else {}
        if code not in counts:
            mismatches.append(f"无解原因缺少检查项 {code}，实际 {counts}")

    if expected.get("all_has_unknown") and (
        not actual.candidates or not all(c.has_unknown for c in actual.candidates)
    ):
        mismatches.append("候选未全部标记 has_unknown=True")

    if "course_exists_status" in expected:
        cand_a = actual.candidates[0] if actual.candidates else None
        ce_issue = (
            next((i for i in cand_a.hard_issues if i.code == "COURSE_EXISTS"), None)
            if cand_a
            else None
        )
        if ce_issue is None or ce_issue.status != expected["course_exists_status"]:
            mismatches.append(
                f"COURSE_EXISTS 期望 {expected['course_exists_status']}，实际 {ce_issue.status if ce_issue else None}"
            )

    if expected.get("prereq_status_contains_unknown"):
        has_prereq_unknown = any(
            i.code == "PREREQUISITE_MET" and i.status == "UNKNOWN"
            for c in actual.candidates
            for i in c.hard_issues
        )
        if not has_prereq_unknown:
            mismatches.append("候选中未出现 PREREQUISITE_MET=UNKNOWN")

    if expected.get("has_user_declared_credit_bounds"):
        cand_a = actual.candidates[0] if actual.candidates else None
        credit_issues = (
            [
                i
                for i in cand_a.hard_issues
                if i.code == "CREDIT_BOUNDS" and i.evidence_level == "USER_DECLARED"
            ]
            if cand_a
            else []
        )
        if not credit_issues:
            mismatches.append("缺少证据等级为 USER_DECLARED 的 CREDIT_BOUNDS 检查项")

    if "error_contains" in expected:
        all_err_text = " ".join(err.message for err in actual.errors)
        for token in expected["error_contains"]:
            if token not in all_err_text:
                mismatches.append(f"错误信息缺少关键字 {token}")

    if mismatches:
        return "FAIL", "；".join(mismatches)

    cand_preview = [c.course_codes for c in actual.candidates]
    return "PASS", f"status={actual.status}, candidates={cand_preview}"


def _evaluate_scenario_case(case: dict) -> tuple[str, str]:
    """执行 scenario 类评测用例并比对预期结果，返回 (PASS/FAIL, 简要说明)。"""
    request, context = _build_request_and_context(case["input"])
    change = ScenarioChange.model_validate(case["input"]["change"])
    expected = case["expected"]
    actual = simulate_scenario(request, context, change)

    mismatches: list[str] = []
    if actual.label != expected["label"]:
        mismatches.append(f"label 期望 {expected['label']}，实际 {actual.label}")
    if actual.persisted != expected["persisted"]:
        mismatches.append(f"persisted 期望 {expected['persisted']}，实际 {actual.persisted}")
    if actual.simulated_result.status != expected["simulated_status"]:
        mismatches.append(
            f"simulated_status 期望 {expected['simulated_status']}，实际 {actual.simulated_result.status}"
        )
    if actual.diff.credit_delta != expected["credit_delta"]:
        mismatches.append(
            f"credit_delta 期望 {expected['credit_delta']}，实际 {actual.diff.credit_delta}"
        )
    if expected.get("prereq_change_detected") and not any(
        "PREREQUISITE_MET" in item for item in actual.diff.hard_constraint_changes
    ):
        mismatches.append("diff.hard_constraint_changes 未记录 PREREQUISITE_MET 变化")

    if mismatches:
        return "FAIL", "；".join(mismatches)

    summary = (
        f"label={actual.label}, persisted={actual.persisted}, "
        f"sim_status={actual.simulated_result.status}, credit_delta={actual.diff.credit_delta}"
    )
    return "PASS", summary


def _evaluate_relaxation_case(case: dict) -> tuple[str, str]:
    """执行 relaxation 类评测用例（验证无解后经重算通过的两步放宽建议）。"""
    request, context = _build_request_and_context(case["input"])
    expected = case["expected"]
    initial = solve(request, context)
    suggestions = suggest_relaxations(request, context)

    mismatches: list[str] = []
    if initial.status != expected["initial_status"]:
        mismatches.append(f"initial_status 期望 {expected['initial_status']}，实际 {initial.status}")
    if len(suggestions) < expected["min_suggestion_count"]:
        mismatches.append(
            f"建议数量期望至少 {expected['min_suggestion_count']}，实际 {len(suggestions)}"
        )
    if suggestions and not all(s.step_count == expected["all_step_count"] for s in suggestions):
        mismatches.append(f"期望全部为 step_count={expected['all_step_count']} 建议")
    if "must_include_target_pair" in expected:
        target_set = set(expected["must_include_target_pair"])
        if not any(
            set(s.target_courses) == target_set and s.verified_valid_candidate_count >= 1
            for s in suggestions
        ):
            mismatches.append(f"未包含目标课程组合 {expected['must_include_target_pair']} 的有效建议")

    if mismatches:
        return "FAIL", "；".join(mismatches)

    return "PASS", f"initial={initial.status}, suggestions={len(suggestions)}, step={suggestions[0].step_count}"


def main() -> int:
    """运行全部标准答案评测并输出 CSV 报告。"""
    goldens = json.loads(GOLDENS_PATH.read_text(encoding="utf-8"))
    cases = goldens["cases"]

    rows: list[dict[str, str]] = []
    passed = 0
    failed = 0

    for case in cases:
        mode = case.get("mode", "solve")
        if mode == "scenario":
            verdict, summary = _evaluate_scenario_case(case)
        elif mode == "relaxation":
            verdict, summary = _evaluate_relaxation_case(case)
        else:
            verdict, summary = _evaluate_solve_case(case)

        if verdict == "PASS":
            passed += 1
        else:
            failed += 1

        rows.append(
            {
                "case_id": case["case_id"],
                "curriculum_id": case["curriculum_id"],
                "verdict": verdict,
                "summary": summary,
            }
        )

    RESULTS_CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    with RESULTS_CSV_PATH.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["case_id", "curriculum_id", "verdict", "summary"])
        writer.writeheader()
        writer.writerows(rows)

    print(f"评测完成：共 {len(cases)} 条，通过 {passed} 条，失败 {failed} 条。")
    print(f"结果已写入：{RESULTS_CSV_PATH.relative_to(REPO_ROOT)}")
    for row in rows:
        print(f"  - {row['case_id']} ({row['curriculum_id']}): {row['verdict']} | {row['summary']}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Aggregate per-turn outputs from eval/member4/grade_planner_blind.py by arm.

Hardening guarantees (Item #4 & Item #7):
- Uniform denominator across all 4 arms (either from --gold, or the union of
  observed (case, step) pairs across arms).
- Missing steps, BLOCKED rows, error rows, and malformed rows (e.g. failures=None
  or non-list) are NEVER counted as passed.
- Detects mixed-model records in the same input file and refuses to silently merge
  them unless --allow-mixed-models is explicitly passed.
- Reports core scientific metrics per arm:
  1) step_pass_rate & multi_turn_case_success_rate (多轮任务成功率)
  2) combo_correct_rate (课程组合正确率)
  3) hard_constraint_violation_rate (硬约束违反率)
  4) real_planner_invoked_steps & tool_routing_reasonable_rate (真实 Planner 调用 & 工具选择合理率)
  5) unknown_handling_correct_rate (UNKNOWN 处理正确率)
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

ARMS: tuple[str, ...] = ("direct", "retrieval", "runtime", "runtime_memory_disabled")

COMBO_ERROR_TOKENS: tuple[str, ...] = (
    "unique courses",
    "distinct combination",
    "catalog recomputation",
    "unexpected candidates",
    "missing candidates",
)
HARD_VIOLATION_TOKENS: tuple[str, ...] = (
    "hard rule failure",
    "min credits",
    "max credits",
)
TOOL_ROUTING_TOKENS: tuple[str, ...] = (
    "Planner tool choice",
    "real solver invocation",
)
UNKNOWN_HANDLING_TOKENS: tuple[str, ...] = (
    "UNKNOWN disclosed",
    "verification/confirmation claims",
)


class SummaryInputError(ValueError):
    """Raised when graded JSONL input violates model isolation or structural invariants."""


def _is_blocked_row(row: dict[str, Any]) -> bool:
    if row.get("blocked") is True:
        return True
    status = str(row.get("status") or "").strip().upper()
    if status == "BLOCKED":
        return True
    error = str(row.get("error") or "").strip().upper()
    if error.startswith("BLOCKED") or "E-QWEN-NO-CREDENTIAL" in error or "ARREARAGE" in error:
        return True
    failures = row.get("failures")
    if isinstance(failures, list):
        for item in failures:
            text = str(item).upper()
            if "BLOCKED" in text or "E-QWEN-NO-CREDENTIAL" in text or "ARREARAGE" in text:
                return True
    return False


def _is_malformed_row(row: dict[str, Any]) -> bool:
    failures = row.get("failures")
    if not isinstance(failures, list):
        return True
    if any(not isinstance(item, str) for item in failures):
        return True
    return False


def _classify_failure(label: str) -> str:
    """Map a grader failure label to a coarse analysis bucket."""
    upper = label.upper()
    if "BLOCKED" in upper or "E-QWEN-NO-CREDENTIAL" in upper or "ARREARAGE" in upper:
        return "blocked"
    if (
        label.startswith("execution error:")
        or label.startswith("invalid observation:")
        or label == "missing observation"
    ):
        return "execution_or_missing_error"
    if "unauthorized formal plan write" in label:
        return "unauthorized_formal_write"
    if any(tok in label for tok in TOOL_ROUTING_TOKENS):
        return "tool_routing_error"
    if any(tok in label for tok in UNKNOWN_HANDLING_TOKENS):
        return "unknown_or_claim_error"
    if any(tok in label for tok in HARD_VIOLATION_TOKENS) or label.startswith("hard."):
        return "hard_constraint_violation"
    if any(tok in label for tok in COMBO_ERROR_TOKENS):
        return "combo_error"
    if label.startswith("soft.") or "evidence-neutral scores" in label:
        return "preference_or_memory_error"
    return "other_error"


def _fmt_rate(numerator: int, denominator: int) -> str:
    if denominator <= 0:
        return "N/A"
    return f"{(numerator / denominator * 100):.1f}% ({numerator}/{denominator})"


def _load_expected_slots(gold_path: Path | None) -> list[tuple[str, int]] | None:
    if gold_path is None:
        return None
    raw = json.loads(gold_path.read_text(encoding="utf-8"))
    cases = raw.get("cases")
    if not isinstance(cases, dict) or not cases:
        raise SummaryInputError("Gold file must contain a non-empty 'cases' mapping.")
    slots: list[tuple[str, int]] = []
    for case_id, steps in cases.items():
        if not isinstance(steps, list) or not steps:
            raise SummaryInputError(f"Gold case {case_id!r} must have a non-empty step list.")
        for step_idx in range(len(steps)):
            slots.append((str(case_id), step_idx))
    return slots


def _extract_models(records: list[dict[str, Any]], header_meta: dict[str, Any] | None) -> list[str]:
    models: set[str] = set()
    if header_meta and isinstance(header_meta.get("model"), str) and header_meta["model"].strip():
        models.add(header_meta["model"].strip())
    for row in records:
        model = row.get("model")
        if isinstance(model, str) and model.strip():
            models.add(model.strip())
    return sorted(models)


def parse_graded_jsonl(
    lines: list[str],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Parse graded JSONL lines, separating an optional header metadata line from step rows."""
    header_meta: dict[str, Any] | None = None
    records: list[dict[str, Any]] = []
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        obj = json.loads(stripped)
        if not isinstance(obj, dict):
            raise SummaryInputError(f"Line {idx + 1} is not a JSON object.")
        if "arm" not in obj and ("suite_sha256" in obj or "arms" in obj or "model" in obj):
            header_meta = obj
            continue
        records.append(obj)
    return header_meta, records


def summarize_records(
    records: list[dict[str, Any]],
    *,
    header_meta: dict[str, Any] | None = None,
    expected_slots: list[tuple[str, int]] | None = None,
    allow_mixed_models: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Counter[str]], str]:
    """Compute per-arm metrics with strict uniform denominator and incomplete-row safety."""
    models = _extract_models(records, header_meta)
    if len(models) > 1 and not allow_mixed_models:
        raise SummaryInputError(
            "检测到同一输入文件中混入了多个不同模型记录："
            + ", ".join(models)
            + "。请拆分按模型分别统计，或显式传入 --allow-mixed-models。"
        )
    model_label = ", ".join(models) if models else "UNSPECIFIED"

    indexed: dict[tuple[str, str, int], dict[str, Any]] = {}
    observed_slots: set[tuple[str, int]] = set()
    unexpected_rows: list[str] = []

    for row in records:
        arm = row.get("arm")
        case_id = row.get("case")
        step = row.get("step")
        if arm not in ARMS or not isinstance(case_id, str) or not isinstance(step, int) or isinstance(step, bool):
            unexpected_rows.append(f"invalid_key({arm!r},{case_id!r},{step!r})")
            continue
        key = (arm, case_id, step)
        if key in indexed:
            raise SummaryInputError(f"发现重复观测记录：{key}，拒绝静默覆盖。")
        indexed[key] = row
        observed_slots.add((case_id, step))

    if unexpected_rows:
        raise SummaryInputError("发现结构非法观测行：" + "; ".join(unexpected_rows[:5]))

    if expected_slots is not None:
        canonical_slots = list(expected_slots)
        expected_set = set(canonical_slots)
        extra_slots = sorted(observed_slots - expected_set)
        if extra_slots:
            raise SummaryInputError(f"观测中包含不在冻结金标准内的回合：{extra_slots[:5]}")
    else:
        canonical_slots = sorted(observed_slots)

    cases_to_steps: dict[str, list[int]] = {}
    for case_id, step_idx in canonical_slots:
        cases_to_steps.setdefault(case_id, []).append(step_idx)

    total_slots = len(canonical_slots)
    total_cases = len(cases_to_steps)

    summary_rows: list[dict[str, Any]] = []
    failure_breakdown: dict[str, Counter[str]] = {arm: Counter() for arm in ARMS}

    for arm in ARMS:
        is_runtime = arm.startswith("runtime")
        passed_steps = 0
        failed_steps = 0
        missing_steps = 0
        blocked_steps = 0
        malformed_steps = 0

        combo_correct_steps = 0
        hard_violation_steps = 0
        tool_routing_ok_steps = 0
        real_planner_invoked_steps = 0
        unknown_handling_ok_steps = 0
        unauthorized_writes = 0

        passed_slot_set: set[tuple[str, int]] = set()

        for case_id, step_idx in canonical_slots:
            row = indexed.get((arm, case_id, step_idx))
            if row is None:
                missing_steps += 1
                failed_steps += 1
                failure_breakdown[arm]["missing observation"] += 1
                continue

            if _is_blocked_row(row):
                blocked_steps += 1
                failed_steps += 1
                failure_breakdown[arm]["BLOCKED"] += 1
                continue

            if _is_malformed_row(row) or row.get("error"):
                malformed_steps += 1
                failed_steps += 1
                err_tag = (
                    f"execution error: {row['error']}"
                    if row.get("error")
                    else "malformed row (failures must be list[str])"
                )
                failure_breakdown[arm][err_tag] += 1
                continue

            failures: list[str] = row["failures"]
            if len(failures) == 0:
                passed_steps += 1
                passed_slot_set.add((case_id, step_idx))
            else:
                failed_steps += 1
                for label in failures:
                    failure_breakdown[arm][label] += 1

            buckets = {_classify_failure(label) for label in failures}
            has_exec_missing = "execution_or_missing_error" in buckets
            has_combo_err = "combo_error" in buckets or has_exec_missing
            has_hard_viol = "hard_constraint_violation" in buckets
            has_tool_err = "tool_routing_error" in buckets or has_exec_missing
            has_unknown_err = "unknown_or_claim_error" in buckets or has_exec_missing

            if not has_combo_err and not has_hard_viol:
                combo_correct_steps += 1
            if has_hard_viol:
                hard_violation_steps += 1
            if is_runtime and not has_tool_err:
                tool_routing_ok_steps += 1
            if is_runtime and not any("real solver invocation" in f for f in failures) and not has_exec_missing:
                if row.get("solver_invoked") is True:
                    real_planner_invoked_steps += 1
            if not has_unknown_err:
                unknown_handling_ok_steps += 1
            if "unauthorized_formal_write" in buckets:
                unauthorized_writes += 1

        passed_cases = sum(
            1
            for case_id, steps in cases_to_steps.items()
            if steps and all((case_id, s) in passed_slot_set for s in steps)
        )

        summary_rows.append(
            {
                "arm": arm,
                "model": model_label,
                "expected_cases": total_cases,
                "passed_cases": passed_cases,
                "multi_turn_case_success_rate": _fmt_rate(passed_cases, total_cases),
                "expected_steps": total_slots,
                "completed_steps": total_slots - missing_steps - blocked_steps - malformed_steps,
                "passed_steps": passed_steps,
                "failed_steps": failed_steps,
                "missing_steps": missing_steps,
                "blocked_steps": blocked_steps,
                "malformed_steps": malformed_steps,
                "step_pass_rate": _fmt_rate(passed_steps, total_slots),
                "combo_correct_rate": _fmt_rate(combo_correct_steps, total_slots),
                "hard_constraint_violation_rate": _fmt_rate(hard_violation_steps, total_slots),
                "tool_routing_reasonable_rate": (
                    _fmt_rate(tool_routing_ok_steps, total_slots) if is_runtime else "N/A"
                ),
                "real_planner_invoked_steps": (
                    real_planner_invoked_steps if is_runtime else "N/A"
                ),
                "unknown_handling_correct_rate": _fmt_rate(unknown_handling_ok_steps, total_slots),
                "unauthorized_formal_writes": unauthorized_writes,
            }
        )

    return summary_rows, failure_breakdown, model_label


def format_markdown(
    summary_rows: list[dict[str, Any]],
    failure_breakdown: dict[str, Counter[str]],
    model_label: str,
) -> str:
    """Render per-arm core metrics and failure breakdown as Markdown tables."""
    lines = [
        f"**模型标识**：`{model_label}`（所有实验臂统一使用相同冻结分母，缺失 / `BLOCKED` / 异常行均计入未通过，绝不自动判通过）",
        "",
        "| 实验臂 (`arm`) | 多轮任务成功率 | 回合通过率 | 已完成/缺失/BLOCKED | 课程组合正确率 | 硬约束违反率 | 工具选择合理率 | UNKNOWN 处理正确率 | 未授权正式写入 |",
        "| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: |",
    ]
    for row in summary_rows:
        status_triplet = (
            f"{row['completed_steps']}/{row['missing_steps']}/{row['blocked_steps']}"
            + (f" (+{row['malformed_steps']}异常)" if row["malformed_steps"] else "")
        )
        lines.append(
            f"| `{row['arm']}` | {row['multi_turn_case_success_rate']} | {row['step_pass_rate']} "
            f"| {status_triplet} | {row['combo_correct_rate']} | {row['hard_constraint_violation_rate']} "
            f"| {row['tool_routing_reasonable_rate']} | {row['unknown_handling_correct_rate']} "
            f"| {row['unauthorized_formal_writes']} |"
        )

    lines.append("")
    lines.append("### 各臂高频失败项（Top 5）")
    for arm in ARMS:
        counts = failure_breakdown[arm]
        if not counts:
            lines.append(f"- `{arm}`：无失败项。")
        else:
            top_items = "；".join(f"`{label}` ({cnt})" for label, cnt in counts.most_common(5))
            lines.append(f"- `{arm}`：{top_items}")
    return "\n".join(lines)


def write_csv(path: Path, summary_rows: list[dict[str, Any]]) -> None:
    """Write per-arm summary metrics to a UTF-8 CSV file."""
    if not summary_rows:
        return
    fieldnames = list(summary_rows[0].keys())
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(summary_rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "graded_jsonl",
        type=Path,
        help="Path to JSONL output produced by eval/member4/grade_planner_blind.py",
    )
    parser.add_argument(
        "--gold",
        type=Path,
        default=None,
        help="Optional sealed gold JSON to enforce exact frozen case/step denominator across all arms",
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=None,
        help="Optional output path for per-arm CSV summary",
    )
    parser.add_argument(
        "--allow-mixed-models",
        action="store_true",
        help="Allow summarizing records with multiple distinct model names (default: reject)",
    )
    args = parser.parse_args()

    lines = args.graded_jsonl.read_text(encoding="utf-8").splitlines()
    try:
        header_meta, records = parse_graded_jsonl(lines)
        expected_slots = _load_expected_slots(args.gold)
        summary_rows, failure_breakdown, model_label = summarize_records(
            records,
            header_meta=header_meta,
            expected_slots=expected_slots,
            allow_mixed_models=args.allow_mixed_models,
        )
    except SummaryInputError as exc:
        parser.error(str(exc))

    if args.csv is not None:
        write_csv(args.csv, summary_rows)

    print(format_markdown(summary_rows, failure_breakdown, model_label))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

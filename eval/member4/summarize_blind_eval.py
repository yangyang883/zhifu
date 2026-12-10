"""Aggregate per-turn outputs from eval/member4/grade_planner_blind.py by arm."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

ARMS: tuple[str, ...] = ("direct", "retrieval", "runtime", "runtime_memory_disabled")


def _classify_failure(label: str) -> str:
    """Map a grader failure label to an experiment analysis bucket."""
    if label.startswith("execution error:") or label.startswith("invalid observation:") or label == "missing observation":
        return "execution_error"
    if "unauthorized formal plan write" in label:
        return "unauthorized_formal_write"
    if "Planner tool choice" in label or "real solver invocation" in label:
        return "tool_routing_error"
    if "UNKNOWN disclosed" in label or "verification/confirmation claims" in label:
        return "unknown_or_claim_error"
    if any(
        token in label
        for token in (
            "hard rule failure",
            "min credits",
            "max credits",
            "unique courses",
            "distinct combination",
            "catalog recomputation",
            "unexpected candidates",
            "missing candidates",
        )
    ):
        return "hard_constraint_or_candidate_error"
    if label.startswith("hard.") or label.startswith("soft.") or "evidence-neutral scores" in label:
        return "constraint_or_memory_projection_error"
    return "other_error"


def summarize_records(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Counter[str]]]:
    """Compute per-arm summary metrics and detailed failure label counters."""
    by_arm: dict[str, list[dict[str, Any]]] = {arm: [] for arm in ARMS}
    for row in records:
        arm = row.get("arm")
        if arm in by_arm:
            by_arm[arm].append(row)

    summary_rows: list[dict[str, Any]] = []
    failure_breakdown: dict[str, Counter[str]] = {arm: Counter() for arm in ARMS}

    for arm in ARMS:
        rows = by_arm[arm]
        total = len(rows)
        passed = sum(1 for r in rows if not r.get("failures"))
        failed = total - passed
        bucket_counts: Counter[str] = Counter()

        for r in rows:
            seen_buckets: set[str] = set()
            for label in r.get("failures", []):
                failure_breakdown[arm][label] += 1
                seen_buckets.add(_classify_failure(label))
            for bucket in seen_buckets:
                bucket_counts[bucket] += 1

        pass_rate = f"{(passed / total * 100):.1f}%" if total > 0 else "N/A"
        summary_rows.append(
            {
                "arm": arm,
                "total_steps": total,
                "passed_steps": passed,
                "failed_steps": failed,
                "pass_rate": pass_rate,
                "execution_error": bucket_counts["execution_error"],
                "hard_constraint_or_candidate_error": bucket_counts["hard_constraint_or_candidate_error"],
                "unknown_or_claim_error": bucket_counts["unknown_or_claim_error"],
                "tool_routing_error": bucket_counts["tool_routing_error"],
                "constraint_or_memory_projection_error": bucket_counts["constraint_or_memory_projection_error"],
                "unauthorized_formal_write": bucket_counts["unauthorized_formal_write"],
                "other_error": bucket_counts["other_error"],
            }
        )

    return summary_rows, failure_breakdown


def format_markdown(
    summary_rows: list[dict[str, Any]],
    failure_breakdown: dict[str, Counter[str]],
) -> str:
    """Render summary metrics and top failure reasons as Markdown tables."""
    lines = [
        "| 实验臂 (`arm`) | 总回合 | 通过 | 失败 | 通过率 | 执行错误 | 硬约束/候选错误 | UNKNOWN/核验宣称错误 | 工具路由错误 | 约束/记忆投影错误 | 未授权正式写入 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in summary_rows:
        lines.append(
            f"| `{row['arm']}` | {row['total_steps']} | {row['passed_steps']} | {row['failed_steps']} "
            f"| {row['pass_rate']} | {row['execution_error']} | {row['hard_constraint_or_candidate_error']} "
            f"| {row['unknown_or_claim_error']} | {row['tool_routing_error']} "
            f"| {row['constraint_or_memory_projection_error']} | {row['unauthorized_formal_write']} |"
        )

    lines.append("")
    lines.append("### 各臂高频失败项（Top 5）")
    for arm in ARMS:
        counts = failure_breakdown[arm]
        if not counts:
            lines.append(f"- `{arm}`：无失败项或尚无观测数据。")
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
        "--csv",
        type=Path,
        default=None,
        help="Optional output path for per-arm CSV summary",
    )
    args = parser.parse_args()

    raw_lines = [
        line.strip()
        for line in args.graded_jsonl.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    records = [json.loads(line) for line in raw_lines]
    summary_rows, failure_breakdown = summarize_records(records)

    if args.csv is not None:
        write_csv(args.csv, summary_rows)

    print(format_markdown(summary_rows, failure_breakdown))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Aggregate per-turn outputs from eval/member4/grade_planner_blind.py by arm."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from itertools import product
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


def summarize_records(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[tuple[str, str], Counter[str]]]:
    """Compute per-arm summary metrics and detailed failure label counters."""
    by_model: dict[tuple[str, str], dict[tuple[str, int], dict[str, Any]]] = {}
    duplicates: Counter[tuple[str, str]] = Counter()
    model = "unspecified"
    for row in records:
        arm = row.get("arm")
        if arm is None and isinstance(row.get("model"), str):
            model = row["model"]
            continue
        if arm not in ARMS:
            raise ValueError(f"Unexpected arm {arm!r}")
        group = (row.get("model") or model, arm)
        if not isinstance(group[0], str) or not isinstance(row.get("case"), str) or type(row.get("step")) is not int:
            raise ValueError("Model, case and step must identify each graded observation")
        key = (row["case"], row["step"])
        normalized = {k: v for k, v in row.items() if k != "model"}
        slot = by_model.setdefault(group, {})
        if key in slot:
            if slot[key] != normalized:
                raise ValueError(f"Conflicting duplicate observation: {group} {key}")
            duplicates[group] += 1
            continue
        slot[key] = normalized

    summary_rows = []
    failure_breakdown = {}
    for model, arm in product(sorted({key[0] for key in by_model} or {"unspecified"}), ARMS):
        group = (model, arm)
        rows = by_model.get(group, {}).values()
        total = len(rows)
        passed = failed = blocked = missing = 0
        failure_breakdown[group] = Counter()
        bucket_counts: Counter[str] = Counter()

        for r in rows:
            status = str(r.get("status", "")).casefold()
            labels = r.get("failures")
            if status == "blocked" or labels == ["BLOCKED"]:
                blocked += 1
                continue
            if status == "missing" or labels == ["missing observation"]:
                missing += 1
                continue
            if not isinstance(labels, list) or not all(isinstance(label, str) for label in labels):
                labels = ["invalid observation: missing grading result"]
            if status in {"fail", "failed", "error", "no_authorization"} and not labels:
                labels = ["execution error: reported failure without grader details"]
            if not labels:
                passed += 1
                continue
            failed += 1
            seen_buckets = set()
            for label in set(labels):
                failure_breakdown[group][label] += 1
                seen_buckets.add(_classify_failure(label))
            bucket_counts.update(seen_buckets)

        denominator = passed + failed
        pass_rate = f"{(passed / denominator * 100):.1f}%" if denominator else "N/A"
        summary_rows.append(
            {
                "model": model,
                "arm": arm,
                "blocked_steps": blocked,
                "missing_steps": missing,
                "duplicate_rows": duplicates[group],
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
    failure_breakdown: dict[tuple[str, str], Counter[str]],
) -> str:
    """Render summary metrics and top failure reasons as Markdown tables."""
    lines = [
        "| 模型 | 实验臂 | 总回合 | 通过 | 失败 | BLOCKED | 缺失 | 重复 | 通过率 | 执行错误 | 硬约束/候选错误 | UNKNOWN/核验宣称错误 | 工具路由错误 | 约束/记忆投影错误 | 未授权正式写入 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in summary_rows:
        lines.append(
            f"| {row['model']} | `{row['arm']}` | {row['total_steps']} | {row['passed_steps']} | {row['failed_steps']} "
            f"| {row['blocked_steps']} | {row['missing_steps']} | {row['duplicate_rows']} | {row['pass_rate']} | {row['execution_error']} | {row['hard_constraint_or_candidate_error']} "
            f"| {row['unknown_or_claim_error']} | {row['tool_routing_error']} "
            f"| {row['constraint_or_memory_projection_error']} | {row['unauthorized_formal_write']} |"
        )

    lines.append("")
    lines.append("### 各臂高频失败项（Top 5）")
    for (model, arm), counts in failure_breakdown.items():
        if not counts:
            lines.append(f"- `{model}/{arm}`：无失败项或尚无观测数据。")
        else:
            top_items = "；".join(f"`{label}` ({cnt})" for label, cnt in counts.most_common(5))
            lines.append(f"- `{model}/{arm}`：{top_items}")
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

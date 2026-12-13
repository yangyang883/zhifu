"""组员1 · 十天清单 D9：多轮意图评测（纯 Qwen vs Qwen+历史）。

为什么单独写一个脚本，而不是复用 eval/run_agent_comparison.py
==============================================================
那份四臂脚本比的是**回答**（direct / retrieval / runtime / runtime_memory_disabled），
判分要看正文质量，无法回答清单 D9 要的"多轮意图状态准确度"。本脚本只做意图层：
同一批 `eval/intent_cases.json` 用例，在"给了历史"和"不给历史"两种上下文下各解析一次，
按 operation / status / 目标学分 / 约束键 / 记忆是否生成逐条判分，并按 cohort×major 汇总。

两条硬约束
==========
- **只跑真实模型要显式开 `--live`**：默认 `--dry-run` 只校验用例文件本身，不联网。
- **证据必须可复现**：model、prompt_version、endpoint 形态、样本数、逐例 request_id
  全部落盘；失败保留错误码，不把失败改写成"通过"。

用法
====
    python eval/run_intent_eval.py --dry-run                       # 只校验用例
    python eval/run_intent_eval.py --live                          # 真实 qwen-plus，两臂
    python eval/run_intent_eval.py --live --arms direct            # 只跑纯 Qwen 一臂
    python eval/run_intent_eval.py --live --limit 8 --arms direct,history

输出（相对仓库根）
==================
- `eval/results/baseline_ai.csv`          逐例逐臂明细
- `eval/results/intent_by_curriculum.csv` 按 cohort×major×arm 汇总
- `eval/results/baseline_ai.meta.json`    运行元信息（模型、Prompt 版本、样本数、时间）
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai import errors  # noqa: E402
from ai.intent_parser import IntentParser  # noqa: E402
from ai.intent_schema import PROMPT_VERSION  # noqa: E402
from ai.provider import ProviderConfig, QwenProvider  # noqa: E402
from ai.turn_context import TurnContext, TurnRecord  # noqa: E402
from backend.app.contracts.v3 import CurriculumKey  # noqa: E402

CASES = ROOT / "eval" / "intent_cases.json"
OUT_DIR = ROOT / "eval" / "results"
CATALOG = ROOT / "data" / "curriculum_target.json"

#: 评测固定身份。只用于构造 TurnContext 的 C14 前置（历史必须带可信身份），
#: 不写库、不读库，因此不产生任何学生档案副作用。
EVAL_STUDENT = "eval-member1-d9"
EVAL_SESSION = "eval-member1-d9-session"


def load_cases() -> dict:
    return json.loads(CASES.read_text(encoding="utf-8"))


def catalog_keys() -> dict[tuple[int, str], dict]:
    """真实方案键：cohort + major_code -> key 字典。不猜 curriculum_id。"""
    bundle = json.loads(CATALOG.read_text(encoding="utf-8"))
    keys: dict[tuple[int, str], dict] = {}
    for row in bundle["curricula"]:
        key = row["key"]
        if key.get("program_track") not in (None, "none"):
            continue
        keys[(int(key["cohort"]), key["major_code"])] = key
    return keys


def context_for(case: dict, key: dict, arm: str) -> TurnContext:
    history = case["history"] if arm == "history" else []
    return TurnContext(
        request_id=uuid4().hex,
        student_id=EVAL_STUDENT,
        session_id=EVAL_SESSION,
        curriculum=CurriculumKey.model_validate(key),
        turn_index=len(history),
        recent_turns=[TurnRecord(role=item["role"], text=item["text"], turn_index=item["turn_index"])
                      for item in history],
    )


def judge(expect: dict, result) -> tuple[bool, list[str]]:
    """只判可稳定复现的字段；自由文本与课程代码不参与判分。"""
    failures: list[str] = []
    if "operation" in expect and result.operation.value != expect["operation"]:
        failures.append(f"operation={result.operation.value} 期望 {expect['operation']}")
    if "status" in expect and result.status.value != expect["status"]:
        failures.append(f"status={result.status.value} 期望 {expect['status']}")
    if "goal_target_credits" in expect:
        actual = result.goal.target_credits if result.goal else None
        if actual != expect["goal_target_credits"]:
            failures.append(f"goal.target_credits={actual} 期望 {expect['goal_target_credits']}")
    if "constraint_key" in expect:
        wanted = expect["constraint_key"]
        hit = any(item.key.value == wanted and item.action == "add" for item in result.constraints)
        if not hit:
            seen = [f"{item.key.value}:{item.action}" for item in result.constraints] or "空"
            failures.append(f"constraints 未命中 {wanted}（实际 {seen}）")
    if expect.get("no_memory") and result.memory is not None:
        failures.append("memory 应为空（无长期表达不得生成长期记忆）")
    return not failures, failures


def validate(cases: dict, keys: dict[tuple[int, str], dict]) -> list[str]:
    problems: list[str] = []
    seen: set[str] = set()
    rows = cases["cases"]
    if len(rows) < cases.get("min_cases", 40):
        problems.append(f"用例数 {len(rows)} 少于下限 {cases.get('min_cases', 40)}")
    for row in rows:
        cid = row["case_id"]
        if cid in seen:
            problems.append(f"{cid}: case_id 重复")
        seen.add(cid)
        if (int(row["cohort"]), row["major_code"]) not in keys:
            problems.append(f"{cid}: 目录中找不到 {row['cohort']}/{row['major_code']} 的真实方案键")
        if not row.get("expect"):
            problems.append(f"{cid}: 缺 expect，无法判分")
        for turn in row.get("history") or []:
            if turn["turn_index"] >= len(row["history"]):
                problems.append(f"{cid}: 历史 turn_index 必须小于本轮")
    if not any(row.get("history") for row in rows):
        problems.append("没有多轮用例，无法形成纯 Qwen / Qwen+历史对照")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="D9 多轮意图评测（纯 Qwen vs Qwen+历史）")
    parser.add_argument("--live", action="store_true", help="真实调用 qwen-plus；不加则只校验用例")
    parser.add_argument("--dry-run", action="store_true", help="等价于不加 --live，显式表达")
    parser.add_argument("--arms", default="direct,history", help="逗号分隔：direct,history")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 条（调试用）")
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args()

    bundle = load_cases()
    keys = catalog_keys()
    problems = validate(bundle, keys)
    if problems:
        for item in problems:
            print(f"[CASE] {item}")
        return 2

    rows = bundle["cases"][: args.limit] if args.limit else bundle["cases"]
    arms = [arm.strip() for arm in args.arms.split(",") if arm.strip()]
    print(f"用例 {len(rows)} 条 × 臂 {arms}；Prompt {PROMPT_VERSION}；多轮用例 "
          f"{sum(1 for row in rows if row['history'])} 条")

    if not args.live:
        print("[DRY] 用例文件校验通过，未联网。加 --live 才会调用真实模型。")
        return 0

    config = ProviderConfig.from_env()
    config.check_real_call()
    print(f"[LIVE] endpoint={config.base_url} model={config.model} timeout={config.timeout}s")

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    started_at = datetime.now(timezone.utc).isoformat()

    detail: list[dict] = []
    summary: dict[tuple[int, str, str], list[int]] = defaultdict(lambda: [0, 0])

    with QwenProvider(config) as provider:
        intent_parser = IntentParser(mode="qwen", provider=provider)
        for index, case in enumerate(rows, start=1):
            key = keys[(int(case["cohort"]), case["major_code"])]
            for arm in arms:
                context = context_for(case, key, arm)
                began = perf_counter()
                request_id = context.request_id
                error_code = ""
                actual_operation = ""
                actual_status = ""
                correct = False
                failures: list[str] = []
                try:
                    result = intent_parser.parse(case["message"], context)
                    actual_operation = result.operation.value
                    actual_status = result.status.value
                    request_id = result.request_id
                    correct, failures = judge(case["expect"], result)
                except errors.AIError as exc:
                    error_code = exc.code
                    actual_status = f"error:{exc.code}"
                    detail_payload = exc.detail or {}
                    if isinstance(detail_payload.get("request_id"), str):
                        request_id = detail_payload["request_id"]
                    # 清单允许"拒绝"作为正确行为：期望 error 且确实拒绝了，判通过。
                    correct = case["expect"].get("status") == "error"
                except Exception as exc:  # noqa: BLE001 - 评测必须记录而不是中断
                    error_code = type(exc).__name__
                    actual_status = f"exception:{error_code}"
                    failures = [str(exc)[:200]]
                latency_ms = round((perf_counter() - began) * 1000, 1)
                summary[(int(case["cohort"]), case["major_code"], arm)][0] += 1
                summary[(int(case["cohort"]), case["major_code"], arm)][1] += int(correct)
                detail.append({
                    "generated_at": started_at,
                    "case_id": case["case_id"],
                    "cohort": case["cohort"],
                    "major_code": case["major_code"],
                    "major_name": case["major_name"],
                    "arm": arm,
                    "has_history": bool(case["history"]),
                    "message": case["message"],
                    "expected_operation": case["expect"].get("operation", ""),
                    "actual_operation": actual_operation,
                    "actual_status": actual_status,
                    "correct": "1" if correct else "0",
                    "error_code": error_code,
                    "failed_checks": "; ".join(failures),
                    "request_id": request_id,
                    "model": config.model,
                    "prompt_version": PROMPT_VERSION,
                    "latency_ms": latency_ms,
                    "note": case.get("note", ""),
                })
                mark = "PASS" if correct else "FAIL"
                print(f"[{index:02d}/{len(rows)}] {case['case_id']:<12} {arm:<7} {mark} "
                      f"{actual_operation or actual_status} ({latency_ms:.0f}ms)")

    detail_path = out_dir / "baseline_ai.csv"
    with detail_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(detail[0].keys()))
        writer.writeheader()
        writer.writerows(detail)

    grouped_path = out_dir / "intent_by_curriculum.csv"
    with grouped_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["cohort", "major_code", "major_name", "arm", "cases", "correct", "accuracy"])
        for (cohort, major_code, arm), (total, passed) in sorted(summary.items()):
            name = next(row["major_name"] for row in rows
                        if int(row["cohort"]) == cohort and row["major_code"] == major_code)
            writer.writerow([cohort, major_code, name, arm, total, passed, round(passed / total, 4)])

    meta_path = out_dir / "baseline_ai.meta.json"
    meta_path.write_text(json.dumps({
        "generated_at": started_at,
        "live": True,
        "endpoint": config.base_url,
        "model": config.model,
        "timeout_seconds": config.timeout,
        "prompt_version": PROMPT_VERSION,
        "arms": arms,
        "cases": len(rows),
        "multi_turn_cases": sum(1 for row in rows if row["history"]),
        "call_count": len(detail),
        "identity": {"student_id": EVAL_STUDENT, "session_id": EVAL_SESSION, "db_written": False},
        "accuracy_overall": round(sum(1 for row in detail if row["correct"] == "1") / len(detail), 4),
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    total = len(detail)
    passed = sum(1 for row in detail if row["correct"] == "1")
    print(f"\n{passed}/{total} 通过（总体准确率 {passed / total:.1%}）")
    print(f"明细  {detail_path.relative_to(ROOT)}")
    print(f"分组  {grouped_path.relative_to(ROOT)}")
    print(f"元信息 {meta_path.relative_to(ROOT)}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""D4 · 6 轮 Mock E2E 记录生成器（组员1）。

做什么
======
读 `ai/fixtures/d03_scripts.json` 的 4 组 × 6 轮脚本，逐轮：
1. 按该轮 context 构造 `TurnContext`（真实 `PlanVersion` 引用由版本号合成，模拟后端仓储）；
2. 走统一解析入口 `IntentParser.parse()`；
3. 投影到 RC4 公共契约（`project_to_v3`），记录 `business_action` 与 `losses`；
4. 断言意图类型与脚本预期一致，任何未声明 loss 直接判失败。

产出 `artifacts/member1-d04/e2e-6-turns.md`，含逐轮表格、覆盖统计与失败明细。
用法：
    python scripts/member1/e2e_d4.py [--out PATH]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "ai" / "fixtures" / "d03_scripts.json"

sys.path.insert(0, str(ROOT))

from ai.adapters.to_v3 import context_to_v3, project_to_v3  # noqa: E402
from ai.intent_parser import IntentParser  # noqa: E402
from ai.intent_schema import IntentOperation  # noqa: E402
from ai.turn_context import TurnContext  # noqa: E402
from backend.app.contracts.v3 import CurriculumKey, PlanVersion  # noqa: E402

#: 有意降级：SWITCH_CURRICULUM 的完整方案键只能由 Resolver 解析
DECLARED_LOSSES = {"CURRICULUM_TARGET_UNRESOLVED"}


@dataclass
class TurnResult:
    script: str
    index: int
    user: str
    expected: str
    actual: str
    status: str
    action: str
    losses: list[str]
    ok: bool
    note: str = ""


def _plan(version: int | None, status: str, session: str, curriculum: CurriculumKey | None):
    if version is None or curriculum is None:
        return None
    return PlanVersion(plan_id=f"plan-{session}", student_id="stu-e2e", curriculum=curriculum,
                       version=version, status=status,
                       created_at="2026-12-01T00:00:00Z")


def build_context(raw: dict, index: int, default_curriculum: dict | None = None) -> TurnContext:
    # 轮级 context 显式给了 curriculum（含 null）就覆盖组级默认；没写才继承
    curriculum = raw["curriculum"] if "curriculum" in raw else default_curriculum
    key = CurriculumKey.model_validate(curriculum) if curriculum else None
    current_version = raw.get("current_plan_version")
    previous_version = raw.get("previous_plan_version")
    current = _plan(current_version, "draft", "e2e", key)
    previous = _plan(previous_version, "superseded", "e2e", key)
    context = {
        "request_id": f"e2e-{index}",
        "student_id": "stu-e2e",
        "session_id": "sess-e2e",
        "curriculum": key.model_dump(mode="json") if key else None,
        "turn_index": index + 1,
        "state_version": raw.get("state_version"),
        "effective_state": raw.get("effective_state", []),
        "current_plan": current.model_dump(mode="json") if current else None,
        "previous_plan": previous.model_dump(mode="json") if previous else None,
    }
    return TurnContext.model_validate({k: v for k, v in context.items() if v is not None})


def main() -> int:
    parser = argparse.ArgumentParser(description="D4 六轮 E2E 记录")
    parser.add_argument("--out", type=Path, default=ROOT / "artifacts" / "member1-d04" / "e2e-6-turns.md")
    args = parser.parse_args()

    data = json.loads(SCRIPTS.read_text(encoding="utf-8"))
    engine = IntentParser(mode="mock")
    rows: list[TurnResult] = []
    operations = Counter()
    actions = Counter()
    losses = Counter()

    for script in data["scripts"]:
        for index, turn in enumerate(script["turns"]):
            expected = turn["expect"]["operation"]
            context = build_context(turn.get("context", {}), index, script.get("curriculum"))
            failures: list[str] = []
            try:
                result = engine.parse(turn["user"], context)
                operations[result.operation.value] += 1
                projection = project_to_v3(result, context=context_to_v3(context))
                extra = set(projection.losses) - DECLARED_LOSSES
                if extra:
                    failures.append(f"未声明 loss {sorted(extra)}")
                for loss in projection.losses:
                    losses[loss] += 1
                if result.operation.value != expected:
                    failures.append(f"意图 {result.operation.value} != 预期 {expected}")
                action = projection.payload.get("business_action") or {}
                if action:
                    actions[action.get("action", "?")] += 1
                rows.append(TurnResult(
                    script=script["script_id"], index=index + 1, user=turn["user"],
                    expected=expected, actual=result.operation.value,
                    status=projection.payload["clarification_info"]["reason"]
                    if projection.payload["needs_clarification"] else "ok",
                    action=(f"{action['action']}→{action.get('target_id')}@v{action.get('target_version')}"
                            if action else "—"),
                    losses=list(projection.losses), ok=not failures,
                    note=("；".join(failures) if failures else ""),
                ))
            except Exception as exc:  # 解析或投影抛错也算一条失败记录，不中断整轮
                rows.append(TurnResult(
                    script=script["script_id"], index=index + 1, user=turn["user"],
                    expected=expected, actual=type(exc).__name__, status="error", action="—",
                    losses=[], ok=False, note=str(exc)[:200],
                ))

    passed = sum(1 for row in rows if row.ok)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        "# D4 · 6 轮 Mock E2E 记录（组员1）",
        "",
        f"- 生成时间：{stamp}",
        f"- 脚本：`{SCRIPTS.relative_to(ROOT)}`（{len(data['scripts'])} 组 × 6 轮）",
        f"- 结果：**{passed}/{len(rows)} 轮通过**",
        f"- 环境：Python {sys.version.split()[0]}",
        "",
        "## 逐轮记录",
        "",
        "| 组 | 轮 | 用户输入 | 预期意图 | 实际意图 | 状态 | 业务动作提案 | losses | 结论 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row.script} | {row.index} | {row.user} | {row.expected} | {row.actual} | "
            f"{row.status} | {row.action} | {', '.join(row.losses) or '—'} | "
            f"{'PASS' if row.ok else 'FAIL：' + row.note} |"
        )
    # 覆盖矩阵：单轮样例数（d03_intents.json）× 六轮出现次数 × 提案/澄清
    single = Counter()
    intents_path = ROOT / "ai" / "fixtures" / "d03_intents.json"
    for entry in json.loads(intents_path.read_text(encoding="utf-8"))["entries"]:
        single[entry["intent"]["operation"]] += 1
    clarified = {row.expected for row in rows if row.status != "ok"}

    lines += [
        "",
        "## 覆盖矩阵（14 类 × 单轮样例 × 六轮出现）",
        "",
        "| 内部操作 | 单轮样例 | 六轮出现 | 业务动作提案 | 澄清降级 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for operation in IntentOperation:
        name = operation.value
        lines.append(
            f"| {name} | {single.get(name, 0)} | {operations.get(name, 0)} | "
            f"{'是' if name in actions else '—'} | {'是' if name in clarified else '—'} |"
        )
    lines += [
        "",
        "## 覆盖统计",
        "",
        f"- 出现的意图：{len(operations)} 类 — " + "、".join(
            f"{name}×{count}" for name, count in sorted(operations.items())),
        f"- 生成的业务动作提案：{len(actions)} 类 — " + ("、".join(
            f"{name}×{count}" for name, count in sorted(actions.items())) or "无"),
        f"- 有损降级（均在白名单内）：" + ("、".join(
            f"{name}×{count}" for name, count in sorted(losses.items())) or "无"),
        "",
        "## 口径",
        "",
        "- 每一轮都经过 `IntentParser.parse()` → `project_to_v3()`，投影由 RC4 的 `PublicIntent` 校验；",
        "- `business_action` 只有目标明确时才出现，且 `state_delta` 必须为空（提案不等于执行）；",
        "- `CURRICULUM_TARGET_UNRESOLVED` 是声明降级：SWITCH 的完整方案键只能由 Resolver 解析，",
        "  AI 侧给身份线索后转澄清，不允许自锁方案键；",
        "- 本记录只覆盖 AI → 契约单向链路；后端编排（ChatContextBuilder、生命周期事务）属组员3 的 D4 范围。",
        "",
    ]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:12]))
    print(f"\n已写入 {args.out}")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())

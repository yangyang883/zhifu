"""D5 · 跨会话记忆链路记录生成器（组员1）。

做什么
======
读 `ai/fixtures/d05_memory.json` 的 `scripts[0]`（6 轮、跨两段会话），逐轮：
1. 按轮级 session + 上下文构造 `TurnContext`（同一 student、不同 session）；
2. 走统一解析入口 `IntentParser.parse()`；
3. 投影到 RC4 公共契约，记录 `intent_type`、`requires_confirmation`、`business_action`、`losses`；
4. 断言：意图/作用域/待确认与脚本预期一致；出现白名单外的 loss 直接判失败。

产出 `artifacts/member1-d05/e2e-cross-session.md`。
用法：
    python scripts/member1/e2e_d5.py [--out PATH]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "ai" / "fixtures" / "d05_memory.json"

sys.path.insert(0, str(ROOT))

from ai.adapters.to_v3 import context_to_v3, project_to_v3  # noqa: E402
from ai.intent_parser import IntentParser  # noqa: E402
from ai.memory_keys import canonical_content, canonical_memory_key  # noqa: E402
from ai.turn_context import TurnContext  # noqa: E402
from backend.app.contracts.v3 import CurriculumKey  # noqa: E402

DECLARED_LOSSES = {"CURRICULUM_TARGET_UNRESOLVED"}

FIN = CurriculumKey(cohort=2024, major_code="DEMO-FIN", program_track="none",
                    curriculum_id="fin-2024", curriculum_version="mock-v1")
LONG_TERM = {"key": "avoid_early_class", "action": "add", "scope": "long_term"}


@dataclass
class TurnResult:
    index: int
    session: str
    user: str
    expected: str
    actual: str
    scope: str
    confirm: str
    clarify: str
    intent_type: str
    action: str
    losses: list[str]
    ok: bool


def build_context(session: str, index: int, *, with_long_term: bool) -> TurnContext:
    return TurnContext.model_validate({
        "request_id": f"e2e-{session}-{index}",
        "student_id": "stu-e2e",
        "session_id": session,
        "curriculum": FIN,
        "turn_index": index,
        "state_version": 1,
        "effective_state": [LONG_TERM] if with_long_term else [],
    })


def run() -> tuple[list[TurnResult], dict]:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    script = data["scripts"][0]
    parser = IntentParser(mode="mock")
    rows: list[TurnResult] = []
    scopes: Counter[str] = Counter()
    problems: list[str] = []

    for index, turn in enumerate(script["turns"], start=1):
        # 第一轮之后上下文里已有长期偏好（模拟后端恢复出来的生效状态）
        context = build_context(turn["session"], index, with_long_term=index > 1)
        result = parser.parse(turn["user"], context)
        projection = project_to_v3(result, context=context_to_v3(context))
        payload = projection.payload
        expect = turn["expect"]
        where = f"#{index} {turn['user']}"

        actual_operation = result.operation.value
        ok = True
        if "operation" in expect and actual_operation != expect["operation"]:
            ok = False
            problems.append(f"{where}: 意图 {actual_operation} != {expect['operation']}")
        for item in result.constraints:
            scopes[item.scope.value] += 1
            if "scope" in expect and item.scope.value != expect["scope"]:
                ok = False
                problems.append(f"{where}: scope {item.scope.value} != {expect['scope']}")
        if "requires_confirmation" in expect and result.requires_confirmation is not expect["requires_confirmation"]:
            ok = False
            problems.append(f"{where}: requires_confirmation 不符")
        if "clarify_reason" in expect and (
                result.clarification is None
                or result.clarification.reason.value != expect["clarify_reason"]):
            ok = False
            problems.append(f"{where}: 澄清原因不符")
        extra = set(projection.losses) - DECLARED_LOSSES
        if extra:
            ok = False
            problems.append(f"{where}: 未声明 loss {sorted(extra)}")

        action = payload.get("business_action") or {}
        rows.append(TurnResult(
            index=index,
            session=turn["session"],
            user=turn["user"],
            expected=expect.get("operation", "—"),
            actual=actual_operation,
            scope=",".join(item.scope.value for item in result.constraints) or "—",
            confirm="是" if result.requires_confirmation else "—",
            clarify=result.clarification.reason.value if result.clarification else "—",
            intent_type=payload["intent_type"],
            action=f"{action.get('action')}→{action.get('target_id')}" if action else "—",
            losses=projection.losses,
            ok=ok,
        ))

    summary = {
        "script": script["script_id"],
        "title": script.get("title", ""),
        "total": len(rows),
        "passed": sum(1 for row in rows if row.ok),
        "scopes": dict(scopes),
        "proposals": sum(1 for row in rows if row.action != "—"),
        "problems": problems,
        "notes": script.get("note", ""),
    }
    return rows, summary


def render(rows: list[TurnResult], summary: dict) -> str:
    lines = [
        "# D5 · 跨会话记忆链路记录（组员1）",
        "",
        f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- 脚本：`ai/fixtures/d05_memory.json` · `{summary['script']}`",
        f"- 场景：{summary['title']}",
        f"- 结果：**{summary['passed']}/{summary['total']} 轮通过**",
        f"- 说明：{summary['notes']}",
        "",
        "## 逐轮记录",
        "",
        "| 会话 | 轮 | 用户输入 | 预期意图 | 实际意图 | scope | 待确认 | 澄清 | 投影 intent_type | 提案 | losses | 结论 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row.session} | {row.index} | {row.user} | {row.expected} | {row.actual} | "
            f"{row.scope} | {row.confirm} | {row.clarify} | {row.intent_type} | {row.action} | "
            f"{','.join(row.losses) or '—'} | {'PASS' if row.ok else 'FAIL'} |"
        )
    lines += [
        "",
        "## 作用域统计",
        "",
        f"- 出现的 scope：{summary['scopes'] or '—'}",
        f"- 生成的业务动作提案：{summary['proposals']} 条",
        "",
        "## 口径",
        "",
        "- AI 只读上下文：两段会话共享 `student_id`、`session_id` 不同，解析结果不依赖进程内状态；",
        "- 长期偏好必须 `requires_confirmation=true`；作用域为 `current_plan` 的不得升成长期；",
        "- 缺 `memory_id` 的记忆删除一律澄清，不拿 `key` 当身份；",
        "- 本记录只到 AI → 契约链路；确认、去重、跨会话恢复的实际落库由组员3 的 MemoryGuard 执行。",
    ]
    if summary["problems"]:
        lines += ["", "## 失败明细", ""] + [f"- {item}" for item in summary["problems"]]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "artifacts" / "member1-d05" / "e2e-cross-session.md"))
    args = parser.parse_args()
    rows, summary = run()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(rows, summary), encoding="utf-8")

    # 去重前提自检：同一偏好在不同会话里必须落到同一段内容串
    key = canonical_memory_key("以后都尽量别给我排早八")
    print(f"canonical: {key.value if key else None} -> {canonical_content(key) if key else None}")
    print(f"result: {summary['passed']}/{summary['total']} 轮通过 -> {out}")
    return 0 if not summary["problems"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

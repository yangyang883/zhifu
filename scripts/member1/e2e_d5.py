"""D5 · 跨会话记忆链路记录生成器（组员1）。

做什么
======
读 `ai/fixtures/d05_memory.json` 的 `scripts[0]`（6 轮、跨两段会话），逐轮：
1. 按轮级 session + 上下文构造 `TurnContext`（同一 student、不同 session）；
2. 走统一解析入口 `IntentParser.parse()`；
3. 投影到 RC4 公共契约，记录 `intent_type`、`requires_confirmation`、`business_action`、`losses`；
4. 断言：意图/作用域/待确认与脚本预期一致；出现白名单外的 loss 直接判失败。

D5 补接：跨会话不再"假装已生效"
================================
早期版本用一个 `with_long_term=index>1` 的开关，从第 2 轮起就把长期偏好塞进
`effective_state`，等于假设"它已经生效了"。这在真实链路上不成立：偏好要经过
**候选 → 用户声明 → 一致核对 → 授权确认** 才会跨会话可用。本脚本按组员3 的口径
把这条链路显式跑一遍，并把三段产物打印出来，供后端照接：

- `declaration`：受信任测试入口在**创建候选时**提交的结构化用户声明（`source=user`）；
- 一致性核对：`declaration.content == proposal_content(提案)`，对不上不得保存；
- 去重：`(student_id, curriculum_id, content)` 命中已有记录就复用其 `memory_id`；
- 授权：同一 `memory_id` 被用户确认后 `pending -> confirmed`，下一会话再由后端恢复。

注意：这里的 `SimulatedMemoryStore` 只演示**协议与状态机**，不落库、不产生副作用。
真实写入、确认与恢复由组员3 的 MemoryGuard 执行。

产出 `artifacts/member1-d05/e2e-cross-session.md`。
用法：
    python scripts/member1/e2e_d5.py [--out PATH]
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "ai" / "fixtures" / "d05_memory.json"

sys.path.insert(0, str(ROOT))

from ai.adapters.to_v3 import context_to_v3, project_to_v3  # noqa: E402
from ai.intent_parser import IntentParser  # noqa: E402
from ai.intent_schema import MemoryProposal  # noqa: E402
from ai.memory_keys import (canonical_content, canonical_memory_key,  # noqa: E402
                            proposal_content)
from ai.turn_context import TurnContext  # noqa: E402
from backend.app.contracts.v3 import CurriculumKey  # noqa: E402

DECLARED_LOSSES = {"CURRICULUM_TARGET_UNRESOLVED"}

FIN = CurriculumKey(cohort=2024, major_code="DEMO-FIN", program_track="none",
                    curriculum_id="fin-2024", curriculum_version="mock-v1")
LONG_TERM = {"key": "avoid_early_class", "action": "add", "scope": "long_term"}
#: 声明来源。按组员3 的 D5 反馈：跨会话演示走显式用户声明，不必等 D7。
DECLARED_SOURCE = "user"

#: 记忆 ID 的生成域。组员3 的实现含 request_id（故跨轮会得到不同 ID），
#: 所以收敛靠下面的去重键，而不是靠 UUID 本身。
MEMORY_ID_NAMESPACE = uuid.UUID("6f9619ff-8b86-d011-b42d-00c04fc964ff")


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
    memory: str
    ok: bool


class SimulatedMemoryStore:
    """协议级模拟：去重 + 状态机。真实实现由组员3 的 MemoryGuard 承担。"""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str, str], dict] = {}
        self.log: list[str] = []

    @staticmethod
    def new_memory_id(student_id: str, session_id: str, request_id: str,
                      content: str) -> str:
        """照后端口径：uuid5([student, session, request_id, content])。

        这个 ID **不含去重语义**——换一轮 request_id 就换一个 ID，因此入库时必须
        再按 `(student_id, curriculum_id, content)` 收敛。
        """
        return str(uuid.uuid5(MEMORY_ID_NAMESPACE,
                              f"{student_id}|{session_id}|{request_id}|{content}"))

    def upsert(self, declaration: dict, proposal: MemoryProposal) -> tuple[dict, str]:
        content = proposal_content(proposal)
        if declaration["content"] != content:
            raise ValueError(
                f"声明与解析不一致：declaration={declaration['content']} vs proposal={content}")
        dedup = (declaration["student_id"], declaration["curriculum_id"] or "", content)
        row = self.rows.get(dedup)
        if row is not None:
            return row, f"去重命中已有记录 {row['memory_id']}（未新建）"
        memory_id = self.new_memory_id(declaration["student_id"], declaration["session_id"],
                                       declaration["request_id"], content)
        row = {
            "memory_id": memory_id,
            "key": proposal.key,
            "value": proposal.value,
            "content": content,
            "scope": proposal.scope.value,
            "source": declaration["source"],
            "status": "pending",
            "student_id": declaration["student_id"],
            "curriculum_id": declaration["curriculum_id"],
        }
        self.rows[dedup] = row
        return row, f"首次入库 {memory_id}（source={row['source']}）"

    def confirm(self, memory_id: str) -> tuple[dict | None, str]:
        for row in self.rows.values():
            if row["memory_id"] != memory_id:
                continue
            if row["source"] != DECLARED_SOURCE:
                return row, (f"拒绝确认：source={row['source']} 的候选只能停在 pending"
                             "（后端约束 status<>'confirmed' OR source<>'mock'）")
            row["status"] = "confirmed"
            return row, "确认成功：pending -> confirmed（source=user，可跨会话召回）"
        return None, "未找到该 memory_id"


def make_declaration(context: TurnContext, proposal: MemoryProposal) -> dict:
    """受信任测试入口提交的结构化用户声明（创建候选时一并给出）。"""
    return {
        "student_id": context.student_id,
        "session_id": context.session_id,
        "curriculum_id": context.curriculum.curriculum_id if context.curriculum else None,
        "request_id": context.request_id,
        "key": proposal.key,
        "value": proposal.value,
        "content": proposal_content(proposal),
        "scope": proposal.scope.value,
        "source": DECLARED_SOURCE,
    }


@dataclass
class Chain:
    declarations: list[dict] = field(default_factory=list)
    events: list[str] = field(default_factory=list)


def build_context(session: str, index: int, *, pending: dict | None = None,
                  effective: list[dict] | None = None) -> TurnContext:
    payload = {
        "request_id": f"e2e-{session}-{index}",
        "student_id": "stu-e2e",
        "session_id": session,
        "curriculum": FIN,
        "turn_index": index,
        "state_version": 1,
        "effective_state": effective or [],
    }
    if pending is not None:
        payload["pending_memory"] = {
            "memory_id": pending["memory_id"], "key": pending["key"],
            "value": pending["value"], "scope": pending["scope"],
            "source": pending["source"], "status": pending["status"],
            "curriculum_id": pending["curriculum_id"],
        }
    return TurnContext.model_validate(payload)


def run() -> tuple[list[TurnResult], dict]:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    script = data["scripts"][0]
    parser = IntentParser(mode="mock")
    store = SimulatedMemoryStore()
    chain = Chain()
    rows: list[TurnResult] = []
    scopes: Counter[str] = Counter()
    problems: list[str] = []

    # 会话内状态：A 段待确认的候选、B 段已确认的生效偏好
    pending_row: dict | None = None
    confirmed_row: dict | None = None

    for index, turn in enumerate(script["turns"], start=1):
        session = turn["session"]
        is_new_session = session == "sess-b"

        # 会话 B 的生效偏好由**已确认记录**恢复，而不是脚本硬塞
        effective = [LONG_TERM] if (is_new_session and confirmed_row is not None) else []
        # "确认/删除"这类句子本身不含 ID，ID 只能来自上下文下发的引用
        pending = pending_row if index == 2 else None

        context = build_context(session, index, pending=pending, effective=effective)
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

        # ---- 记忆链路：提案 -> 声明 -> 核对 -> 去重 -> 授权
        memory_note = "—"
        if result.memory is not None:
            declaration = make_declaration(context, result.memory)
            row, note = store.upsert(declaration, result.memory)
            chain.declarations.append(declaration)
            chain.events.append(f"#{index} 声明核对一致 → {note}")
            memory_note = f"{row['content']}@{row['memory_id'][:8]}"
            if is_new_session:
                chain.events.append(f"#{index} 会话 B 已由 confirmed 记录恢复生效偏好")
            else:
                pending_row = row
        if index == 2:
            if pending_row is None:
                ok = False
                problems.append(f"{where}: 没有可确认的候选，链路不完整")
            else:
                row, note = store.confirm(pending_row["memory_id"])
                chain.events.append(f"#{index} 授权 {pending_row['memory_id'][:8]} → {note}")
                if row is None or row["status"] != "confirmed":
                    ok = False
                    problems.append(f"{where}: 确认未生效（{note}）")
                else:
                    confirmed_row = row
                    memory_note = f"{row['content']}@{row['memory_id'][:8]} confirmed"

        action = payload.get("business_action") or {}
        rows.append(TurnResult(
            index=index,
            session=session,
            user=turn["user"],
            expected=expect.get("operation", "—"),
            actual=actual_operation,
            scope=",".join(item.scope.value for item in result.constraints) or "—",
            confirm="是" if result.requires_confirmation else "—",
            clarify=result.clarification.reason.value if result.clarification else "—",
            intent_type=payload["intent_type"],
            action=f"{action.get('action')}→{action.get('target_id')}" if action else "—",
            losses=projection.losses,
            memory=memory_note,
            ok=ok,
        ))

    # ---- 去重自检：三种不同说法、不同 session 复述同一偏好，必须收敛到同一 memory_id
    dedup_evidence: list[str] = []
    probe_texts = ["以后每次期末周都尽量别给我排早八", "别再给我排早八了", "给我记住，以后都避开早八"]
    for i, text in enumerate(probe_texts, start=1):
        ctx = build_context("sess-c", 10 + i)
        probe = parser.parse(text, ctx)
        if probe.memory is None:
            dedup_evidence.append(f"- `{text}` → 未出提案")
            continue
        declaration = make_declaration(ctx, probe.memory)
        row, note = store.upsert(declaration, probe.memory)
        dedup_evidence.append(f"- `{text}` → content=`{row['content']}` · {note}")
    distinct_ids = {row["memory_id"] for row in store.rows.values()}
    dedup_ok = len(distinct_ids) == 1

    summary = {
        "script": script["script_id"],
        "title": script.get("title", ""),
        "total": len(rows),
        "passed": sum(1 for row in rows if row.ok),
        "scopes": dict(scopes),
        "proposals": sum(1 for row in rows if row.action != "—"),
        "problems": problems,
        "notes": script.get("note", ""),
        "chain": chain,
        "store": store,
        "dedup_evidence": dedup_evidence,
        "dedup_ok": dedup_ok,
        "distinct_ids": sorted(distinct_ids),
    }
    return rows, summary


def render(rows: list[TurnResult], summary: dict) -> str:
    chain: Chain = summary["chain"]
    store: SimulatedMemoryStore = summary["store"]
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
        "| 会话 | 轮 | 用户输入 | 预期意图 | 实际意图 | scope | 待确认 | 澄清 | 投影 intent_type | 提案 | 记忆链路 | losses | 结论 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row.session} | {row.index} | {row.user} | {row.expected} | {row.actual} | "
            f"{row.scope} | {row.confirm} | {row.clarify} | {row.intent_type} | {row.action} | "
            f"{row.memory} | {','.join(row.losses) or '—'} | {'PASS' if row.ok else 'FAIL'} |"
        )

    lines += [
        "",
        "## 记忆链路（提案 → 声明 → 核对 → 去重 → 授权）",
        "",
        "按组员3 的口径：跨会话演示走**显式用户声明** `source=user`，不等 D7。",
        "",
        "### 1. 结构化用户声明（创建候选时提交）",
        "",
        "```json",
        json.dumps(chain.declarations[0], ensure_ascii=False, indent=2) if chain.declarations else "{}",
        "```",
        "",
        "### 2. 一致性核对与去重",
        "",
        "\n".join(summary["dedup_evidence"]) or "- （无）",
        "",
        f"- 去重后 memory_id 唯一集合：`{summary['distinct_ids']}` → "
        f"{'收敛到一个 ID ✅' if summary['dedup_ok'] else '未能收敛 ❌'}",
        "",
        "### 3. 授权与状态机",
        "",
        "| memory_id | content | source | status | 结论 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in store.rows.values():
        lines.append(f"| `{row['memory_id'][:8]}…` | `{row['content']}` | "
                     f"{row['source']} | {row['status']} | "
                     f"{'可跨会话召回' if row['status'] == 'confirmed' else '仅候选'} |")

    lines += [
        "",
        "### 4. 链路事件",
        "",
        "\n".join(f"- {item}" for item in chain.events) or "- （无）",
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
        "- 长期偏好同时产出 `memory` 提案（`key`/`value`/`source_text`），后端据此建候选与去重；",
        "- `memory_id` 由后端生成并随上下文下发，AI 不猜 ID；缺 ID 的确认/删除一律澄清；",
        "- `source=mock` 的候选只能停在 `pending`；跨会话生效只认 `source=user` + 用户授权；",
        "- 本记录的 `SimulatedMemoryStore` 只演示协议与状态机，真实落库由组员3 的 MemoryGuard 执行。",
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
    print(f"memory_id 收敛：{summary['distinct_ids']} -> {'OK' if summary['dedup_ok'] else 'FAIL'}")
    print(f"result: {summary['passed']}/{summary['total']} 轮通过 -> {out}")
    return 0 if not summary["problems"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""真实 Qwen 调用入口与验证脚手架（组员1 · 集成阶段）。

为什么需要这个脚本
==================
组员3 的集成任务里有三条只能靠真实调用证明：

1. 「提供 e4eabb6 对应的真实 AI 调用入口及依赖配置」——需要一个不依赖 pytest、
   能直接跑的入口，且凭据只从环境/`.env` 读；
2. 「真实 Qwen 的 6–8 轮对话验证，保存脱敏请求、响应、模型名、Prompt 版本、耗时及错误记录」；
3. 「对模型超时、输出非法及歧义场景进行真实后端异常联调」。

本脚本不造假：请求体由 `ai.prompts.build_messages()` 真实构造（与 `IntentParser._from_qwen`
调的是同一个函数），响应来自真实 HTTP，落盘前全部过 `mask_secret()`。

用法
====
    python scripts/member1/real_qwen_probe.py --check      # 只验配置，不联网
    python scripts/member1/real_qwen_probe.py --dry-run    # 打印将发送的 messages（脱敏）
    python scripts/member1/real_qwen_probe.py              # 8 轮真实对话
    python scripts/member1/real_qwen_probe.py --errors     # 超时 / 无效 Key / 坏模型
    python scripts/member1/real_qwen_probe.py --turns 4    # 只跑前 4 轮

输出（默认 `artifacts/member1-real-qwen/`）：
    turns.jsonl    每轮一条：模型名、Prompt 版本、耗时、脱敏请求/响应、错误码
    errors.jsonl   异常场景同上
    report.md      汇总表 + 配置摘要（不含密钥）

凭据：`QWEN_BASE_URL` / `QWEN_MODEL` / `QWEN_API_KEY` / `QWEN_TIMEOUT` / `QWEN_TEMPERATURE`，
写在仓库根的 `.env`（`.gitignore` 已忽略）。模板见 `.env.example`。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai import errors  # noqa: E402
from ai.intent_parser import IntentParser  # noqa: E402
from ai.intent_schema import PROMPT_VERSION  # noqa: E402
from ai.prompts import PROMPT_FINGERPRINT, build_messages, render_turn_context  # noqa: E402
from ai.provider import (  # noqa: E402
    ModelResponse,
    QwenProvider,
    ProviderConfig,
    mask_secret,
    new_request_id,
)
from ai.turn_context import PendingMemory, TurnContext  # noqa: E402

OUT_DIR = REPO_ROOT / "artifacts" / "member1-real-qwen"
#: 各剧本的证据目录：学分剧本单独放，免得覆盖掉 D6 那份 8 轮记录。
OUT_DIRS = {
    "default": OUT_DIR,
    "credit": REPO_ROOT / "artifacts" / "member1-d07-credit-bounds",
}


def use_script(name: str) -> None:
    """把落盘目录切到对应剧本。"""

    global OUT_DIR
    OUT_DIR = OUT_DIRS.get(name, OUT_DIR)


class RecordingProvider(QwenProvider):
    """留存最近一次响应，供证据落盘。

    解析失败时 `AIError` 只带错误码与字段名，拿不到模型原话——而"模型到底返回了什么"
    正是联调证据的核心。所以在这里留痕，不依赖 parse 成功与否。
    """

    last: "ModelResponse | None" = None

    def chat_json(self, *args: Any, **kwargs: Any) -> Any:
        response = super().chat_json(*args, **kwargs)
        self.last = response
        return response


CURRICULUM = {
    "cohort": 2024, "major_code": "DEMO-FIN", "program_track": "none",
    "curriculum_id": "fin-2024", "curriculum_version": "mock-v1",
}

#: 8 轮真实对话。第 4 轮的输入在运行时生成（依赖第 2 轮模型真实产出的提案），
#: 不是预置记录——组员3 明确要求「不能中途替换为预置记录」。
DEFAULT_SCRIPT: list[tuple[str | None, str]] = [
    ("我们专业大二下要修哪些课", "整学期课程清单：只读，不得产生任何变更"),
    ("以后都尽量别给我排早八", "长期偏好：只提案 + 待确认"),
    ("这周先别排早八", "本轮约束：不得升长期"),
    (None, "确认上一轮提案：需要后端下发 memory_id"),
    ("换成2025级数据科学", "换方案：AI 只给身份线索，目标由 Resolver 回填"),
    ("我 DS201 挂了", "学业事实：_FAILED/USER_DECLARED 候选"),
    ("早八和周五都不行", "多约束：同句两条本轮约束可并存（与 mock 一致，不强制澄清）"),
    ("把那条早八偏好删掉", "删除：无 ID 必须澄清"),
]

#: D7 学分剧本。组员3 要的"实际解析样例"就在这份 turns.jsonl 里：每轮都记录
#: 模型产出的 operation / goal / constraints，而不只是"成功或失败"。
CREDIT_SCRIPT: list[tuple[str, str]] = [
    ("这学期尽量修 18 学分", "软目标：走 goal.target_credits，不产 credit_bounds"),
    ("不对，这学期必须修满 18 学分", "硬下限：credit_bounds.min_credits=18, hard=true"),
    ("最多别超过 22 学分", "只给上限：partial=true，不得自己补下限"),
    ("就把学分固定在 18 学分吧", "固定学分：min == max == 18"),
    ("这学期学分控制在 18 到 20 之间", "闭区间：两端都要给"),
    ("取消学分限制", "撤销：action=remove、params 空，且不得转 ROLLBACK_PLAN"),
    ("这学期最少 20 最多 10 学分", "非法区间：必须澄清 invalid_credit_bounds，不许自动调序"),
]

SCRIPT = DEFAULT_SCRIPT

SCRIPT_NOTES = {"default": "D6 八轮对话", "credit": "D7 学分上下限七轮"}


# ---------------------------------------------------------------- 配置

def load_config() -> ProviderConfig:
    return ProviderConfig.from_env()


def describe_config(cfg: ProviderConfig) -> dict[str, Any]:
    """报告用摘要。密钥只暴露前缀与长度，绝不落全文。"""
    key = cfg.api_key or ""
    return {
        "base_url": cfg.base_url or "(未配置)",
        "model": cfg.model or "(未配置)",
        "api_key": (f"{key[:4]}…（{len(key)} 位）" if key else "(未配置)"),
        "timeout": cfg.timeout,
        "temperature": cfg.temperature,
        "prompt_version": PROMPT_VERSION,
        "prompt_fingerprint": PROMPT_FINGERPRINT,
    }


def check_config(cfg: ProviderConfig) -> bool:
    missing = [
        name for name, value in (
            ("QWEN_BASE_URL", cfg.base_url),
            ("QWEN_MODEL", cfg.model),
            ("QWEN_API_KEY", cfg.api_key),
        ) if not value
    ]
    print("配置检查：")
    for name, value in describe_config(cfg).items():
        print(f"  {name:18s} = {value}")
    if missing:
        print("\n缺失：" + ", ".join(missing))
        print(f"请在 {REPO_ROOT / '.env'} 中补齐（模板见 .env.example）。")
        return False
    print("\n配置完整。")
    return True


# ---------------------------------------------------------------- 上下文

def make_context(turn: int, *, pending_memory: PendingMemory | None = None) -> TurnContext:
    return TurnContext.model_validate({
        "request_id": new_request_id(),
        "student_id": "S-REAL-001",
        "session_id": "sess-real-01",
        "curriculum": CURRICULUM,
        "turn_index": turn,
        "state_version": turn,
        **({"pending_memory": pending_memory.model_dump(mode="json")} if pending_memory else {}),
    })


def record_turn(turn: int, text: str, note: str, context: TurnContext,
                messages: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "turn": turn,
        "note": note,
        "user_text": text,
        "request_id": context.request_id,
        "model": None,
        "source": "qwen",
        "prompt_version": PROMPT_VERSION,
        "prompt_fingerprint": PROMPT_FINGERPRINT,
        "latency_ms": None,
        "error_code": None,
        "error_detail": None,
        "operation": None,
        "status": None,
        "requires_confirmation": None,
        "clarify_reason": None,
        "memory_proposal": None,
        "fact_claims": None,
        "messages_masked": [{"role": m["role"], "content": mask_secret(m["content"])}
                            for m in messages],
        "response_masked": None,
    }


# ---------------------------------------------------------------- 一轮

def run_turn(parser: IntentParser, provider: QwenProvider, turn: int, text: str,
             note: str, *, pending_memory: PendingMemory | None = None,
             out: list[dict[str, Any]]) -> TurnContext:
    context = make_context(turn, pending_memory=pending_memory)
    messages = build_messages(text, context=render_turn_context(context),
                                  curriculum=context.curriculum)
    row = record_turn(turn, text, note, context, messages)
    try:
        result = parser.parse(text, context)
        row.update({
            "model": result.model,
            "operation": result.operation.value,
            "status": result.status.value,
            "requires_confirmation": result.requires_confirmation,
            "clarify_reason": result.clarification.reason.value if result.clarification else None,
            "memory_proposal": result.memory.model_dump(mode="json") if result.memory else None,
            "fact_claims": [c.model_dump(mode="json") for c in result.fact_claims] or None,
            # D7：学分剧本要证明"模型说了什么、我们解析成了什么字段"。
            # 只记成功与否拿不出解析样例，后端也无从核对字段映射。
            "goal": result.goal.model_dump(mode="json") if result.goal else None,
            "constraints": [item.model_dump(mode="json") for item in result.constraints] or None,
        })
    except errors.AIError as exc:
        row.update({"error_code": exc.code, "error_detail": exc.public_dict()["detail"]})
    # 无论成败都落盘模型原话与耗时：失败轮正是最需要证据的地方。
    execution = getattr(provider, "last", None)
    if execution is not None:
        row["latency_ms"] = round(execution.latency_ms, 1)
        row["response_masked"] = mask_secret(execution.content)
        row["model"] = row["model"] or execution.model
    out.append(row)
    flag = "OK " if not row["error_code"] else "ERR"
    print(f"  #{turn} [{flag}] {text[:18]:<18s} -> "
          f"{row['operation'] or row['error_code']}"
          f"{' / ' + row['clarify_reason'] if row['clarify_reason'] else ''}")
    return context


# ---------------------------------------------------------------- 主流程

def run_script(cfg: ProviderConfig, turns: int,
               script: list[tuple[str | None, str]] | None = None) -> list[dict[str, Any]]:
    script = SCRIPT if script is None else script
    out: list[dict[str, Any]] = []
    memory_id_from_backend: str | None = None
    with RecordingProvider(cfg) as provider:
        parser = IntentParser(mode="qwen", provider=provider)
        for index, (text, note) in enumerate(script[:turns], start=1):
            if text is None:
                if memory_id_from_backend is None:
                    print(f"  #{index} [SKIP] 第 2 轮没有产出 memory 提案，确认轮无法构造")
                    continue
                text = "确认这条早八偏好"
                # 模拟后端「已建候选、下发 ID」：key/value 取自第 2 轮模型真实输出，
                # 只有 ID 是这里生成的（后端建库时由 uuid5 生成，AI 侧无从得知）。
                pending = PendingMemory(
                    memory_id=memory_id_from_backend,
                    key="avoid_early_class", value="true", scope="long_term", source="user",
                )
                run_turn(parser, provider, index, text, note,
                         pending_memory=pending, out=out)
                continue
            run_turn(parser, provider, index, text, note, out=out)
            latest = out[-1]
            if latest["memory_proposal"]:
                memory_id_from_backend = f"mem-real-{latest['request_id'][:8]}"
    return out


def run_errors(cfg: ProviderConfig) -> list[dict[str, Any]]:
    """异常联调：超时、无效 Key、不存在模型。都是真实 HTTP，不 mock。"""
    scenarios = [
        ("超时", ProviderConfig.from_values(cfg.base_url, cfg.model, cfg.api_key,
                                          timeout=0.01, temperature=cfg.temperature),
         "E-QWEN-TIMEOUT"),
        ("无效 Key", ProviderConfig.from_values(cfg.base_url, cfg.model,
                                              api_key="sk-invalid-000000", timeout=cfg.timeout,
                                              temperature=cfg.temperature),
         "E-QWEN-HTTP"),
        ("不存在的模型", ProviderConfig.from_values(cfg.base_url, "no-such-model-xyz",
                                                cfg.api_key, timeout=cfg.timeout,
                                                temperature=cfg.temperature),
         "E-QWEN-HTTP"),
    ]
    out: list[dict[str, Any]] = []
    for index, (name, scoped, expected) in enumerate(scenarios, start=1):
        context = make_context(index)
        text = "以后都尽量别给我排早八"
        messages = build_messages(text, context=render_turn_context(context),
                                  curriculum=context.curriculum)
        row = record_turn(index, text, f"异常场景：{name}（期望 {expected}）", context, messages)
        provider = RecordingProvider(scoped)
        started = time.perf_counter()
        try:
            with provider:
                result = IntentParser(mode="qwen", provider=provider).parse(text, context)
                row.update({"operation": result.operation.value, "status": result.status.value,
                            "model": result.model})
        except errors.AIError as exc:
            row.update({"error_code": exc.code, "error_detail": exc.public_dict()["detail"],
                        "model": scoped.model})
        execution = provider.last
        if execution is not None:
            row["latency_ms"] = round(execution.latency_ms, 1)
            row["response_masked"] = mask_secret(execution.content)
        else:
            # 请求根本没拿到响应：耗时按墙钟记，否则异常记录里会缺这一项。
            row["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        row["expected_error"] = expected
        row["as_expected"] = row["error_code"] == expected
        out.append(row)
        print(f"  [{index}] {name:<8s} 期望 {expected} | 实际 {row['error_code']} "
              f"| {'符合' if row['as_expected'] else '不符'}")
    return out


def write_outputs(rows: list[dict[str, Any]], name: str) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / name
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path


def _load_rows(name: str) -> list[dict[str, Any]]:
    """回读已落盘的行：`--errors` 单独跑时不能让汇总丢掉对话轮次。"""

    path = OUT_DIR / name
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def outcome_summary(row: dict[str, Any]) -> str:
    """把一轮的 goal / constraints 压成一行，供报告表格与人工核对。"""

    parts: list[str] = []
    goal = row.get("goal") or {}
    if goal.get("target_credits") is not None:
        parts.append(f"target_credits={goal['target_credits']}")
    if goal.get("horizon"):
        parts.append(f"horizon={goal['horizon']}")
    for item in row.get("constraints") or []:
        if not isinstance(item, dict):
            continue
        key = item.get("key")
        if key == "credit_bounds":
            params = item.get("params") or {}
            detail = ", ".join(f"{k}={v}" for k, v in params.items())
            parts.append(f"credit_bounds[{item.get('action')}]: {detail or '—'}")
        else:
            parts.append(f"{key}[{item.get('action')}]")
    return "; ".join(parts) or "—"


def write_report(cfg: ProviderConfig, turns: list[dict[str, Any]],
                 errs: list[dict[str, Any]]) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # 两次运行（对话 / 异常）共用一份体检报告，缺哪边就读盘补哪边。
    turns = turns or _load_rows("turns.jsonl")
    errs = errs or _load_rows("errors.jsonl")
    lines = [
        "# 真实 Qwen 调用记录",
        "",
        f"- 生成时间：{datetime.now(timezone.utc).isoformat()}",
        f"- Prompt 版本：`{PROMPT_VERSION}`（指纹 `{PROMPT_FINGERPRINT}`）",
        "- 凭据：`.env`（已 gitignore），本文件不记录密钥",
        "",
        "## 配置",
        "",
        "| 项 | 值 |",
        "| --- | --- |",
    ]
    for key, value in describe_config(cfg).items():
        lines.append(f"| {key} | `{value}` |")
    if turns:
        ok = sum(1 for row in turns if not row["error_code"])
        latencies = [row["latency_ms"] for row in turns if row["latency_ms"]]
        lines += [
            "",
            f"## 对话轮次（{ok}/{len(turns)} 无错误"
            + (f"，均耗时 {sum(latencies) / len(latencies):.0f} ms" if latencies else "")
            + "）",
            "",
            "| # | 输入 | operation | status | 澄清原因 | 模型 | 耗时 ms | 错误 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for row in turns:
            lines.append(
                f"| {row['turn']} | {row['user_text']} | {row['operation'] or '—'} "
                f"| {row['status'] or '—'} | {row['clarify_reason'] or '—'} "
                f"| {row['model'] or '—'} | {row['latency_ms'] or '—'} "
                f"| {row['error_code'] or '—'} |"
            )
    detailed = [row for row in turns if row.get("goal") or row.get("constraints")]
    if detailed:
        lines += [
            "",
            "## 约束与目标解析明细",
            "",
            "| # | 输入 | goal | constraints | 澄清 |",
            "| --- | --- | --- | --- | --- |",
        ]
        for row in detailed:
            goal = row.get("goal") or {}
            goal_text = (f"target_credits={goal['target_credits']}"
                         if goal.get("target_credits") is not None else "—")
            lines.append(
                f"| {row['turn']} | {row['user_text']} | {goal_text} "
                f"| {outcome_summary({'constraints': row.get('constraints')})} "
                f"| {row.get('clarify_reason') or '—'} |"
            )
    if errs:
        lines += ["", "## 异常联调", "",
                  "| 场景 | 期望 | 实际 | 符合 | 耗时 ms |", "| --- | --- | --- | --- | --- |"]
        for row in errs:
            lines.append(f"| {row['note']} | {row['expected_error']} | {row['error_code']} "
                         f"| {'是' if row['as_expected'] else '否'} | {row['latency_ms'] or '—'} |")
        lines += ["", f"异常场景符合预期：{sum(1 for r in errs if r['as_expected'])}/{len(errs)}"]
    lines += [
        "",
        "## 证据文件",
        "",
        "- `turns.jsonl`：每轮一条，含脱敏请求 messages、模型原话、模型名、Prompt 版本、耗时、错误码",
        "- `errors.jsonl`：三个异常场景同上",
        "- 密钥只以 `sk-w…（长度）` 形式出现，`.env` 已被 gitignore",
    ]
    path = OUT_DIR / "report.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description="真实 Qwen 调用入口与验证脚手架")
    ap.add_argument("--check", action="store_true", help="只检查配置，不联网")
    ap.add_argument("--dry-run", action="store_true", help="打印将发送的 messages（脱敏）")
    ap.add_argument("--errors", action="store_true", help="只跑异常场景")
    ap.add_argument("--script", choices=sorted(OUT_DIRS), default="default",
                    help="剧本：default=D6 八轮对话，credit=D7 学分上下限七轮")
    ap.add_argument("--turns", type=int, default=None, help="对话轮数，默认跑完整个剧本")
    args = ap.parse_args()

    use_script(args.script)
    script = CREDIT_SCRIPT if args.script == "credit" else DEFAULT_SCRIPT
    if args.turns is None:
        args.turns = len(script)

    cfg = load_config()
    if args.check:
        return 0 if check_config(cfg) else 2

    # dry-run 刻意不校验凭据：它正是用来在还没配 Key 时核对"将要发什么"的。
    if args.dry_run:
        text = "以后都尽量别给我排早八"
        context = make_context(1)
        print(f"Prompt 版本：{PROMPT_VERSION}（指纹 {PROMPT_FINGERPRINT}）")
        for message in build_messages(text, context=render_turn_context(context),
                                      curriculum=context.curriculum):
            print(f"\n--- {message['role']} ---")
            print(mask_secret(message["content"])[:1200])
        print("\n（dry-run：未发起网络请求）")
        return 0

    if not check_config(cfg):
        return 2

    turns: list[dict[str, Any]] = []
    errs: list[dict[str, Any]] = []
    if not args.errors:
        print("\n对话轮次：")
        turns = run_script(cfg, args.turns, script)
    else:
        print("\n异常联调：")
        errs = run_errors(cfg)

    if turns:
        print(f"\n已写 {write_outputs(turns, 'turns.jsonl')}")
    if errs:
        print(f"已写 {write_outputs(errs, 'errors.jsonl')}")
    print(f"汇总 {write_report(cfg, turns, errs)}")

    bad = [row for row in turns if row["error_code"]]
    mismatched = [row for row in errs if not row["as_expected"]]
    if bad:
        print(f"\n注意：{len(bad)} 轮出现错误码，详见 turns.jsonl")
    if mismatched:
        print(f"注意：{len(mismatched)} 个异常场景与预期不符，详见 errors.jsonl")
    return 0 if not bad and not mismatched else 1


if __name__ == "__main__":
    raise SystemExit(main())

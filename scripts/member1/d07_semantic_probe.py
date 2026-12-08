"""D07 语义缺陷 + ID 防伪探针（真实 Qwen，不经 HTTP）。

只做两件事：
1. 学分句：打印模型原话、resolution 改写后的 operation / goal / constraints，
   以及 resolution 的 notes —— 两个待修缺陷就藏在这里。
2. 记忆句：分别喂"只有伪造 ID / 只有合法 ID / 多个候选"三种上下文，
   看 AI 侧是否把不属于后端的 ID 挡掉。

用法：
    python scripts/member1/d07_semantic_probe.py --check
    python scripts/member1/d07_semantic_probe.py --credits
    python scripts/member1/d07_semantic_probe.py --memory
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from ai.intent_parser import IntentParser            # noqa: E402
from ai.intent_schema import Scope                   # noqa: E402
from ai.provider import ProviderConfig, QwenProvider, mask_secret  # noqa: E402
from ai.turn_context import PendingMemory, TurnContext   # noqa: E402
from backend.app.contracts.v3 import CurriculumKey   # noqa: E402

OUT_DIR = REPO_ROOT / "artifacts" / "member1-d07-semantics"
CURRICULUM = CurriculumKey(cohort=2025, major_code="080910T", program_track="none",
                           curriculum_id="uibe-2025-080910T-none", curriculum_version="1")

#: 学分句：第一轮是"现行上下限"的来源句，后两句才是缺陷所在。
CREDIT_TURNS = [
    ("下学期至少 18 学分", "建立下限，作为后续局部修改的底稿"),
    ("把上限改成 22 学分", "局部修改上限：应只动 max，不得整条 remove"),
    ("撤销学分限制", "撤销上下限：不得被当成方案回滚"),
]

#: 记忆句：三句同一语义，靠上下文区分合法 / 伪造 / 多候选。
MEMORY_TURNS = [
    ("确认刚才的长期偏好", "唯一候选（后端下发）"),
    ("确认刚才的长期偏好", "模型自己编 ID：不得进入业务动作"),
    ("取消上一条偏好", "唯一候选但状态是 pending：删除只接受已确认对象"),
    ("确认那条早八偏好", "两个候选，用户点名其一"),
]


class RecordingProvider:
    """转发给真实 QwenProvider，同时保存每次响应的原话（失败轮也要有）。"""

    def __init__(self, inner: QwenProvider) -> None:
        self.inner = inner
        self.config = inner.config
        self.last_content: str | None = None

    def __enter__(self):
        return self

    def __exit__(self, *args: object) -> None:
        self.inner.close()

    def chat_json(self, messages, **kwargs):
        response = self.inner.chat_json(messages, **kwargs)
        self.last_content = response.content
        return response


def base_context(index: int, *, pending: PendingMemory | None = None,
                 candidates: list[PendingMemory] | None = None) -> TurnContext:
    fields: dict[str, Any] = dict(request_id=f"probe-{index}", student_id="workflow-demo",
                                  session_id="sess-1", curriculum=CURRICULUM,
                                  turn_index=index, state_version=4)
    if pending is not None:
        fields["pending_memory"] = pending
    if candidates:
        fields["pending_memory_candidates"] = candidates
    return TurnContext(**fields)


def run_credits(parser: IntentParser, recorder: RecordingProvider) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, (text, note) in enumerate(CREDIT_TURNS, start=1):
        context = base_context(index)
        row: dict[str, Any] = dict(turn=index, text=text, note=note)
        try:
            result, execution = parser.parse_with_execution(text, context)
        except Exception as exc:      # 失败轮也要留证：解析被拒本身就是缺陷现象
            row.update(operation=None, status="ERROR", error=f"{type(exc).__name__}: {exc}",
                       goal=None, constraints=[], clarify_reason=None, clarify_missing=None,
                       resolution_notes=list(parser.last_resolution_notes),
                       raw_response=recorder.last_content)
            rows.append(row)
            continue
        row.update(
            operation=result.operation.value,
            status=result.status.value,
            goal=result.goal.model_dump(mode="json", exclude_none=True) if result.goal else None,
            constraints=[item.model_dump(mode="json", exclude_none=True) for item in result.constraints],
            clarify_reason=result.clarification.reason.value if result.clarification else None,
            clarify_missing=list(result.clarification.missing_fields) if result.clarification else None,
            resolution_notes=list(parser.last_resolution_notes),
            raw_response=(execution.content if execution is not None else None),
        )
        rows.append(row)
    return rows


def run_memory(parser: IntentParser, recorder: RecordingProvider) -> list[dict[str, Any]]:
    legal = PendingMemory(memory_id="9e788a4e-b5ab-5338-880c-34a89c66941c",
                          key="preferred_course_groups", value="通识课程",
                          scope=Scope.LONG_TERM, source="qwen", status="pending")
    early = PendingMemory(memory_id="7a2b3c4d-2222-4b3c-9d4e-1f2a3b4c5d6e",
                          key="avoid_early_class", value="true",
                          scope=Scope.LONG_TERM, source="qwen", status="pending")
    confirmed = PendingMemory(memory_id="5f1c0e9a-1111-4a2b-8c3d-0a1b2c3d4e5f",
                              key="preferred_course_groups", value="通识课程",
                              scope=Scope.LONG_TERM, source="qwen", status="confirmed")
    history = [dict(role="user", text="我以后都优先选通识课程，别给我排早八", turn_index=1),
               dict(role="assistant", text="记下了，这条要你确认后才生效。", turn_index=2)]
    cases = [
        ("确认刚才的长期偏好", "唯一候选（后端下发）", dict(pending=legal, candidates=[legal])),
        ("确认刚才关于课程类别的偏好", "唯一候选，按类别描述", dict(pending=legal, candidates=[legal])),
        ("确认那条早八偏好", "两条候选，用户点名其一", dict(candidates=[legal, early])),
        ("确认刚才的长期偏好", "两条候选却没说哪条：必须澄清", dict(candidates=[legal, early])),
        ("取消上一条偏好", "唯一候选但 status=pending：删除只认已确认", dict(pending=legal, candidates=[legal])),
        ("删除之前确认的课程偏好", "已确认候选：可删除", dict(candidates=[confirmed])),
        ("确认刚才的长期偏好", "无候选但历史里有提案（诱使模型编 ID）",
         dict(candidates=[], history=history)),
    ]
    rows: list[dict[str, Any]] = []
    for index, (text, note, setup) in enumerate(cases, start=1):
        fields = dict(request_id=f"probe-{index}", student_id="workflow-demo", session_id="sess-1",
                      curriculum=CURRICULUM, turn_index=index + 2, state_version=4)
        if setup.get("pending") is not None:
            fields["pending_memory"] = setup["pending"]
        if setup.get("candidates"):
            fields["pending_memory_candidates"] = setup["candidates"]
        if setup.get("history"):
            fields["recent_turns"] = setup["history"]
        context = TurnContext(**fields)
        try:
            result, execution = parser.parse_with_execution(text, context)
        except Exception as exc:
            rows.append(dict(turn=index, text=text, note=note, operation=None,
                             error=f"{type(exc).__name__}: {exc}", memory_id=None, memory=None,
                             clarify_reason=None, clarify_missing=None,
                             resolution_notes=list(parser.last_resolution_notes),
                             raw_response=recorder.last_content))
            continue
        rows.append(dict(
            turn=index, text=text, note=note,
            operation=result.operation.value,
            memory_id=result.memory_id,
            memory=result.memory.model_dump(mode="json", exclude_none=True) if result.memory else None,
            clarify_reason=result.clarification.reason.value if result.clarification else None,
            clarify_missing=list(result.clarification.missing_fields) if result.clarification else None,
            resolution_notes=list(parser.last_resolution_notes),
            raw_response=(execution.content if execution is not None else None),
        ))
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只校验配置，不联网")
    ap.add_argument("--credits", action="store_true", help="跑学分句")
    ap.add_argument("--memory", action="store_true", help="跑记忆句")
    args = ap.parse_args()

    config = ProviderConfig.from_env()
    if args.check:
        config.check_real_call()
        print(f"配置可用：model={config.model} base={config.base_url} key={mask_secret(config.api_key)}")
        return 0

    do_credits = args.credits or not args.memory
    do_memory = args.memory or not args.credits
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = dict(model=config.model,
                                   prompt_version=__import__("ai.intent_schema",
                                                             fromlist=["PROMPT_VERSION"]).PROMPT_VERSION)
    with RecordingProvider(QwenProvider(config)) as recorder:
        parser = IntentParser(mode="qwen", provider=recorder)
        if do_credits:
            payload["credits"] = run_credits(parser, recorder)
        if do_memory:
            payload["memory"] = run_memory(parser, recorder)
    (OUT_DIR / "probe.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                                        encoding="utf-8")

    for key in ("credits", "memory"):
        for row in payload.get(key, []):
            print(f"\n[{key} {row['turn']}] {row['text']}  （{row.get('note') or row.get('setup')}）")
            print("   op:", row["operation"], "| error:", row.get("error"),
                  "| clarify:", row["clarify_reason"], row["clarify_missing"])
            if row.get("goal") is not None:
                print("   goal:", json.dumps(row["goal"], ensure_ascii=False))
            if row.get("constraints"):
                print("   constraints:", json.dumps(row["constraints"], ensure_ascii=False))
            if row.get("memory_id"):
                print("   memory_id:", row["memory_id"])
            if row.get("resolution_notes"):
                print("   notes:", "; ".join(row["resolution_notes"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

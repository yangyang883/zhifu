"""Mock / 真实 Qwen 统一解析入口（组员1 · D3）。

契约（同一签名，调用方不区分模式）
==================================
`IntentParser(mode="mock" | "qwen").parse(text, context) -> IntentResult`

- 两条路径产出**同一类型**、走**同一套**消解与校验，`source` 字段如实标注。
- 失败一律抛 `ai.errors.AIError`，错误码可被 `backend/app/error_mapping.py` 直接映射：
  `E-QWEN-INVALID-JSON`（模型输出不是 JSON）、`E-SCHEMA-INVALID`（结构不符）、
  `E-UNKNOWN-OPERATION`（操作不在 14 类内部枚举内）、`E-INTENT-UNPARSEABLE`（Mock 无此样例）。
- **绝不降级成"猜一个"**：解析不出来就报错或转澄清，不返回半成品意图。

为什么 Mock 也要走消解层
========================
Mock 样例只给"结构骨架"，指代、否定、撤销由 `ai.resolution` 依据上下文补齐。
这样 D3 验证的是**链路**（上下文→消解→契约），而不是"样例里写死的答案"。
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from . import errors
from .intent_schema import (
    PROMPT_VERSION,
    IntentOperation,
    IntentResult,
    IntentStatus,
    normalize_model_payload,
)
from .memory_keys import has_long_term_cue
from .prompts import build_messages, describe as describe_prompt, render_turn_context
from .provider import QwenProvider, ModelResponse, extract_json_object
from .resolution import apply as apply_resolution
from .turn_context import TurnContext

DEFAULT_TABLE = Path(__file__).with_name("fixtures") / "d03_intents.json"
#: 按天追加的样例表。合并顺序即优先级：精确文本永远先命中，关键词匹配取最长文本。
EXTRA_TABLES = (Path(__file__).with_name("fixtures") / "d05_memory.json",)


class MockTable:
    """样例表：精确文本优先，其次按 match 关键词全部命中。"""

    def __init__(self, entries: list[dict[str, Any]]) -> None:
        self._entries = entries

    @classmethod
    def load(cls, path: Path | str = DEFAULT_TABLE) -> "MockTable":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(data["entries"])

    @classmethod
    def load_all(cls, paths: tuple[Path | str, ...] | None = None) -> "MockTable":
        """合并多天的样例表。旧的表不动，新的一天只追加自己的文件。"""
        entries: list[dict[str, Any]] = []
        for path in (DEFAULT_TABLE, *(paths if paths is not None else EXTRA_TABLES)):
            file = Path(path)
            if not file.exists():
                continue
            entries.extend(json.loads(file.read_text(encoding="utf-8"))["entries"])
        return cls(entries)

    def lookup(self, text: str) -> dict[str, Any] | None:
        normalized = " ".join(text.split())
        for entry in self._entries:
            if " ".join(entry["text"].split()) == normalized:
                return entry
        matches = [entry for entry in self._entries
                   if (entry.get("match") or [])
                   and all(key in normalized for key in entry["match"])]
        if not matches:
            return None
        # 命中越具体越优先：关键词多的压过关键词少的。
        # D5 起"早八"这类泛词只算 1 个关键词，不再把"确认那条早八偏好"误判成歧义。
        best = max(matches, key=lambda entry: (len(entry["match"]), len(entry["text"])))
        # 只有**同等具体**却指向不同操作时才算歧义，宁可报错也不替用户选
        rivals = [entry for entry in matches
                  if entry["intent"]["operation"] != best["intent"]["operation"]
                  and len(entry["match"]) == len(best["match"])]
        if rivals:
            raise errors.AIError(
                errors.AMBIGUOUS_INPUT,
                "这句话可能对应多个操作，需要澄清。",
                {"operations": sorted({e["intent"]["operation"] for e in [best, *rivals]})},
            )
        return best


class IntentParser:
    """统一入口。`mode` 只决定"结构从哪来"，消解与校验两条路径完全一致。"""

    def __init__(
        self,
        mode: Literal["mock", "qwen"] = "mock",
        *,
        provider: QwenProvider | None = None,
        table: MockTable | None = None,
    ) -> None:
        if mode == "qwen" and provider is None:
            raise ValueError("qwen 模式需要注入 QwenProvider（避免测试意外联网）")
        self.mode = mode
        self.provider = provider
        self.table = table if table is not None else MockTable.load_all()
        #: 最近一次上下文消解的备注。证据要能回答"AI 侧为什么这么判"，
        #: 而 notes 原先只存在于 `ResolutionResult` 内部，出不来。
        self.last_resolution_notes: list[str] = []
        #: qwen 路径上作用域闸门做过的调整，会并入 `last_resolution_notes`。
        self._scope_notes: list[str] = []

    # ---------------------------------------------------------------- 作用域闸门

    @staticmethod
    def apply_memory_scope(payload: dict[str, Any], text: str) -> list[str]:
        """按用户原话收窄长期记忆的作用域（组员3 D09 决策 4）。

        「下学期想修 12-16 学分」这类表达默认属于**当前规划**：模型若把它写成
        `memory` 提案或 `long_term` 约束，就在这里降回本轮，并留下备注。
        只有明确长期表达（"以后/每学期/一直…"）或明确要求记忆（"记住…"）才放行。

        不新增任何问句模板，也不改用户原话——只改模型输出的作用域字段。
        """
        if has_long_term_cue(text):
            return []
        # 确认/删除记忆是**生命周期动作**，`memory` 在这里承载"目标是哪一条"，
        # 不是新提案——把它降级会让"确认这条早八偏好"变成无目标动作。
        if payload.get("operation") in (IntentOperation.CONFIRM_MEMORY.value,
                                        IntentOperation.DELETE_MEMORY.value):
            return []
        notes: list[str] = []
        if payload.get("memory") is not None:
            payload.pop("memory", None)
            notes.append("memory: 无长期表达或记忆请求 -> 不生成长期记忆候选（当前规划作用域）")
        for index, item in enumerate(payload.get("constraints") or []):
            if isinstance(item, dict) and item.get("scope") == "long_term":
                item["scope"] = "current_plan"
                notes.append(f"constraints[{index}] {item.get('key')}: long_term -> current_plan")
        return notes

    # ---------------------------------------------------------------- 公共入口

    def parse(self, text: str, context: TurnContext) -> IntentResult:
        result, _ = self.parse_with_execution(text, context)
        return result

    def parse_with_execution(self, text: str, context: TurnContext) -> tuple[IntentResult, ModelResponse | None]:
        if not text or not text.strip():
            raise errors.AIError(errors.INTENT_UNPARSEABLE, "输入为空。", {})
        if self.mode == "mock":
            payload, execution = self._from_mock(text, context)
        else:
            payload, execution = self._from_qwen(text, context)
        self.last_resolution_notes = []
        merged = apply_resolution(payload, text, context,
                                  enforce_legal_ids=self.mode != "mock")
        self.last_resolution_notes = list(self._scope_notes) + list(merged.notes)
        self._scope_notes = []
        result = self._validate(merged.payload, execution)
        return result, execution

    def describe(self) -> dict[str, Any]:
        info = describe_prompt()
        info.update({"mode": self.mode, "table_entries": len(self.table._entries)})  # noqa: SLF001
        if self.provider is not None:
            info["model"] = self.provider.config.model
        return info

    # ---------------------------------------------------------------- 两条来源

    def _from_mock(self, text: str,
                   context: TurnContext) -> tuple[dict[str, Any], ModelResponse | None]:
        entry = self.table.lookup(text)
        if entry is None:
            raise errors.AIError(
                errors.INTENT_UNPARSEABLE,
                "Mock 样例里没有这句话；D3 阶段只覆盖已登记场景。",
                {"mode": "mock"},
            )
        payload = copy.deepcopy(entry["intent"])
        payload.update({
            "request_id": context.request_id,
            "source": "mock",
            "prompt_version": PROMPT_VERSION,
            "model": None,
        })
        return payload, None

    def _from_qwen(self, text: str,
                   context: TurnContext) -> tuple[dict[str, Any], ModelResponse]:
        assert self.provider is not None  # 构造时已校验
        # 集成阶段修：此前只传 text，模型看不到培养方案、生效偏好、上一轮待澄清
        # 与后端下发的 pending_memory。真实模式下"确认那条早八偏好"因此无从指认，
        # 多轮局部修改也无从续接——mock 路径靠 apply_resolution 兜住了，真实路径没有。
        messages = build_messages(
            text, context=render_turn_context(context),
            curriculum=context.curriculum,
        )
        execution = self.provider.chat_json(
            messages, source="qwen", request_id=context.request_id,
        )
        try:
            raw = json.loads(extract_json_object(execution.content))
        except json.JSONDecodeError as exc:
            raise errors.AIError(
                errors.INVALID_JSON,
                "模型输出不是合法 JSON。",
                {"position": exc.pos, "reason": exc.msg},
            ) from exc
        if not isinstance(raw, dict):
            raise errors.AIError(errors.INVALID_JSON, "模型输出的顶层必须是对象。", {})
        payload = dict(raw)
        # 集成联调暴露的两类模型方言，必须在消解之前收敛：
        #   1) 模型照 v3 契约说话，operation 是 PREFERENCE_UPDATE 这类投影名；
        #   2) 没填的列表字段写成 null，消解层 `for item in ...` 会 TypeError 裸崩。
        # 真实运行才看得到：mock 样例一直是内部名 + 空列表。
        try:
            normalize_model_payload(payload)
        except ValueError as exc:
            raise errors.AIError(
                errors.AMBIGUOUS_INPUT,
                "模型把新增和取消混在同一句里，无法判定该执行哪一类，请拆开说。",
                {"reason": str(exc)[:160]},
            ) from exc
        # 真实模型的第二个方言：把「下学期想…」当成长期偏好。作用域只按用户原话定，
        # 不按模型自述定——mock 表是人工写死的意图样例，作用域即预期，不走这道闸门。
        self._scope_notes = self.apply_memory_scope(payload, text)
        operation = payload.get("operation")
        if operation is not None and operation not in {item.value for item in IntentOperation}:
            raise errors.AIError(
                errors.UNKNOWN_OPERATION, "模型给出了内部枚举之外的操作。",
                {"operation": str(operation)[:40]},
            )
        payload.update({
            "request_id": execution.request_id,
            "source": "qwen",
            "model": execution.model,
            "prompt_version": PROMPT_VERSION,
        })
        return payload, execution

    # ---------------------------------------------------------------- 校验

    def _validate(self, payload: dict[str, Any],
                  execution: ModelResponse | None) -> IntentResult:
        try:
            return IntentResult.model_validate(payload)
        except ValidationError as exc:
            fields = [".".join(str(part) for part in error["loc"]) for error in exc.errors()]
            raise errors.AIError(
                errors.SCHEMA_INVALID,
                "意图结构未通过校验，已拒绝返回半成品。",
                {"fields": fields[:8], "count": len(fields)},
            ) from exc


def parse_intent(text: str, context: TurnContext, *, mode: Literal["mock", "qwen"] = "mock",
                 provider: QwenProvider | None = None) -> IntentResult:
    """便捷函数：单次解析。批量场景请复用 `IntentParser` 实例。"""
    return IntentParser(mode=mode, provider=provider).parse(text, context)


__all__ = ["IntentParser", "MockTable", "parse_intent"]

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
from .intent_schema import PROMPT_VERSION, IntentOperation, IntentResult, IntentStatus
from .prompts import build_messages, describe as describe_prompt
from .provider import QwenProvider, ModelResponse, extract_json_object
from .resolution import apply as apply_resolution
from .turn_context import TurnContext

DEFAULT_TABLE = Path(__file__).with_name("fixtures") / "d03_intents.json"


class MockTable:
    """样例表：精确文本优先，其次按 match 关键词全部命中。"""

    def __init__(self, entries: list[dict[str, Any]]) -> None:
        self._entries = entries

    @classmethod
    def load(cls, path: Path | str = DEFAULT_TABLE) -> "MockTable":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(data["entries"])

    def lookup(self, text: str) -> dict[str, Any] | None:
        normalized = " ".join(text.split())
        for entry in self._entries:
            if " ".join(entry["text"].split()) == normalized:
                return entry
        best: dict[str, Any] | None = None
        for entry in self._entries:
            keys = entry.get("match") or []
            if keys and all(key in normalized for key in keys):
                if best is None or len(entry["text"]) > len(best["text"]):
                    best = entry
        # 同一句命中多条不同操作时视为歧义，宁可报错也不替用户选
        if best is not None:
            rivals = [e for e in self._entries
                      if (e.get("match") or []) and all(k in normalized for k in e["match"])
                      and e["intent"]["operation"] != best["intent"]["operation"]]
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
        self.table = table if table is not None else MockTable.load()

    # ---------------------------------------------------------------- 公共入口

    def parse(self, text: str, context: TurnContext) -> IntentResult:
        if not text or not text.strip():
            raise errors.AIError(errors.INTENT_UNPARSEABLE, "输入为空。", {})
        if self.mode == "mock":
            payload, execution = self._from_mock(text, context)
        else:
            payload, execution = self._from_qwen(text, context)
        merged = apply_resolution(payload, text, context)
        result = self._validate(merged.payload, execution)
        return result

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
        messages = build_messages(text)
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

"""PathPilot 单次模型调用的数据结构与边界校验。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from math import isfinite
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from referencing import Registry
from referencing.exceptions import Unresolvable

from ai import errors


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    arguments: dict[str, Any]

    def as_message_item(self) -> dict[str, Any]:
        return {
            "id": self.call_id,
            "type": "function",
            "function": {"name": self.name, "arguments": json.dumps(self.arguments, ensure_ascii=False)},
        }


@dataclass(frozen=True)
class AgentModelResponse:
    content: str | None
    tool_calls: tuple[ToolCall, ...]
    request_id: str
    model: str
    provider_response_id: str | None
    usage: dict[str, int] | None
    latency_ms: float
    source: str = "qwen"

    def as_assistant_message(self) -> dict[str, Any]:
        message = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            message["tool_calls"] = [call.as_message_item() for call in self.tool_calls]
        return message


def tool_validators(tools: list[dict[str, Any]]) -> dict[str, Draft202012Validator]:
    validators = {}
    for tool in tools:
        try:
            function = tool["function"]
            name = function["name"]
            schema = function["parameters"]
            description = function["description"]
            if (tool["type"] != "function" or not isinstance(name, str)
                    or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) or name in validators
                    or not isinstance(description, str) or not description.strip()
                    or not isinstance(schema, dict) or schema.get("type") != "object"):
                raise ValueError
            Draft202012Validator.check_schema(schema)
        except (KeyError, TypeError, ValueError, SchemaError):
            raise errors.AIError(errors.SCHEMA_INVALID, "Runtime 提供的工具定义无效") from None
        validators[name] = Draft202012Validator(
            schema, registry=Registry(), format_checker=Draft202012Validator.FORMAT_CHECKER,
        )
    return validators


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("duplicate key")
        result[name] = value
    return result


def _reject_constant(value: str) -> None:
    raise ValueError("non-finite JSON number")


def _finite_number(value: str) -> float:
    number = float(value)
    if not isfinite(number):
        raise ValueError("non-finite JSON number")
    return number


def parse_agent_message(
    message: dict[str, Any], finish_reason: str | None,
    validators: dict[str, Draft202012Validator], evidence_ids: frozenset[str],
) -> tuple[str | None, tuple[ToolCall, ...]]:
    if finish_reason not in ("stop", "tool_calls"):
        raise errors.AIError(errors.INVALID_JSON, "模型响应未正常结束")
    content = message.get("content")
    if message.get("role") != "assistant" or (content is not None and not isinstance(content, str)):
        raise errors.AIError(errors.INVALID_JSON, "模型消息格式错误")
    calls = message.get("tool_calls", [])
    if calls is None:
        calls = []
    if not isinstance(calls, list) or bool(calls) != (finish_reason == "tool_calls"):
        raise errors.AIError(errors.INVALID_JSON, "工具调用列表与模型结束状态不一致")

    parsed = []
    seen = set()
    for call in calls:
        try:
            call_id = call["id"]
            function = call["function"]
            name = function["name"]
            raw_arguments = function["arguments"]
            if (call["type"] != "function" or not isinstance(call_id, str) or not call_id.strip()
                    or call_id in seen or not isinstance(raw_arguments, str)):
                raise ValueError
            validator = validators[name]
            arguments = json.loads(raw_arguments, object_pairs_hook=_unique_object,
                                   parse_constant=_reject_constant, parse_float=_finite_number)
            if not validator.is_valid(arguments):
                raise ValueError
        except (KeyError, TypeError, ValueError, RecursionError, Unresolvable):
            raise errors.AIError(errors.SCHEMA_INVALID, "模型工具请求未通过注册表或参数校验") from None
        seen.add(call_id)
        parsed.append(ToolCall(call_id, name, arguments))

    if parsed:
        return content, tuple(parsed)
    if not content or not content.strip():
        raise errors.AIError(errors.EMPTY_RESPONSE, "模型响应正文为空")
    markers = re.findall(r"\[\[([^\[\]\r\n]*)\]\]", content)
    remaining = re.sub(r"\[\[[^\[\]\r\n]*\]\]", "", content)
    if "[[" in remaining or "]]" in remaining or set(markers) - evidence_ids:
        raise errors.AIError(errors.SCHEMA_INVALID, "回答引用了无效或非本轮证据")
    return content.strip(), ()

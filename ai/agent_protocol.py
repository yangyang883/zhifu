"""PathPilot 单次模型调用的数据结构与边界校验。"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from math import isfinite
from typing import Any
from uuid import uuid4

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


#: 真实 qwen-plus 偶发把工具请求写成正文（`recommend_courses({"goal":"就业"})`），
#: 甚至写成 Python 关键字形式（`recommend_courses(goal="就业", queries=[...])`）。
#: 这种文本既不是回答、也不该被当作回答展示，所以按"结构化工具请求"回收。
_TEXTUAL_CALL = re.compile(r"\s*([A-Za-z0-9_-]{1,64})\s*\((.*)\)\s*", re.S)


def _kwargs_arguments(source: str) -> dict[str, Any] | None:
    """安全解析 `key=字面量, key=字面量`。

    只逐项 `ast.literal_eval` 关键字的值，不构造、不执行任何调用；
    位置参数、`**kwargs`、函数调用等一律判为"不是工具请求"。
    """
    try:
        # 关键字列表本身不是表达式：包一层占位调用再取它的 keyword 部分。
        node = ast.parse("placeholder(" + source + ")", mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    call = node.body
    if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name)
            or call.func.id != "placeholder" or call.args):
        return None
    result: dict[str, Any] = {}
    for keyword in call.keywords:
        if keyword.arg is None or keyword.arg in result:
            return None
        try:
            result[keyword.arg] = ast.literal_eval(keyword.value)
        except (ValueError, TypeError, SyntaxError, RecursionError, MemoryError):
            return None
    return result or None


def _recover_textual(content: str, validators: dict[str, Draft202012Validator]) -> ToolCall | None:
    """把写成正文的工具请求还原成结构化调用。

    只有在"整体就是一次调用、工具已注册、参数通过同一套 schema"时才回收；
    其它情况一律按协议错误处理——宁可整轮失败，也不把 `recommend_courses({...})`
    当成回答念给用户。回收出的 `call_id` 由服务端生成，模型无法伪造相关性。
    """
    text = content.strip()
    if not text or len(text) > 2000:
        return None
    arguments: Any = None
    match = _TEXTUAL_CALL.fullmatch(text)
    if match:
        name, raw = match.group(1), match.group(2).strip()
    elif text.startswith("{") and text.endswith("}"):
        try:
            data = json.loads(text, object_pairs_hook=_unique_object, parse_constant=_reject_constant,
                              parse_float=_finite_number)
        except (ValueError, RecursionError):
            return None
        if not isinstance(data, dict):
            return None
        name = data.get("name")
        arguments = data.get("arguments", data.get("args"))
        if not isinstance(name, str) or not isinstance(arguments, dict):
            return None
        raw = None
    else:
        return None
    if raw is not None:
        if raw.startswith("{"):
            try:
                arguments = json.loads(raw, object_pairs_hook=_unique_object,
                                       parse_constant=_reject_constant, parse_float=_finite_number)
            except (ValueError, RecursionError):
                # 参数不是 JSON 对象：这更像一句普通带括号的话，交给正常回答路径处理。
                return None
        else:
            arguments = _kwargs_arguments(raw)
            if arguments is None:
                return None
        if not isinstance(arguments, dict):
            return None
    if name == "propose_action":
        raise errors.AIError(errors.SCHEMA_INVALID, "业务动作须使用结构化工具协议")
    validator = validators.get(name)
    if validator is None:
        raise errors.AIError(errors.SCHEMA_INVALID, "模型把未注册的工具请求写成了正文")
    if not validator.is_valid(arguments):
        raise errors.AIError(errors.SCHEMA_INVALID, "模型把工具请求写成了正文，且参数不符合工具 schema")
    return ToolCall("textual-" + uuid4().hex[:12], name, arguments)


def _normalize_markers(content: str, evidence_ids: frozenset[str]) -> str:
    """把 `[[3]]` 这类简写还原成本轮的真实证据 ID（`request:3`）。

    模型经常把 ID 的 `request_id:` 前缀省掉。这里的做法**不是**放宽白名单：
    数字必须对应本轮真实签发过的 ID，且后缀唯一时才映射；有歧义或无对应就报错。
    还原后的正文才能被 Runtime 的引用校验按同一集合核对。
    """
    markers = re.findall(r"\[\[([^\[\]\r\n]*)\]\]", content)
    if not markers:
        return content
    alias: dict[str, str] = {}
    for evidence_id in evidence_ids:
        head, _, tail = evidence_id.rpartition(":")
        if head and tail and tail not in alias:
            alias[tail] = evidence_id
        else:
            alias[tail or evidence_id] = ""  # 后缀重复：置空表示不可简写
    resolved = []
    for marker in markers:
        if marker in evidence_ids:
            resolved.append(marker)
            continue
        mapped = alias.get(marker, "")
        if not mapped:
            raise errors.AIError(errors.SCHEMA_INVALID, "回答引用了无效或非本轮证据")
        resolved.append(mapped)
    result = content
    for marker, full in zip(markers, resolved):
        result = result.replace(f"[[{marker}]]", f"[[{full}]]", 1)
    return result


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
    if content and content.strip():
        recovered = _recover_textual(content, validators)
        if recovered is not None:
            return None, (recovered,)
    if not content or not content.strip():
        raise errors.AIError(errors.EMPTY_RESPONSE, "模型响应正文为空")
    markers = re.findall(r"\[\[([^\[\]\r\n]*)\]\]", content)
    if markers:
        content = _normalize_markers(content, evidence_ids)
        markers = re.findall(r"\[\[([^\[\]\r\n]*)\]\]", content)
    remaining = re.sub(r"\[\[[^\[\]\r\n]*\]\]", "", content)
    if "[[" in remaining or "]]" in remaining or set(markers) - evidence_ids:
        raise errors.AIError(errors.SCHEMA_INVALID, "回答引用了无效或非本轮证据")
    return content.strip(), ()

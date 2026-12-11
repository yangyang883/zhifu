"""Native Qwen boundary tests with captured Chat Completions requests."""

import json

import httpx
import pytest

from ai import errors
from ai.provider import ProviderConfig, QwenProvider


TOOLS = [{
    "type": "function",
    "function": {
        "name": "lookup",
        "description": "Lookup a server-authorized course by code.",
        "parameters": {
            "type": "object", "properties": {"code": {"enum": ["CMP330", "MAT100"]}},
            "required": ["code"], "additionalProperties": False,
        },
    },
}]
START = [{"role": "system", "content": "Follow the tool evidence."}, {"role": "user", "content": "Compare courses."}]


def native_call(arguments='{"code":"CMP330"}', name="lookup", call_id="call-1"):
    return {"type": "function", "id": call_id, "function": {"name": name, "arguments": arguments}}


def completion(finish, **message):
    return httpx.Response(200, json={
        "id": "completion-1", "model": "qwen-response-model",
        "usage": {"total_tokens": 12, "completion_tokens": 2},
        "choices": [{"finish_reason": finish, "message": {"role": "assistant", **message}}],
    })


def provider_with(handler):
    provider = QwenProvider(ProviderConfig("http://mock", "qwen-test", "unformatted-secret"))
    provider.close()
    provider._client = httpx.Client(transport=httpx.MockTransport(handler))
    return provider


def test_native_parallel_call_and_tool_result_round_trip(caplog):
    requests = []

    def handle(request):
        requests.append(json.loads(request.content))
        if len(requests) == 1:
            return completion("tool_calls", content=None, tool_calls=[
                native_call(), native_call('{"code":"MAT100"}', call_id="call-2"),
            ])
        return completion("stop", content="课程记录 [[e1]]。")

    caplog.set_level("INFO", logger="ai.provider")
    with provider_with(handle) as provider:
        start = provider.chat_tools(START, tools=TOOLS)
        history = START + [start.as_assistant_message()] + [
            {"role": "tool", "tool_call_id": call.call_id, "content": '{"evidence_id":"e1","credits":4}'}
            for call in start.tool_calls
        ]
        end = provider.chat_tools(history, tools=TOOLS, evidence_ids=frozenset({"e1"}))
    assert requests[0]["messages"][1:] == START[1:]
    assert requests[0]["messages"][0]["content"].startswith(START[0]["content"])
    # D08 方案 a：引用规则按本轮证据集合条件化，空集走"禁止任何标记"分支。
    assert "本轮没有任何可引用的证据 ID" in requests[0]["messages"][0]["content"]
    assert "不得出现 [[...]]" in requests[0]["messages"][0]["content"]
    assert requests[0]["tool_choice"] == "auto"
    assert requests[0]["tools"] == requests[1]["tools"] == TOOLS
    assert "response_format" not in requests[0]
    assert requests[1]["messages"][1:] == history[1:]
    assert '["e1"]' in requests[1]["messages"][0]["content"]
    assert history[0] == START[0]
    assert start.content is None
    assert start.tool_calls[0].arguments == {"code": "CMP330"}
    assert end.content == "课程记录 [[e1]]。" and end.tool_calls == ()
    assert end.source == "qwen" and end.model == "qwen-response-model"
    assert end.provider_response_id == "completion-1" and end.usage["total_tokens"] == 12
    assert "['lookup', 'lookup']" in caplog.text and caplog.text.count("calls=1") == 2
    assert "CMP330" not in caplog.text and "unformatted-secret" not in caplog.text


@pytest.mark.parametrize("calls", [
    [native_call(name="unregistered")],
    [native_call('{"code":"forged-ID"}')],
    [native_call('{"code":"CMP330","extra":"value"}')],
    [native_call('{"code":"CMP330","code":"MAT100"}')],
    [native_call('{"code":NaN}')],
    [native_call("[]")],
    [native_call(), native_call()],
])
def test_reject_invalid_tool_request(calls):
    with provider_with(lambda _: completion("tool_calls", tool_calls=calls)) as provider:
        with pytest.raises(errors.AIError) as exc:
            provider.chat_tools(START, tools=TOOLS)
    assert exc.value.code == errors.SCHEMA_INVALID
    assert exc.value.detail["usage"]["total_tokens"] == 12


@pytest.mark.parametrize(("status", "code"), [(502, errors.HTTP_ERROR), (504, errors.HTTP_ERROR),
                                              (None, errors.REQUEST_TIMEOUT)])
def test_native_http_errors_preserve_status_and_redact(status, code):
    def handle(request):
        if status is None:
            raise httpx.ReadTimeout("unformatted-secret", request=request)
        return httpx.Response(status, text="unformatted-secret")

    with provider_with(handle) as provider, pytest.raises(errors.AIError) as exc:
        provider.chat_tools(START, tools=TOOLS)
    assert exc.value.code == code and exc.value.retryable
    assert exc.value.detail.get("status_code") == status
    assert "unformatted-secret" not in str(exc.value.public_dict())


@pytest.mark.parametrize("content", ["证据 [[fake]]", "证据 [[e1", "证据 [[e1, e2]]"])
def test_final_answer_rejects_untrusted_evidence(content):
    with provider_with(lambda _: completion("stop", content=content)) as provider:
        with pytest.raises(errors.AIError) as exc:
            provider.chat_tools(START, tools=[], evidence_ids=frozenset({"e1"}))
    assert exc.value.code == errors.SCHEMA_INVALID


def test_direct_answer_and_truncation():
    with provider_with(lambda _: completion("stop", content="一般知识。")) as provider:
        assert provider.chat_tools(START, tools=TOOLS).content == "一般知识。"
    with provider_with(lambda _: completion("length", content="片段")) as provider:
        with pytest.raises(errors.AIError) as exc:
            provider.chat_tools(START, tools=TOOLS)
    assert exc.value.code == errors.INVALID_JSON

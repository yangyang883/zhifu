"""D1 Qwen Provider 抽取验收测试（组员1）。

来源：AlgoVerse `backend/tests/test_provider.py` 的离线预案思路，改为 PathPilot 包路径。
全部使用 `httpx.MockTransport`，不发起任何真实网络请求，也不读取真实密钥。
"""

from __future__ import annotations

import json

import httpx
import pytest

from ai import errors
from ai.provider import (
    ENV_API_KEY,
    ENV_BASE_URL,
    ENV_MODEL,
    ProviderConfig,
    QwenProvider,
    extract_json_object,
    mask_secret,
)


def _response(status: int, text: str) -> httpx.Response:
    return httpx.Response(
        status,
        text=text,
        request=httpx.Request("POST", "http://test/chat/completions"),
    )


def _ok_body(content: str = '{"ok":true}') -> str:
    return json.dumps(
        {"choices": [{"message": {"content": content}}], "usage": {"total_tokens": 12}}
    )


def _provider(handler) -> QwenProvider:
    cfg = ProviderConfig.from_values(
        "http://test", "qwen-test", "sk-SECRET123456", timeout=1.0
    )
    provider = QwenProvider(cfg)
    provider._client = httpx.Client(transport=httpx.MockTransport(handler), timeout=1.0)
    return provider


def test_successful_call_returns_content_and_metadata():
    provider = _provider(lambda request: _response(200, _ok_body('{"intent":"ok"}')))
    result = provider.chat_json([{"role": "user", "content": "hi"}])

    assert result.content == '{"intent":"ok"}'
    assert result.source == "qwen"
    assert result.model == "qwen-test"
    assert result.request_id
    assert result.usage == {"total_tokens": 12}
    # 脱敏：原始片段里不得出现明文 Key
    assert "SECRET" not in result.raw_snippet


def test_timeout_raises_retryable_error():
    def handler(request):
        raise httpx.TimeoutException("boom", request=request)

    with pytest.raises(errors.AIError) as exc:
        _provider(handler).chat_json([{"role": "user", "content": "hi"}])
    assert exc.value.code == errors.REQUEST_TIMEOUT
    assert exc.value.retryable is True


def test_non_2xx_is_masked_and_classified():
    provider = _provider(
        lambda request: _response(401, '{"error":"bad key sk-abcdef123456"}')
    )
    with pytest.raises(errors.AIError) as exc:
        provider.chat_json([{"role": "user", "content": "hi"}])

    assert exc.value.code == errors.HTTP_ERROR
    assert exc.value.retryable is False
    assert "abcdef123456" not in str(exc.value.detail)


def test_invalid_json_body_raises_invalid_json():
    provider = _provider(lambda request: _response(200, "<html>oops</html>"))
    with pytest.raises(errors.AIError) as exc:
        provider.chat_json([{"role": "user", "content": "hi"}])
    assert exc.value.code == errors.INVALID_JSON


def test_empty_content_raises_empty_response():
    provider = _provider(lambda request: _response(200, _ok_body("   ")))
    with pytest.raises(errors.AIError) as exc:
        provider.chat_json([{"role": "user", "content": "hi"}])
    assert exc.value.code == errors.EMPTY_RESPONSE


def test_missing_credential_is_detected_before_network(monkeypatch):
    """D1 判据：没有真实密钥时必须在发请求前失败，而不是静默走网络。"""
    for name in (ENV_BASE_URL, ENV_MODEL, ENV_API_KEY):
        monkeypatch.delenv(name, raising=False)

    provider = QwenProvider(ProviderConfig.from_values("", "", None))
    with pytest.raises(errors.AIError) as exc:
        provider.chat_json([{"role": "user", "content": "hi"}])
    assert exc.value.code == errors.NO_CREDENTIAL
    assert set(exc.value.detail["missing"]) == {ENV_BASE_URL, ENV_MODEL, ENV_API_KEY}


def test_mock_source_needs_mock_fn_and_is_labelled_mock():
    provider = _provider(lambda request: _response(200, _ok_body()))
    with pytest.raises(errors.AIError):
        provider.chat_json([{"role": "user", "content": "hi"}], source="mock")

    result = provider.chat_json(
        [{"role": "user", "content": "hi"}],
        source="mock",
        mock_fn=lambda messages: '{"intent":"mock"}',
    )
    assert result.source == "mock"
    assert result.model == "offline-mock-v1"
    assert result.latency_ms == 0.0


def test_mask_secret_covers_bearer_and_sk_forms():
    text = 'Authorization: Bearer abcdef123456 api_key="sk-xyz987654321"'
    masked = mask_secret(text)
    assert "abcdef123456" not in masked
    assert "xyz987654321" not in masked


def test_extract_json_object_strips_fence_and_keeps_trailing_text():
    fenced = '```json\n{"intent_type": "CREATE_PLAN"}\n```'
    assert extract_json_object(fenced) == '{"intent_type": "CREATE_PLAN"}'

    with_text = '说明：{"a": 1} 以上是结果'
    assert extract_json_object(with_text) == '{"a": 1}'

    with pytest.raises(errors.AIError):
        extract_json_object("没有 JSON")

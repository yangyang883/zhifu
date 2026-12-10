"""账户/端点诊断：错误里必须带"可比对但不泄密"的配置指纹。

组员3 的环境报 `Arrearage`、本机可用，代码侧只能靠这份指纹判断"是不是同一把 Key、
是不是同一个端点"。测试钉两件事：指纹可复现、任何输出里都不出现密钥原文。
"""

import hashlib

import pytest

from ai import errors
from ai.provider import ProviderConfig, QwenProvider

KEY = "sk-abcdefghijklmnopqrstuvwxyz0123456789"


class _Response:
    status_code = 400
    text = '{"error":{"code":"Arrearage","message":"Access denied"}}'

    def json(self):
        return {"error": {"code": "Arrearage", "message": "Access denied"}}


class _Client:
    def post(self, *args, **kwargs):
        return _Response()


def test_descriptor_is_stable_and_contains_no_secret():
    cfg = ProviderConfig("https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus", KEY)
    descriptor = cfg.descriptor()
    assert descriptor["key_fingerprint"] == hashlib.sha256(KEY.encode()).hexdigest()[:12]
    assert descriptor["endpoint_shape_ok"] is True
    assert descriptor["endpoint_host"] == "dashscope.aliyuncs.com"
    assert KEY not in str(descriptor)
    # 没有 Key 时明确给出 None，而不是空字符串冒充"有指纹"。
    assert ProviderConfig("https://example/v1", "qwen-plus").descriptor()["key_fingerprint"] is None


def test_arrearage_error_carries_comparable_config_without_key():
    cfg = ProviderConfig("https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus", KEY)
    provider = QwenProvider(cfg)
    provider._client = _Client()
    with pytest.raises(errors.AIError) as caught:
        provider.chat_json([{"role": "user", "content": "只回复 OK"}], request_id="d10-diag")
    exc = caught.value
    assert exc.code == errors.ACCOUNT_UNAVAILABLE
    assert exc.detail["provider"]["key_fingerprint"] == hashlib.sha256(KEY.encode()).hexdigest()[:12]
    assert exc.detail["provider"]["model"] == "qwen-plus"
    assert KEY not in str(exc.detail)
    assert KEY not in exc.message


def test_endpoint_shape_flag_catches_missing_compatible_mode():
    cfg = ProviderConfig("https://dashscope.aliyuncs.com/api/v1", "qwen-plus", KEY)
    assert cfg.descriptor()["endpoint_shape_ok"] is False

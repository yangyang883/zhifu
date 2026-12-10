"""D09 决策 7：环境自检只输出指纹，不输出密钥；Arrearage 能被明确归类。

组员3 的集成环境报 `Arrearage`，本机可用。差异只能靠两边各自跑同一份自检、
再比对指纹来定位，因此这份脚本自身的"不泄密"与"分类正确"必须被测试锁住。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "scripts" / "member1" / "qwen_env_doctor.py"
SPEC = importlib.util.spec_from_file_location("qwen_env_doctor", PATH)
doctor = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(doctor)

from ai.provider import ProviderConfig  # noqa: E402

FAKE_KEY = "sk-0123456789abcdef0123456789abcdef"


def test_fingerprint_never_contains_key_material():
    payload = json.dumps(doctor.fingerprint(FAKE_KEY), ensure_ascii=False)
    assert FAKE_KEY not in payload
    assert "0123456789abcdef" not in payload
    assert doctor.fingerprint(FAKE_KEY)["sha256_12"]
    assert doctor.fingerprint(FAKE_KEY)["length"] == len(FAKE_KEY)


def test_missing_key_is_reported_not_faked():
    described = doctor.describe_config(ProviderConfig("https://x/compatible-mode/v1", "qwen-plus", None))
    assert described["api_key"]["present"] is False
    assert any("QWEN_API_KEY" in item for item in doctor.offline_problems(described))


def test_endpoint_shape_is_checked():
    good = doctor.describe_config(ProviderConfig("https://x/compatible-mode/v1", "qwen-plus", FAKE_KEY))
    bad = doctor.describe_config(ProviderConfig("https://x/v1", "qwen-plus", FAKE_KEY))
    assert good["endpoint_shape_ok"] is True
    assert bad["endpoint_shape_ok"] is False
    assert any("compatible-mode" in item for item in doctor.offline_problems(bad))


def test_arrearage_is_classified_as_account_issue():
    kind, advice = doctor.classify(400, '{"error":{"code":"Arrearage","message":"Access denied"}}', None)
    assert kind == "ARREARAGE"
    assert "账户" in advice and "代码" in advice


def test_other_failures_are_not_misclassified_as_arrearage():
    assert doctor.classify(401, '{"error":"invalid api key"}', None)[0] == "BAD_KEY"
    assert doctor.classify(403, "forbidden", None)[0] == "FORBIDDEN"
    assert doctor.classify(404, "model not found", None)[0] == "BAD_MODEL_OR_ENDPOINT"
    assert doctor.classify(429, "rate limit", None)[0] == "RATE_LIMIT"
    assert doctor.classify(200, "{}", None)[0] == "OK"
    assert doctor.classify(None, "", "ConnectTimeout")[0] == "NETWORK"


def test_peer_compare_uses_fingerprints_only():
    mine = doctor.describe_config(ProviderConfig("https://x/compatible-mode/v1", "qwen-plus", FAKE_KEY))
    peer = {"config": {"api_key": {"sha256_12": "different"}, "base_url": "https://x/compatible-mode/v1",
                       "model": "qwen-max"},
            "live": {"class": "ARREARAGE", "advice": "账户欠费"}}
    notes = doctor.compare(mine, peer)
    text = " ".join(notes)
    assert "不是同一把 Key" in text
    assert "model" in text
    assert "ARREARAGE" in text
    assert FAKE_KEY not in text

"""P0-FINAL-04: model-call gating, stage diagnostics, error classification and
user-facing prose hygiene. All checks are offline; no Qwen, no network, no product data.
"""
import json
import logging

import pytest

from ai import errors
from ai.provider import ProviderConfig, QwenProvider, completion_counter, model_stage
from backend.app import native_runtime as nr
from backend.app.academic_agent import AcademicAgent
from backend.app.academic_memory import may_hold_self_report
from backend.app.error_mapping import DIAGNOSIS, public_failure


# ---- no self-report signal -> no extraction model call ----

@pytest.mark.parametrize("message", [
    "想问一下，算法岗和工程岗在能力准备上的侧重点差在哪？简单说说就行，不用给我列课。",
    "信息管理这个专业里带『数据』字样的课程有哪些？把代码和学分一并列出。",
    "毕业审核里对实践教学这块是怎么卡的？依据哪份文件？",
    "照这些记录核一下学分进度，毕业要求的缺口能算到什么程度？",
    "比较一下这两门课",
    "顺带查一下『管理信息系统』有没有列出先修课，再帮我挑两门跟数据分析沾边的选修。",
])
def test_no_statement_skips_extraction(message):
    assert may_hold_self_report(message) is False


@pytest.mark.parametrize("message", [
    "改做博物馆数据策展",
    "我长期偏好每学期 16 学分",
    "我每天只有两个小时学习时间",
    "我数学和代码勉强跟上",
    "以后想做法律AI产品，目前在自学Python，但线性代数有点吃力。",
    "周末比较有整块时间学东西",
    "请记住我的职业目标是智能体应用开发",
    "把我的目标删掉",
    "我平时更喜欢折腾文本和语言类的项目，这类兴趣往哪条路线靠更合适？",
    "我读人工智能专业，想往多模态方向走，帮我挑三门跟这个方向最搭的本专业选修课。",
])
def test_statement_keeps_extraction(message):
    assert may_hold_self_report(message) is True


def test_hypothetical_scope_does_not_force_extraction():
    assert may_hold_self_report("假设我下学期只选 12 学分，会怎样？") is False


# ---- per-stage model call accounting ----

def test_completion_counter_records_stage_and_io_tokens(monkeypatch):
    provider = QwenProvider.__new__(QwenProvider)
    provider.config = ProviderConfig("http://unused", "fixture", "fake")
    counts = []
    token = completion_counter.set(counts)
    stage_token = model_stage.set("answer_review")
    try:
        # Exercise the accounting branch of _completion without a network call.
        import ai.provider as provider_module
        captured = {}

        class FakeResponse:
            status_code = 200
            text = "{}"

            def json(self):
                return {"usage": {"prompt_tokens": 900, "completion_tokens": 25,
                                  "total_tokens": 925},
                        "choices": [{"message": {"content": "ok"}}]}

        def fake_post(url, json=None, headers=None, **options):
            captured["body"] = json
            return FakeResponse()
        client = type("C", (), {"post": staticmethod(fake_post)})()
        monkeypatch.setattr(provider, "_client", client, raising=False)
        payload, message, latency = provider._completion({"messages": [{"role": "user", "content": "x"}]},
                                                         stage="answer_review")
        assert message["content"] == "ok"
    finally:
        model_stage.reset(stage_token)
        completion_counter.reset(token)
    assert len(counts) == 1
    row = counts[0]
    assert row["stage"] == "answer_review"
    assert row["prompt_tokens"] == 900 and row["completion_tokens"] == 25
    assert row["tokens"] == 925 and row["kind"] == "json"


def test_model_stage_defaults_to_context_or_kind(monkeypatch):
    provider = QwenProvider.__new__(QwenProvider)
    provider.config = ProviderConfig("http://unused", "fixture", "fake")
    counts = []
    token = completion_counter.set(counts)
    stage_token = model_stage.set("task_decision")
    try:
        class FakeResponse:
            status_code = 200
            text = "{}"
            def json(self):
                return {"usage": {"total_tokens": 10},
                        "choices": [{"message": {"content": "ok"}}]}
        client = type("C", (), {"post": staticmethod(
            lambda url, json=None, headers=None, **options: FakeResponse())})()
        monkeypatch.setattr(provider, "_client", client, raising=False)
        provider._completion({"messages": [], "tools": []})
    finally:
        model_stage.reset(stage_token)
        completion_counter.reset(token)
    assert counts[0]["stage"] == "task_decision"
    assert counts[0]["kind"] == "tools"


# ---- distinguishable internal diagnostics, natural short user text ----

def test_timeout_causes_are_distinguishable_internally():
    assert DIAGNOSIS[errors.TURN_BUDGET] == "turn_budget_exhausted"
    assert DIAGNOSIS[errors.REQUEST_TIMEOUT] == "upstream_request_timeout"
    assert DIAGNOSIS[errors.SCHEMA_INVALID] == "schema_validation_failed"
    assert DIAGNOSIS[errors.INVALID_JSON] == "json_parse_failed"
    assert DIAGNOSIS[errors.EMPTY_RESPONSE] == "empty_model_content"
    assert DIAGNOSIS[errors.PARSE_FAILED] == "local_protocol_parse_failed"
    assert DIAGNOSIS[errors.HTTP_ERROR] == "upstream_connection"
    assert DIAGNOSIS[errors.ACCOUNT_UNAVAILABLE] == "upstream_account"


@pytest.mark.parametrize("code", [errors.TURN_BUDGET, errors.REQUEST_TIMEOUT,
                                  errors.INVALID_JSON, errors.SCHEMA_INVALID,
                                  errors.EMPTY_RESPONSE, errors.PARSE_FAILED,
                                  errors.HTTP_ERROR, errors.ACCOUNT_UNAVAILABLE])
def test_public_failure_is_short_and_tells_whether_to_retry(code, caplog):
    with caplog.at_level(logging.INFO):
        status, response = public_failure(code, "rid-fixed", {"stage": "synthesis"})
    assert status in (502, 503, 504)
    assert response.source == "system" and response.status == "error"
    assert len(response.message) <= 30
    assert any(word in response.message for word in ("重试", "管理员", "稍后", "再试一次"))
    assert "public_failure" in caplog.text and DIAGNOSIS[code] in caplog.text
    assert "synthesis" in caplog.text


def test_budget_and_upstream_timeout_share_public_code_but_not_diagnosis(caplog):
    with caplog.at_level(logging.INFO):
        a, ra = public_failure(errors.TURN_BUDGET, "rid-a")
    caplog.clear()
    with caplog.at_level(logging.INFO):
        b, rb = public_failure(errors.REQUEST_TIMEOUT, "rid-b")
    assert a == b == 504 and ra.error.code == rb.error.code
    assert ra.message != rb.message


# ---- evidence de-duplication in the answer reviewer ----

class _RecordingProvider:
    def __init__(self):
        self.calls = []

    @property
    def config(self):
        return type("C", (), {"model": "fixture"})()

    def chat_json(self, messages, **kwargs):
        self.calls.append(messages)
        return type("R", (), {"content": '{"keep":[0]}'})()


def _context():
    return type("C", (), {"request_id": "rid-x", "effective_state": [], "recent_turns": []})()


def test_review_receives_one_copy_of_each_evidence_row():
    provider = _RecordingProvider()
    agent = AcademicAgent(None, provider, None)
    row = {"tool": "search_rules", "status": "ok", "data": {"matches": [{"description": "28 学分"}]}}
    agent.review("实践教学要求 28 学分。", [row, dict(row)], "实践教学怎么要求的？",
                 _context(), deadline=__import__("time").monotonic() + 30)
    sent = json.loads(provider.calls[0][1]["content"])
    assert len(sent["evidence"]) == 1
    assert sent["evidence"][0]["tool"] == "search_rules"


def test_review_keeps_distinct_evidence_rows():
    provider = _RecordingProvider()
    agent = AcademicAgent(None, provider, None)
    rows = [{"tool": "search_rules", "status": "ok", "data": {"matches": [{"description": "28 学分"}]}},
            {"tool": "search_policies", "status": "ok", "data": {"matches": []}}]
    agent.review("实践教学要求 28 学分。", rows, "实践教学怎么要求的？",
                 _context(), deadline=__import__("time").monotonic() + 30)
    sent = json.loads(provider.calls[0][1]["content"])
    assert [r["tool"] for r in sent["evidence"]] == ["search_rules", "search_policies"]


def test_review_limits_history_but_keeps_latest():
    provider = _RecordingProvider()
    agent = AcademicAgent(None, provider, None)
    history = [{"role": "user", "text": f"第{i}句"} for i in range(7)]
    agent.review("回答。", [], "现在呢？", _context(),
                 deadline=__import__("time").monotonic() + 30, history=history)
    sent = json.loads(provider.calls[0][1]["content"])
    assert sent["prior_user_messages"] == ["第3句", "第4句", "第5句", "第6句"]


# ---- user-visible prose hygiene ----

def test_internal_field_narration_removed_facts_kept():
    text = ("我目前没有掌握你任何背景信息。\n"
            "系统中 active_constraints、saved_personal_profile 和 effective_confirmed_preferences 均为空。\n"
            "BDT209 数据结构与算法分析是 4 学分，属于专业课程 [1]。\n"
            "课程目录不能证明没有先修限制。")
    cleaned = nr.strip_internal_meta(text)
    assert "active_constraints" not in cleaned and "saved_personal_profile" not in cleaned
    assert "BDT209 数据结构与算法分析是 4 学分" in cleaned
    assert "课程目录不能证明没有先修限制" in cleaned


def test_internal_field_list_removed_line_by_line():
    text = ("系统中：\n- `saved_personal_profile` 为空（你没保存过任何个人画像）\n"
            "- `student_records` 缺失（没录入过已修课程）\n我没覆盖你的真实目标。")
    cleaned = nr.strip_internal_meta(text)
    assert "saved_personal_profile" not in cleaned and "student_records" not in cleaned
    assert "我没覆盖你的真实目标" in cleaned


def test_general_advice_without_identifiers_untouched():
    text = "算法岗更强调问题建模，工程岗更侧重系统实现。\n两者都需要编程基础。"
    assert nr.strip_internal_meta(text) == text

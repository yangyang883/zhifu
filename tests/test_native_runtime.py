import json
import logging

from fastapi.testclient import TestClient

from ai.agent_protocol import AgentModelResponse, ToolCall
from ai.provider import ModelResponse, ProviderConfig, QwenProvider
from backend.app.business_http import app, initialize_dev


def test_native_batches_bind_call_ids_and_return_partial_after_timeout(tmp_path, monkeypatch, caplog):
    from ai import errors

    path = tmp_path / "runtime.sqlite"
    initialize_dev(path, phase2=True)
    for suffix, value in {"DEV_DB": str(path), "DEV_TOKEN": "x" * 32,
                          "IDENTITY_MODE": "isolated-dev", "AI_MODE": "qwen",
                          "AGENT_PROTOCOL": "native"}.items():
        monkeypatch.setenv("PATHPILOT_" + suffix, value)
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "fixture", "fake"))
    caplog.set_level(logging.INFO)
    stages = iter(("batch", "then_timeout"))

    def model(self, messages, *, tools, evidence_ids, request_id, **kwargs):
        if next(stages) == "batch":
            assert "search_courses" in {tool["function"]["name"] for tool in tools}
            calls = (
                ToolCall("a", "search_courses", {"queries": ["数据库"]}),
                ToolCall("b", "search_courses", {"queries": ["数据库"]}),
                ToolCall("c", "student_records", {"student_id": "untrusted"}),
            )
            return AgentModelResponse(None, calls, request_id, "fixture", None, None, 1)
        replies = [m for m in messages if m["role"] == "tool"]
        assert [m["tool_call_id"] for m in replies] == ["a", "b", "c"]
        data = [json.loads(m["content"]) for m in replies]
        assert [item["status"] for item in data] == ["ok", "duplicate", "invalid"]
        assert data[0]["curriculum"]["curriculum_version"] == "1" and evidence_ids
        raise errors.AIError(errors.REQUEST_TIMEOUT, "injected timeout")

    monkeypatch.setattr(QwenProvider, "chat_tools", model)
    with TestClient(app, headers={"Authorization": "Bearer " + "x" * 32, "X-State-Version": "0"}) as client:
        session = client.post("/sessions").json()["session_id"]
        result = client.post("/chat/turn", json={"session_id": session, "message": "我们的数据库课程？"})
        assert result.status_code == 200
        assert result.json()["source"] == "qwen"
        assert "部分结果" in result.json()["message"] and "官方来源" in result.json()["message"]
        assert "status=duplicate" in caplog.text and "status=invalid" in caplog.text
        assert client.get(f"/sessions/{session}").json()["state_version"] == 0


def test_native_no_tool_answer_is_reviewed(tmp_path, monkeypatch):
    path = tmp_path / "runtime.sqlite"
    initialize_dev(path, phase2=True)
    for suffix, value in {"DEV_DB": str(path), "DEV_TOKEN": "x" * 32,
                          "IDENTITY_MODE": "isolated-dev", "AI_MODE": "qwen",
                          "AGENT_PROTOCOL": "native"}.items():
        monkeypatch.setenv("PATHPILOT_" + suffix, value)
    monkeypatch.delenv("PATHPILOT_AI_MODE", raising=False)
    monkeypatch.delenv("PATHPILOT_AGENT_PROTOCOL", raising=False)
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "fixture", "fake"))

    def model(self, messages, *, request_id, **kwargs):
        return AgentModelResponse("缓存可以降低重复查询。\n\n学校明天安排考试。", (),
                                  request_id, "fixture", None, None, 1)

    def review(self, messages, *, request_id, **kwargs):
        assert json.loads(messages[1]["content"])["evidence"] == []
        return ModelResponse('{"keep":[0]}', request_id, "fixture", "qwen", "")

    monkeypatch.setattr(QwenProvider, "chat_tools", model)
    monkeypatch.setattr(QwenProvider, "chat_json", review)
    with TestClient(app, headers={"Authorization": "Bearer " + "x" * 32, "X-State-Version": "0"}) as client:
        session = client.post("/sessions").json()["session_id"]
        result = client.post("/chat/turn", json={"session_id": session, "message": "缓存是什么？"})
        assert result.json()["message"] == "缓存可以降低重复查询。"
        assert result.json()["planning"] is None

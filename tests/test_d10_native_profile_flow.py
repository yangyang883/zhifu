"""Native 默认入口的个人语义链路：自述进上下文、理由带目标、建议有标签。

只钉三件在交付里承诺过的事：
1. 本轮自述确实以 `user_profile` 进入模型上下文，且标为 USER_DECLARED；
2. 推荐理由能引用目标与兴趣，且不把自述写成官方事实；
3. 最终正文里官方事实、本轮计算、建议三类内容可分辨（判定口径行）。
"""

import json

from fastapi.testclient import TestClient

from ai.agent_protocol import AgentModelResponse, ToolCall
from ai.provider import ModelResponse, ProviderConfig, QwenProvider
from backend.app.business_http import app, initialize_dev


def _client(tmp_path, monkeypatch):
    path = tmp_path / "profile.sqlite"
    initialize_dev(path, phase2=True)
    for suffix, value in {"DEV_DB": str(path), "DEV_TOKEN": "x" * 32,
                          "IDENTITY_MODE": "isolated-dev", "AI_MODE": "qwen",
                          "AGENT_PROTOCOL": "native"}.items():
        monkeypatch.setenv("PATHPILOT_" + suffix, value)
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "fixture", "fake"))
    return TestClient(app, headers={"Authorization": "Bearer " + "x" * 32, "X-State-Version": "0"})


def test_native_turn_passes_declared_profile_and_labels_advice(tmp_path, monkeypatch, native_json):
    seen = {}

    def model(self, messages, *, tools, evidence_ids, request_id, **kwargs):
        payload = json.loads([m for m in messages if m["role"] == "user"][0]["content"])
        seen.setdefault("profiles", []).append(payload.get("user_profile"))
        if not any(m["role"] == "tool" for m in messages):
            return AgentModelResponse(None, (ToolCall("rec", "recommend_courses", {
                "goal": "保研方向", "queries": ["数据库"], "limit": 2,
            }),), request_id, "fixture", None, None, 1)
        return AgentModelResponse("按你的目标可以先核对数据库相关课程。", (),
                                  request_id, "fixture", None, None, 1)

    def review(self, messages, *, request_id, **kwargs):
        data = json.loads(messages[-1]["content"])
        return ModelResponse(json.dumps({"keep": [i for i, _ in data["paragraphs"]]}),
                             request_id, "fixture", "qwen", "")

    monkeypatch.setattr(QwenProvider, "chat_tools", model)
    monkeypatch.setattr(QwenProvider, "chat_json", native_json(review))
    with _client(tmp_path, monkeypatch) as client:
        session = client.post("/sessions").json()["session_id"]
        body = client.post("/chat/turn", json={
            "session_id": session,
            "message": "我想保研，对数据库感兴趣，但数学不太好，帮我挑几门课。",
        }).json()

    profile = seen["profiles"][0]
    assert profile["evidence"] == "USER_DECLARED"
    assert profile["goal"] == "保研"
    assert profile["interests"] == ["数据库"]
    assert profile["gaps"] == ["数学"]
    assert "不是官方" in profile["note"]

    text = body["message"]
    assert "保研" in text
    assert "判定口径" in text and "官方事实：" in text
    assert "选课提示" in text and "不是官方要求" in text
    assert body["planning"] is None


def test_native_goal_change_is_reported_as_change_not_new_plan(tmp_path, monkeypatch, native_json):
    prompts = []

    def model(self, messages, *, tools, evidence_ids, request_id, **kwargs):
        payload = json.loads([m for m in messages if m["role"] == "user"][0]["content"])
        if not any(item["role"] == "tool" for item in messages):
            prompts.append(payload.get("user_profile"))
        return AgentModelResponse("先按就业方向整理。", (), request_id, "fixture", None, None, 1)

    def review(self, messages, *, request_id, **kwargs):
        data = json.loads(messages[-1]["content"])
        return ModelResponse(json.dumps({"keep": [i for i, _ in data["paragraphs"]]}),
                             request_id, "fixture", "qwen", "")

    monkeypatch.setattr(QwenProvider, "chat_tools", model)
    monkeypatch.setattr(QwenProvider, "chat_json", native_json(review))
    with _client(tmp_path, monkeypatch) as client:
        session = client.post("/sessions").json()["session_id"]
        client.post("/chat/turn", json={"session_id": session, "message": "我想保研，方向偏数据库。"})
        client.post("/chat/turn", json={"session_id": session, "message": "我改主意了，先就业吧。"})
        assert client.get(f"/sessions/{session}").json()["state_version"] == 0

    first, second = prompts[0], prompts[-1]
    assert first["goal"] == "保研" and first.get("goal_changed_from") is None
    assert second["goal"] == "就业" and second["goal_changed_from"] == "保研"

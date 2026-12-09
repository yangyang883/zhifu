import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from ai.provider import ProviderConfig, QwenProvider
from backend.app.business_http import app, initialize_dev
from backend.app.db.connection import connect


@pytest.fixture(scope="module")
def agent_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("academic-agent") / "phase2.sqlite"
    initialize_dev(path, phase2=True, cohort=2025)
    return path


@pytest.fixture
def configured_client(agent_db, monkeypatch):
    monkeypatch.setenv("PATHPILOT_DEV_DB", str(agent_db))
    monkeypatch.setenv("PATHPILOT_DEV_TOKEN", "x" * 32)
    monkeypatch.setenv("PATHPILOT_IDENTITY_MODE", "isolated-dev")
    monkeypatch.setenv("PATHPILOT_AI_MODE", "qwen")
    monkeypatch.setenv("PATHPILOT_AGENT_PROTOCOL", "json")
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "injected", "fake"))
    with TestClient(app, headers={"Authorization": "Bearer " + "x" * 32, "X-State-Version": "0"}) as client:
        session = client.post("/sessions").json()["session_id"]

        def send(message):
            response = client.post("/chat/turn", json={"session_id": session, "message": message})
            return response

        yield client, send, session


def test_open_answer_and_scoped_tool_composition(configured_client, monkeypatch):
    client, send, session = configured_client
    phases = iter(("direct", "repair", "invalid", "search", "detail", "answer"))
    seen = {}

    def model(self, messages, **kwargs):
        if kwargs.get("max_tokens") == 320:
            # The review model may remove unsupported prose, and cannot inject new wording.
            return SimpleNamespace(content='{"keep":[0]}')
        phase = next(phases)
        if phase == "direct":
            output = {"kind": "answer", "answer": "缓存用空间换时间。\n\n校方会在明早安排考试。"}
        elif phase == "repair":
            output = {"kind": "search_courses", "arguments": {"queries": ["数据库"]}}
        elif phase == "invalid":
            assert "上一响应未通过校验" in messages[-1]["content"]
            assert "缓存用空间换时间" in messages[1]["content"]
            output = {"kind": "tool", "name": "student_records", "arguments": {"student_id": "other"}}
        elif phase == "search":
            assert "Invalid arguments" in messages[-1]["content"]
            output = {"kind": "tool", "name": "search_courses", "arguments": {"queries": ["数据库"]}}
        elif phase == "detail":
            course = json.loads(messages[-1]["content"])["result"]["matches"][0]
            seen.update(code=course["code"], ref=course["reference"])
            output = {"kind": "tool", "name": "course_details", "arguments": {"codes": [seen["code"]]}}
        else:
            assert "known_relations" in messages[-1]["content"]
            output = {"kind": "answer", "answer": "这门课程可作为进一步了解的方向。",
                      "references": [seen["ref"]], "recommendations": [seen["code"]]}
        return SimpleNamespace(content=json.dumps(output, ensure_ascii=False))

    monkeypatch.setattr(QwenProvider, "chat_json", model)
    first = send("缓存是什么？").json()
    assert first["source"] == "qwen" and first["planning"] is None and first["audit"] is None
    assert "明早" not in first["message"]
    second = send("我们方案里相关的数据库课程呢？").json()
    assert second["source"] == "qwen" and second["state_delta"] == []
    assert seen["code"] in second["message"] and "官方来源" in second["message"]
    board = client.get(f"/sessions/{session}").json()
    assert board["state_version"] == 0 and board["result"] is None and board["revision"] == 2


def test_draft_and_old_board_keep_official_state_unchanged(configured_client, monkeypatch, agent_db):
    client, send, session = configured_client
    outputs = iter([
        {"kind": "tool", "name": "plan_semester", "arguments": {"target_credits": 10}},
        {"kind": "answer", "answer": "请核对候选方案的未知规则。"},
        {"kind": "answer", "answer": "可以从练习开始。"},
        {"kind": "tool", "name": "simulate_plan", "arguments": {"target_credits": 8}},
        {"kind": "answer", "answer": "这是模拟结果。"},
    ])
    def model(*args, **kwargs):
        output = {"keep": [0]} if kwargs.get("max_tokens") == 320 else next(outputs)
        return SimpleNamespace(content=json.dumps(output, ensure_ascii=False))

    monkeypatch.setattr(QwenProvider, "chat_json", model)
    response = send("帮我做下学期的草案，目标 10 学分。")
    assert response.status_code == 200, response.text
    draft = response.json()
    assert draft["planning"] and draft["audit"]
    assert draft["state_delta"] == []
    assert send("我觉得编程好难，有什么学习建议？").json()["memory_candidates"] == []
    old = client.get(f"/sessions/{session}").json()
    assert old["result"]["response"]["request_id"] == draft["request_id"]
    assert old["result"]["turn"] < old["revision"]
    scenario = send("假设目标改成 8 学分，看看会怎样。").json()
    assert scenario["planning"]["is_simulated"] and scenario["planning"]["scenario_diff"]
    after = client.get(f"/sessions/{session}").json()
    assert after["result"]["response"]["request_id"] == draft["request_id"]
    assert after["state_version"] == 0
    with connect(agent_db) as db:
        assert db.execute("SELECT count(*) FROM plan_versions").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM student_memory").fetchone()[0] == 0


def test_unseen_citation_cannot_become_official(configured_client, monkeypatch):
    client, send, session = configured_client
    monkeypatch.setattr(QwenProvider, "chat_json", lambda *a, **kw: SimpleNamespace(
        content='{"kind":"answer","answer":"要求已核实","references":[1]}'))
    assert send("我们的毕业要求是什么？").status_code == 502
    assert client.get(f"/sessions/{session}").json()["revision"] == 0

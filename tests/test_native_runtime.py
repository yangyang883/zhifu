import json
import logging

import pytest

from fastapi.testclient import TestClient

from ai.agent_protocol import AgentModelResponse, ToolCall
from ai.provider import ModelResponse, ProviderConfig, QwenProvider
from backend.app.business_http import app, initialize_dev


def test_native_batches_bind_call_ids_and_return_partial_after_timeout(tmp_path, monkeypatch, caplog, native_json):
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
    monkeypatch.setattr(QwenProvider, "chat_json", native_json())
    with TestClient(app, headers={"Authorization": "Bearer " + "x" * 32, "X-State-Version": "0"}) as client:
        session = client.post("/sessions").json()["session_id"]
        result = client.post("/chat/turn", json={"session_id": session, "message": "我们的数据库课程？"})
        assert result.status_code == 200
        assert result.json()["source"] == "qwen"
        assert "部分结果" in result.json()["message"] and "官方来源" in result.json()["message"]
        assert "status=duplicate" in caplog.text and "status=invalid" in caplog.text
        assert client.get(f"/sessions/{session}").json()["state_version"] == 0


def test_native_no_tool_answer_is_reviewed(tmp_path, monkeypatch, native_json):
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
    monkeypatch.setattr(QwenProvider, "chat_json", native_json(review))
    with TestClient(app, headers={"Authorization": "Bearer " + "x" * 32, "X-State-Version": "0"}) as client:
        session = client.post("/sessions").json()["session_id"]
        result = client.post("/chat/turn", json={"session_id": session, "message": "缓存是什么？"})
        assert result.json()["message"] == "缓存可以降低重复查询。"
        assert result.json()["planning"] is None

def test_native_evidence_scope_and_explanation(tmp_path, monkeypatch, native_json):
    from ai import errors
    from ai.agent_protocol import parse_agent_message

    path = tmp_path / "provenance.sqlite"
    initialize_dev(path, phase2=True)
    for name, value in {"DEV_DB": str(path), "DEV_TOKEN": "x" * 32, "IDENTITY_MODE": "isolated-dev"}.items():
        monkeypatch.setenv("PATHPILOT_" + name, value)
    monkeypatch.delenv("PATHPILOT_AI_MODE", raising=False)
    monkeypatch.delenv("PATHPILOT_AGENT_PROTOCOL", raising=False)
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "fixture", "fake"))
    previous = None

    def model(self, messages, *, tools, evidence_ids, request_id, **kwargs):
        nonlocal previous
        query = json.loads(messages[1]["content"])["question"]
        if len(messages) == 2:
            assert not evidence_ids
            if query == "未查证的课程是CS428吗？":
                text = "可以先检查课程目录。\n\nCS428 是本校已经核实的必修课。"
                return AgentModelResponse(text, (), request_id, "fixture", None, None, 1)
            calls = []
            if query != "只要规划":
                calls.append(ToolCall("find", "search_courses", {"queries": ["数据库"]}))
            if query in {"只要规划", "同时查课程和规划"}:
                calls.append(ToolCall("plan", "plan_semester", {"max_credits": 10}))
            return AgentModelResponse(None, tuple(calls), request_id, "fixture", None, None, 1)

        results = [json.loads(row["content"]) for row in messages if row["role"] == "tool"]
        for result in results:
            if result["call_id"] == "plan":
                assert result["evidence_ids"] == []
        if query == "只要规划":
            assert not evidence_ids
            text = "已生成规划草案，先修和排课仍待核验。"
        else:
            ref = next(iter(evidence_ids))
            assert ref.startswith(request_id + ":")
            if query in {"无效引用", "上轮引用", "其他方案引用"}:
                bogus = {"无效引用": ref.rsplit(":", 1)[0] + ":999",
                         "上轮引用": previous, "其他方案引用": "another-curriculum:1"}[query]
                with pytest.raises(errors.AIError):
                    parse_agent_message({"role": "assistant", "content": f"[[{bogus}]]"},
                                        "stop", {}, evidence_ids)
                text = f"这句话不应出现 [[{bogus}]]"
            else:
                previous = ref
                course = results[0]["data"]["matches"][0]
                text = (f"已查到所问课程 [[{course['reference']}]]。\n\n"
                        f"这门课有 999 学分 [[{course['reference']}]]。")
        return AgentModelResponse(text, (), request_id, "fixture", None, None, 1)

    def review(self, messages, *, request_id, **kwargs):
        payload = json.loads(messages[1]["content"])
        assert all("CS428" not in text for _, text in payload["paragraphs"])
        keep = [index for index, text in payload["paragraphs"] if "999 学分" not in text]
        return ModelResponse(json.dumps({"keep": keep}), request_id, "fixture", "qwen", "")

    monkeypatch.setattr(QwenProvider, "chat_tools", model)
    monkeypatch.setattr(QwenProvider, "chat_json", native_json(review))
    with TestClient(app, headers={"Authorization": "Bearer " + "x" * 32, "X-State-Version": "0"}) as client:
        session = client.post("/sessions").json()["session_id"]

        def send(message):
            return client.post("/chat/turn", json={"session_id": session, "message": message})

        general = send("未查证的课程是CS428吗？").json()
        assert general["planning"] is None and "CS428" not in general["message"]
        assert "规划求解说明" not in general["message"]
        official = send("查询培养方案").json()
        assert "官方来源" in official["message"] and "999 学分" not in official["message"]
        for query in ("无效引用", "上轮引用", "其他方案引用"):
            assert send(query).status_code == 502
        planning = send("只要规划").json()
        assert planning["planning"] and "规划求解说明" in planning["message"]
        assert "已生成规划草案" in planning["message"] and "官方来源\n" not in planning["message"]
        combined = send("同时查课程和规划").json()
        assert combined["planning"] and "999 学分" not in combined["message"]
        assert combined["message"].index("规划求解说明") < combined["message"].index("官方来源")
        assert client.get(f"/sessions/{session}").json()["state_version"] == 0

def test_native_reads_confirmed_preference_without_creating_another_candidate(tmp_path, monkeypatch, native_json):
    import re

    from backend.app.db.connection import connect

    path = tmp_path / "memory.sqlite"
    initialize_dev(path, phase2=True, cohort=2025)
    for name, value in {"DEV_DB": str(path), "DEV_TOKEN": "x" * 32, "IDENTITY_MODE": "isolated-dev",
                        "AI_MODE": "qwen", "AGENT_PROTOCOL": "native"}.items():
        monkeypatch.setenv("PATHPILOT_" + name, value)
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "fixture", "fake"))
    consumed = []

    def model(self, messages, *, request_id, **kwargs):
        query = json.loads(messages[1]["content"])["question"]
        results = [json.loads(row["content"]) for row in messages if row["role"] == "tool"]
        if ("记住" in query or query.startswith(("确认记忆", "删除记忆"))):
            command = ("MEMORY_CANDIDATE" if "记住" in query
                       else "CONFIRM_MEMORY" if query.startswith("确认记忆") else "DELETE_MEMORY")
            calls = (ToolCall("proposal", "propose_action", {"kind": command}),)
            text = None
        elif not results:
            calls, text = (ToolCall("prefs", "confirmed_preferences", {}),), None
        elif len(results) == 1:
            consumed.append(results[0]["data"])
            calls, text = (ToolCall("plan", "plan_semester", {}),), None
        else:
            calls, text = (), "已生成规划草案，未知条件仍需核对。"
        return AgentModelResponse(text, calls, request_id, "fixture", None, None, 1)

    def structured(self, messages, *, request_id, **kwargs):
        if kwargs.get("max_tokens") == 320:
            reply = {"keep": [0]}
        elif "记住" in messages[-1]["content"]:
            reply = {"operation": "ADD_CONSTRAINT", "status": "ok", "requires_confirmation": True,
                     "constraints": [{"key": "preferred_course_groups", "action": "add", "scope": "long_term",
                                      "params": {"value": ["专业课程"]}}]}
        else:
            reply = {"operation": "CLARIFY", "status": "needs_clarification",
                     "clarification": {"reason": "missing_field", "question": "请选择记忆。"}}
        return ModelResponse(json.dumps(reply, ensure_ascii=False), request_id, "fixture", "qwen", "")

    monkeypatch.setattr(QwenProvider, "chat_tools", model)
    monkeypatch.setattr(QwenProvider, "chat_json", native_json(structured))
    with TestClient(app, headers={"Authorization": "Bearer " + "x" * 32}) as client:
        session = client.post("/sessions").json()["session_id"]

        def state():
            return client.get(f"/sessions/{session}").json()

        def send(message):
            reply = client.post("/chat/turn", json={"session_id": session, "message": message},
                                headers={"X-State-Version": str(state()["state_version"])})
            assert reply.status_code == 200, reply.text
            return reply.json()

        def authorize(message):
            token = re.search(r"确认 [a-f0-9]{32}", send(message)["message"])
            assert token
            return send(token[0])

        before = send("请规划下学期课程")
        assert not any("PREFERRED_COURSE_GROUPS" in (candidate["soft_score"] or {})
                       for candidate in before["planning"]["plan_candidates"])
        original = "以后我选课都优先选专业课程，请帮我记住这个长期偏好。"
        first = send(original)
        pending = first["memory_candidates"]
        assert len(pending) == 1 and pending[0]["status"] == "pending"
        first_id = pending[0]["memory_id"]
        assert first["intent"]["business_action"]["target_id"] == first_id
        assert "待确认" in first["message"] and not re.search(r"[a-f0-9]{32}", first["message"])
        auth = state()["memory_authorization"]
        assert auth["target_id"] == first_id
        original_token = auth["token"]
        send("取消操作")
        assert state()["memory_authorization"] is None
        stale = client.post("/chat/turn", json={"session_id": session, "message": "确认 "+original_token},
                            headers={"X-State-Version":"0"})
        assert stale.status_code == 403

        send("确认记忆 "+first_id)
        memory_id = first_id
        # A client that lost the POST response only needs to reload its authenticated session.
        auth = client.get(f"/sessions/{session}")
        assert auth.headers["Cache-Control"] == "no-store"
        token = auth.json()["memory_authorization"]
        assert token["target_id"] == memory_id
        send("确认 "+token["token"])
        assert state()["memory_authorization"] is None
        send("确认 "+token["token"])
        assert state()["state_version"] == 1
        session = client.post("/sessions").json()["session_id"]
        assert {row["memory_id"]: row["status"] for row in state()["memories"]} == {
            memory_id: "confirmed"}
        plan = send("请按我的已确认偏好规划下学期课程")
        assert consumed[-1][0]["key"] == "preferred_course_groups"
        assert plan["memory_candidates"] == [] and plan["intent"]["business_action"] is None
        assert any((candidate["soft_score"] or {}).get("PREFERRED_COURSE_GROUPS", 0) > 0
                   for candidate in plan["planning"]["plan_candidates"])
        assert state()["state_version"] == 1
        authorize(f"删除记忆 {memory_id}")
        replanned = send("请按我的已确认偏好规划下学期课程")
        assert consumed[-1] == [] and not state()["memories"]
        assert not any("PREFERRED_COURSE_GROUPS" in (candidate["soft_score"] or {})
                       for candidate in replanned["planning"]["plan_candidates"])
    with connect(path) as db:
        assert {row[0]: row[1] for row in db.execute("SELECT memory_id, status FROM student_memory")} == {
            memory_id: "deleted"}

@pytest.mark.parametrize("review_error", [False, True])
def test_pending_authorization_survives_optional_answer_review(tmp_path, monkeypatch, review_error):
    from ai import errors

    path = tmp_path / "review.sqlite"
    initialize_dev(path, phase2=True, cohort=2025)
    for name, value in {"DEV_DB": str(path), "DEV_TOKEN": "x" * 32, "IDENTITY_MODE": "isolated-dev",
                        "AI_MODE": "qwen", "AGENT_PROTOCOL": "json"}.items():
        monkeypatch.setenv("PATHPILOT_" + name, value)
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "fixture", "fake"))

    def reply(self, messages, *, request_id, **kwargs):
        limit = kwargs.get("max_tokens")
        if limit == 1800:
            data = {"kind": "tool", "name": "propose_action", "arguments": {"kind": "MEMORY_CANDIDATE"},
                    "answer": "可以记录这项偏好。\n\nCS428 是已核实的官方必修课。"}
        elif limit == 320:
            assert "CS428" not in messages[-1]["content"]
            if review_error:
                raise errors.AIError(errors.REQUEST_TIMEOUT, "injected")
            data = {"keep": []}
        else:
            data = {"operation": "ADD_CONSTRAINT", "status": "ok", "requires_confirmation": True,
                    "constraints": [{"key": "avoid_early_class", "action": "add",
                                     "scope": "long_term", "params": {}}]}
        return ModelResponse(json.dumps(data, ensure_ascii=False), request_id, "fixture", "qwen", "")

    monkeypatch.setattr(QwenProvider, "chat_json", reply)
    with TestClient(app, headers={"Authorization": "Bearer " + "x" * 32, "X-State-Version": "0"}) as client:
        session = client.post("/sessions").json()["session_id"]
        response = client.post("/chat/turn", json={"session_id": session, "message": "请记住我想避开早八。"})
        assert response.status_code == 200, response.text
        body = response.json()
        assert "CS428" not in body["message"] and "待确认" in body["message"]
        target = body["intent"]["business_action"]["target_id"]
        result = client.get(f"/sessions/{session}").json()
        assert result["state_version"] == 0
        assert result["memory_authorization"]["target_id"] == target == result["memories"][0]["memory_id"]
        assert result["memories"][0]["status"] == "pending"

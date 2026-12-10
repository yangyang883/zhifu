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


def test_forged_course_code_is_cut_before_evidence_review(configured_client, monkeypatch):
    """真实缺陷回归：正文里编造的课程代码不能到用户眼前。

    证据见 `artifacts/member1-agent-model/qwen-evidence.json` 的 `direct` 用例：
    模型在正确解释交叉验证之后，自行补了「《机器学习导论》（课程代码：CS428）」，
    `evidence_ids` 为空。旧实现只校验 `references`/`recommendations`，
    `REVIEW_PROMPT` 的 LLM 核对也没拦住这一句。
    """
    client, send, session = configured_client
    reviewed = []

    def model(self, messages, **kwargs):
        if kwargs.get("max_tokens") == 320:
            reviewed.append(json.loads(messages[1]["content"])["paragraphs"])
            return SimpleNamespace(content='{"keep":[0]}')
        return SimpleNamespace(content=json.dumps({
            "kind": "answer",
            "answer": ("交叉验证比单次留出法更稳定，因为多次划分取平均降低了方差。\n\n"
                       "如需结合你当前修读的《机器学习导论》（课程代码：CS428）的实验设计，我可以帮你定位。"),
        }, ensure_ascii=False))

    monkeypatch.setattr(QwenProvider, "chat_json", model)
    body = send("交叉验证为什么比单次留出法稳定？").json()

    assert body["status"] == "ok"
    assert "交叉验证" in body["message"]
    assert "CS428" not in body["message"]
    assert "机器学习导论" not in body["message"]
    # 闸门在核对之前：被删掉的段落根本没送进核对模型
    assert reviewed
    assert all("CS428" not in text for paragraphs in reviewed for _, text in paragraphs)


def test_course_code_returned_by_a_tool_is_kept(configured_client, monkeypatch):
    """反过来也要成立：工具真的返回过的代码不能被闸门误删。"""
    client, send, session = configured_client
    seen = []
    steps = iter(("tool", "answer"))

    def model(self, messages, **kwargs):
        if kwargs.get("max_tokens") == 320:
            return SimpleNamespace(content='{"keep":[0]}')
        if next(steps) == "tool":
            return SimpleNamespace(content=json.dumps(
                {"kind": "tool", "name": "search_courses", "arguments": {"queries": ["数据库"]}},
                ensure_ascii=False))
        course = json.loads(messages[-1]["content"])["result"]["matches"][0]
        seen.append(course["code"])
        return SimpleNamespace(content=json.dumps({
            "kind": "answer",
            "answer": f"{course['code']}（{course['name']}）是本方案里的课程。",
        }, ensure_ascii=False))

    monkeypatch.setattr(QwenProvider, "chat_json", model)
    body = send("我们方案里的数据库课程有哪些？").json()

    assert seen and seen[0] in body["message"]
    assert "暂时缺少能支持更具体回答的资料" not in body["message"]


def test_user_mentioned_code_cannot_become_official_fact(configured_client, monkeypatch):
    """D08 语义修正：用户提过的代码只是查询对象，不能当官方事实依据。

    旧实现把用户原话并进允许集合，模型照抄一句"CS428 是 3 学分"就能过闸门。
    """
    client, send, session = configured_client

    def model(self, messages, **kwargs):
        if kwargs.get("max_tokens") == 320:
            return SimpleNamespace(content='{"keep":[]}')
        return SimpleNamespace(content=json.dumps({
            "kind": "answer", "answer": "CS428 是必修课，共 3 学分。",
        }, ensure_ascii=False))

    monkeypatch.setattr(QwenProvider, "chat_json", model)
    body = send("CS428 这门课是必修吗？").json()

    assert body["status"] == "ok"
    assert "3 学分" not in body["message"]
    assert "必修课" not in body["message"]


def test_honest_limitation_about_mentioned_code_survives(configured_client, monkeypatch):
    """反过来：说"查不到"必须保留，否则用户拿不到任何有效信息。"""
    client, send, session = configured_client

    def model(self, messages, **kwargs):
        if kwargs.get("max_tokens") == 320:
            return SimpleNamespace(content='{"keep":[0]}')
        return SimpleNamespace(content=json.dumps({
            "kind": "answer",
            "answer": "CS428 的学分与先修要求本轮没有官方记录，无法核实。",
        }, ensure_ascii=False))

    monkeypatch.setattr(QwenProvider, "chat_json", model)
    body = send("CS428 这门课是必修吗？").json()

    assert body["status"] == "ok"
    assert "无法核实" in body["message"]



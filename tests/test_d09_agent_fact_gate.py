"""D09 决策 2/3/5 端到端：事实核验、模拟越界、工具不可用不整轮降级。

对应组员3 的三条口径：
- 决策 2：编号合法但错误关联事实，后端做可确定性核验（不扩大白名单）；
- 决策 3（P0）：模拟通过记录不得被描述为学生实际完成某门课程；
- 决策 5：工具不可用时允许回答一般学科知识，但必须点名没拿到的官方事实。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from ai.provider import ProviderConfig, QwenProvider
from backend.app.agent_tools import AcademicTools
from backend.app.business_http import app, initialize_dev


@pytest.fixture(scope="module")
def agent_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("d09-agent") / "phase2.sqlite"
    initialize_dev(path, phase2=True, cohort=2025)
    return path


@pytest.fixture
def client(agent_db, monkeypatch):
    monkeypatch.setenv("PATHPILOT_DEV_DB", str(agent_db))
    monkeypatch.setenv("PATHPILOT_DEV_TOKEN", "x" * 32)
    monkeypatch.setenv("PATHPILOT_IDENTITY_MODE", "isolated-dev")
    monkeypatch.setenv("PATHPILOT_AI_MODE", "qwen")
    monkeypatch.setenv("PATHPILOT_AGENT_PROTOCOL", "json")
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "injected", "fake"))
    with TestClient(app, headers={"Authorization": "Bearer " + "x" * 32, "X-State-Version": "0"}) as test_client:
        session = test_client.post("/sessions").json()["session_id"]

        def send(message):
            return test_client.post("/chat/turn", json={"session_id": session, "message": message})

        yield send


def scripted(monkeypatch, phases, *, on_answer=None):
    """按调用顺序回放 `phases`；复核调用（max_tokens=320）保留全部实际段落。

    复核的 keep 必须落在真实段落索引内，所以按它收到的 `paragraphs` 数量动态生成——
    写死 `[0,1,2,3]` 在只剩一段时会因为越界索引被判输出无效。
    """
    iterator = iter(phases)

    def model(self, messages, **kwargs):
        if kwargs.get("max_tokens") == 320:
            payload = json.loads(messages[-1]["content"])
            count = len(payload.get("paragraphs") or [])
            return SimpleNamespace(content=json.dumps({"keep": list(range(count))}))
        output = next(iterator)
        if callable(output):
            output = output(messages)
        if on_answer:
            on_answer(output)
        return SimpleNamespace(content=json.dumps(output, ensure_ascii=False))

    monkeypatch.setattr(QwenProvider, "chat_json", model)


def test_wrong_credits_are_dropped(monkeypatch, client):
    """代码合法、学分错：删掉那句，同段里正确的内容留下。"""
    scripted(monkeypatch, [
        {"kind": "tool", "name": "course_details", "arguments": {"codes": ["BDT210"]}},
        {"kind": "answer", "answer": "BDT210 机器学习是 5 学分。\n\n这门课建议先补线性代数。",
         "references": [], "recommendations": []},
    ])
    message = client("BDT210 多少学分？").json()["message"]
    assert "5 学分" not in message
    assert "线性代数" in message


def test_correct_credits_survive(monkeypatch, client):
    scripted(monkeypatch, [
        {"kind": "tool", "name": "course_details", "arguments": {"codes": ["BDT210"]}},
        {"kind": "answer", "answer": "BDT210 机器学习是 3 学分。",
         "references": [], "recommendations": ["BDT210"]},
    ])
    message = client("BDT210 多少学分？").json()["message"]
    assert "3 学分" in message


def test_simulated_candidate_cannot_be_reported_as_completed(monkeypatch, client):
    """P0：模拟方案里的候选课被说成"已经修完"，必须删句并给出限制说明。"""
    seen: dict[str, str] = {}

    def answer(messages):
        result = json.loads(messages[-1]["content"])["result"]
        code = result["plan_candidates"][0]["courses"][0]["code"]
        seen["code"] = code
        return {"kind": "answer",
                "answer": f"{code} 你已经修完并通过了，可以直接进阶。\n\n模拟方案可以按这个方向调整。",
                "references": [], "recommendations": []}

    scripted(monkeypatch, [
        {"kind": "tool", "name": "simulate_plan", "arguments": {"target_credits": 10}},
        answer,
    ])
    message = client("如果下学期只修 10 学分，会是什么样？").json()["message"]
    assert seen["code"]
    assert "已经修完" not in message
    assert "模拟或候选课程不代表你已修过" in message
    assert "模拟方案可以按这个方向调整" in message


def test_citation_of_another_course_is_stripped(monkeypatch, client):
    """编号合法但指向另一门课：删标记，保留已核验的事实句。"""
    seen: dict[str, int] = {}

    def answer(messages):
        # 上一轮工具结果是两门课的明细，各自带自己的编号。
        courses = json.loads(messages[-1]["content"])["result"]["courses"]
        refs = {row["code"]: row["reference"] for row in courses}
        seen.update(refs)
        return {"kind": "answer",
                "answer": f"BDT210 机器学习是 3 学分[[{refs['BDT208']}]]。",
                "references": [refs["BDT208"]], "recommendations": []}

    scripted(monkeypatch, [
        {"kind": "tool", "name": "course_details", "arguments": {"codes": ["BDT210", "BDT208"]}},
        answer,
    ])
    message = client("BDT210 和 BDT208 各自的官方依据？").json()["message"]
    # 两门课在目录里来自不同页，编号必然不同；同页时这个用例本身不成立。
    assert seen["BDT210"] != seen["BDT208"]
    assert "[[" not in message
    assert "3 学分" in message


def test_unavailable_tool_keeps_general_answer_and_names_missing_facts(monkeypatch, client):
    """决策 5：工具不可用不整轮降级，但必须点名没拿到的官方事实。"""
    monkeypatch.setattr(AcademicTools, "credit_audit",
                        lambda self, args: {"available": False, "reason": "audit service unavailable"})
    scripted(monkeypatch, [
        {"kind": "tool", "name": "credit_audit", "arguments": {}},
        {"kind": "answer", "answer": "缓存是空间换时间，复习时先看局部性原理。",
         "references": [], "recommendations": []},
    ])
    message = client("顺便帮我算算毕业学分，也说下缓存原理。").json()["message"]
    assert "空间换时间" in message
    assert "本轮未能获取" in message
    assert "credit_audit" in message

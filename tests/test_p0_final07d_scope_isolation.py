"""FINAL-07D: hypothetical / real goal / recommendation object isolation.

Offline generalization and state-lifecycle regressions. No real model calls.
"""
import json

import pytest
from fastapi.testclient import TestClient
from ai.provider import ModelResponse, ProviderConfig, QwenProvider
from backend.app.business_http import app, initialize_dev
from backend.app.db.connection import connect
from backend.app.decision_state import (continues_scenario, exploration, leaves_scenario,
                                        memory_contract)
from backend.app.native_runtime import (evidenced_scope, followup_on_prior,
                                        hypothetical_direction, opens_scenario)


# ---------------------------------------------------------------- scope words

@pytest.mark.parametrize("text", [
    "假设方向换成算法研究，推荐两门课程",
    "假设改成供应链方向，帮我对比一下",
    "假如我转做高校科研，重新推荐课程",
    "假设以后做精算，重新分析需要补充哪些能力",
    "假设改为数据平台方向，推荐几门课",
])
def test_new_hypothesis_opens_its_own_scope(text):
    assert exploration(text)
    assert opens_scenario(text)
    assert evidenced_scope(text) == "hypothetical"
    assert not leaves_scenario(text)
    assert not continues_scenario(text)


@pytest.mark.parametrize("text", [
    "我的目标是数据库开发，推荐两门课程",
    "正式改一下：长期目标换成精算与风险建模，之前保险科技那个不要了。",
    "回到原目标，之前几门按什么顺序学？",
    "按照我原本的目标规划",
    "请推荐几门课程",
])
def test_real_goal_and_exit_are_not_new_hypotheses(text):
    assert not opens_scenario(text)
    assert evidenced_scope(text) == "actual"
    assert not memory_contract(text).formal or not exploration(text)


@pytest.mark.parametrize("text", [
    "回到原目标，之前几门按什么顺序学？",
    "暂时不考虑刚才的假设",
    "继续之前的推荐",
    "按照我原本的目标规划",
    "回到原来的方向",
    "取消这个假设，回到真实目标",
    "恢复到我原来的推荐清单",
])
def test_exit_expressions_leave_the_scenario(text):
    assert leaves_scenario(text)
    assert not continues_scenario(text)
    assert not opens_scenario(text)
    assert evidenced_scope(text) == "actual"


@pytest.mark.parametrize("text", [
    "那按照这个假设重新推荐",
    "那这几门按什么顺序学？",
    "如果照此再给一组课程",
])
def test_scenario_continuation_stays_in_scope(text):
    assert continues_scenario(text)
    assert not opens_scenario(text)
    assert not leaves_scenario(text)


@pytest.mark.parametrize("text", [
    "假设以后我喜欢早课，请记住",
    "假设我下学期只修十学分",
    "哪些是假设，哪些是我明确说过的？",
])
def test_temporary_meta_and_credit_scenarios_keep_existing_paths(text):
    assert not opens_scenario(text)


def test_object_reuse_cannot_override_a_new_hypothesis():
    """A replace/compare word inside a new hypothesis is not an operation on the live list."""
    prior = {"items": [{"code": "BDT214", "name": "数据库系统与前沿技术"},
                       {"code": "BDT211", "name": "大数据分析技术基础"}]}
    message = "假设方向换成算法研究，推荐两门课程"
    assert followup_on_prior(message, prior, None)[0] == "replace"   # old detector sees "换成"
    assert opens_scenario(message)                                    # scenario contract wins
    assert hypothetical_direction(message) == "算法研究"
    # The S2-T6 shape: a hypothetical direction comparison is not a compare on the live list.
    comparison = "假设改成供应链方向，帮我对比一下"
    assert followup_on_prior(comparison, prior, None)[0] == "compare"
    assert opens_scenario(comparison)


def test_abandoning_an_object_is_not_leaving_a_scenario():
    text = "正式改一下：长期目标换成精算与风险建模，之前保险科技那个不要了。"
    assert not leaves_scenario(text)
    assert memory_contract(text).operation in {"update", "replace", "add", "none"}


def test_real_goal_update_stays_in_the_authorized_state_path():
    text = "正式改一下：长期目标换成精算与风险建模，之前保险科技那个不要了。"
    request = memory_contract(text)
    assert not opens_scenario(text)
    assert not request.formal                 # 不是正式长期偏好的授权提案
    assert request.operation in {"update", "replace"}
    assert request.subject in {"goal", "unknown"}


def test_no_restorable_object_does_not_manufacture_a_list():
    # Exiting a scenario when no snapshot exists must not invent a historical list.
    assert followup_on_prior("回到原目标，之前几门按什么顺序学？", {}, None) == (None, [])
    assert followup_on_prior("继续之前的推荐", None, None) == (None, [])
    for text in ("回到原目标，之前几门按什么顺序学？", "继续之前的推荐"):
        assert leaves_scenario(text) and not opens_scenario(text)
        assert evidenced_scope(text) == "actual"


# ------------------------------------------------------------- state lifecycle

def _state(path):
    with connect(path) as db:
        row = db.execute("SELECT state_json FROM chat_turn_state").fetchone()
    return json.loads(row["state_json"]) if row else {}


def _codes(event):
    return {r["course"]["code"] for r in event["cards"]["recommend_courses"]["recommendations"]}


def test_hypothesis_lifecycle_is_isolated_and_restored(tmp_path, monkeypatch):
    path = tmp_path / "scope.sqlite"
    initialize_dev(path, phase2=True)
    for k, v in dict(DEV_DB=str(path), DEV_TOKEN="x"*32, IDENTITY_MODE="isolated-dev",
                     AI_MODE="qwen", AGENT_PROTOCOL="native").items():
        monkeypatch.setenv("PATHPILOT_"+k, v)
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "fixture", "fake"))
    monkeypatch.setattr(ProviderConfig, "check_real_call", lambda self: None)
    goals, decisions = [], []

    def model(self, messages, *, request_id, **kw):
        data = json.loads(messages[-1]["content"])
        if "recorded_courses" in data:
            goals.append(data)
            term = "数据库" if data["goal"] == "数据库开发" else "算法"
            answer = {"objectives": [{"skill": term, "domains": [term], "terms": [term], "weight": "core"}]}
        elif "顺序" in data["question"] or "继续之前" in data["question"]:
            answer = {"operation": "sequence"}
        else:
            decisions.append(data)
            answer = {"operation": "recommend_courses", "count": 2}
            if "假设" in data["question"]:
                answer.update(target_scope="hypothetical", topic_quote="算法研究")
            else:
                answer.update(goal_quote="数据库开发")
        return ModelResponse(json.dumps(answer, ensure_ascii=False), request_id, "fixture", "qwen", "")

    monkeypatch.setattr(QwenProvider, "chat_json", model)
    monkeypatch.setattr(QwenProvider, "chat_tools", lambda *a, **k: pytest.fail("unexpected model request"))
    with TestClient(app, headers={"Authorization": "Bearer "+"x"*32, "X-State-Version": "0"}) as client:
        sid = client.post("/sessions").json()["session_id"]

        def ask(text):
            response = client.post("/chat/turn", json={"session_id": sid, "message": text},
                                   headers={"accept": "application/x-ndjson"})
            event = json.loads(response.text.strip().splitlines()[-1])
            assert "result" in event, event
            return event

        # 1. real goal + formal recommendation snapshot
        first = ask("我的目标是数据库开发，推荐两门课程")
        actual = _codes(first)
        assert first["cards"]["recommendationTrace"]["targetScope"] == "actual"
        assert first["cards"]["recommend_courses"]["goal"] == "数据库开发"
        formal = _state(path)
        assert formal["advice.last_recommendation"]["items"]
        assert formal["advice.skills"]["goal"] == "数据库开发"
        formal_snapshot = formal["advice.last_recommendation"]

        # 2. new hypothesis: real capability extraction, real recall, no formal writes
        alt_event = ask("假设方向换成算法研究，重新推荐两门课程")
        alt = _codes(alt_event)
        assert alt != actual, "假设方向必须重新召回，不能换名复用旧目标候选"
        trace = alt_event["cards"]["recommendationTrace"]
        assert trace["targetScope"] == "hypothetical"
        assert trace["goalSource"] == "hypothetical"
        assert trace["execution"]["effective"] and trace["execution"]["delivered"]
        assert alt_event["cards"]["recommend_courses"]["goal"] == "算法研究"
        assert [g["goal"] for g in goals] == ["数据库开发", "算法研究"]
        assert all("数据库" not in json.dumps(g, ensure_ascii=False) for g in goals[1:])
        assert all("previous_recommendations" not in d for d in decisions[1:])
        isolated = _state(path)
        assert isolated["advice.last_recommendation"] == formal_snapshot
        assert isolated["advice.skills"] == formal["advice.skills"]
        assert isolated["advice.focus"] == formal["advice.focus"]
        assert isolated["advice.self_report"] == formal["advice.self_report"]
        assert isolated["advice.scenario"]["goal"] == "算法研究"
        assert {r["code"] for r in isolated["advice.scenario"]["snapshot"]["items"]} == alt

        # 3. a follow-up inside the hypothesis stays on the scenario snapshot
        follow = ask("那这几门按什么顺序学？")
        assert _codes(follow) == alt
        assert follow["cards"]["recommendationTrace"]["targetScope"] == "hypothetical"
        assert follow["cards"]["recommend_courses"]["goal"] == "算法研究"
        after_follow = _state(path)
        assert after_follow["advice.last_recommendation"] == formal_snapshot
        assert after_follow["advice.skills"] == formal["advice.skills"]
        assert after_follow["advice.self_report"] == formal["advice.self_report"]

        # 4. explicit exit restores the legal formal object and clears the scenario
        restored = ask("回到原目标，之前几门按什么顺序学？")
        assert _codes(restored) == actual
        assert restored["cards"]["recommendationTrace"]["targetScope"] == "actual"
        assert restored["cards"]["recommend_courses"]["goal"] == "数据库开发"
        final = _state(path)
        assert "advice.scenario" not in final
        # The snapshot is legitimately republished on the exit turn (new request id
        # and comparison basis), but it must carry the same formal courses/goal.
        assert {r["code"] for r in final["advice.last_recommendation"]["items"]} == actual
        assert final["advice.last_recommendation"]["goal"] == formal_snapshot["goal"]
        assert final["advice.last_recommendation"]["scope"] == "actual"
        assert final["advice.skills"]["goal"] == "数据库开发"

        # 5. another exit wording keeps consuming the real goal, not the hypothesis
        again = ask("继续之前的推荐")
        assert _codes(again) == actual
        assert again["cards"]["recommend_courses"]["goal"] == "数据库开发"

        # No durable state was created by hypothetical turns.
        with connect(path) as db:
            for table in ("student_memory", "academic_hints", "personal_pathways",
                          "formal_plan_snapshots", "planner_candidates", "personal_profiles"):
                assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table

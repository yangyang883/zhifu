import json
import re

import pytest
from fastapi.testclient import TestClient

from ai.provider import ModelResponse, ProviderConfig, QwenProvider
from backend.app.business_http import app, initialize_dev
from backend.app.contracts.v3 import BusinessAction, IntentResult
from backend.app.db.connection import connect
from backend.app.db.transactions import transaction
from backend.app.intent_gateway import IntentGateway


@pytest.fixture
def workflow(tmp_path, monkeypatch):
    database = tmp_path / "workflow.sqlite"
    initialize_dev(database, phase2=True, cohort=2025)
    for field, value in {"DEV_DB": str(database), "DEV_TOKEN": "x" * 32,
                         "IDENTITY_MODE": "isolated-dev", "AI_MODE": "qwen"}.items():
        monkeypatch.setenv("PATHPILOT_" + field, value)
    monkeypatch.setenv("PATHPILOT_AGENT_PROTOCOL", "json")
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "fixture", "fake"))

    def provider(self, messages, *, request_id, **kwargs):
        if kwargs.get("max_tokens") == 320:
            return ModelResponse('{"keep":[0]}', request_id, "fixture", "qwen", "")
        if kwargs.get("max_tokens"):
            text = json.loads(messages[1]["content"])["question"]
            if len(messages) > 2:
                result = dict(kind="answer", answer="请核验候选方案中的未知规则。")
            elif "优先选择通识课程" in text:
                result = dict(kind="tool", name="propose_action", arguments={"kind": "MEMORY_CANDIDATE"})
            elif "回滚" in text:
                result = dict(kind="tool", name="propose_action", arguments={"kind": "ROLLBACK_PLAN"})
            elif "正式确认" in text:
                result = dict(kind="tool", name="propose_action", arguments={"kind": "CONFIRM_PLAN"})
            elif "确认刚才" in text:
                result = dict(kind="tool", name="propose_action", arguments={"kind": "CONFIRM_MEMORY"})
            elif "删掉" in text:
                result = dict(kind="tool", name="propose_action", arguments={"kind": "DELETE_MEMORY"})
            else:
                result = dict(kind="tool", name="plan_semester", arguments={})
            return ModelResponse(json.dumps(result), request_id, "fixture", "qwen", "")
        text = messages[-1]["content"].rsplit("【用户输入】", 1)[-1]
        result = dict(operation="CREATE_PLAN", status="ok", confidence=1, read_only=False,
                      requires_confirmation=False)
        if "以后都优先选择通识课程" in text:
            result.update(operation="ADD_CONSTRAINT", requires_confirmation=True, constraints=[
                dict(key="preferred_course_groups", action="add", scope="long_term", params={"value": ["通识课程"]})
            ])
        elif "确认记忆 " in text or "删除记忆 " in text:
            result.update(operation="CLARIFY", status="needs_clarification", clarification={
                "reason": "missing_field", "question": "请指明对象。", "missing_fields": ["memory_id"],
            })
        return ModelResponse(json.dumps(result), request_id, "fixture", "qwen", "")

    monkeypatch.setattr(QwenProvider, "chat_json", provider)
    with TestClient(app, headers={"Authorization": "Bearer " + "x" * 32}) as client:
        yield client, database


def turn(client, session, message, version):
    return client.post("/chat/turn", headers={"X-State-Version": str(version)},
                       json={"message": message, "session_id": session})


def test_same_candidate_survives_new_session_and_is_deleted(workflow):
    client, database = workflow
    first = client.post("/sessions").json()["session_id"]
    pending = turn(client, first, "请记住，我希望以后都优先选择通识课程。", 0).json()["memory_candidates"][0]
    memory_id = pending["memory_id"]
    listed = client.get(f"/sessions/{first}").json()["memories"]
    assert [(memory["memory_id"], memory["status"]) for memory in listed] == [(memory_id, "pending")]
    before = turn(client, first, "请规划", 0).json()["planning"]["plan_candidates"][0]
    assert "PREFERRED_COURSE_GROUPS" not in before["soft_score"]
    proposed = turn(client, first, "请确认刚才那条长期偏好。", 0).json()
    assert proposed["intent"]["business_action"]["target_id"] == memory_id
    token = re.search(r"确认 ([a-f0-9]{32})", proposed["message"])[1]
    with connect(database) as db:
        assert db.execute("SELECT status FROM student_memory WHERE memory_id=?", (memory_id,)).fetchone()[0] == "pending"
    assert turn(client, first, "确认 " + token, 0).status_code == 200
    assert turn(client, first, "确认 " + token, 0).status_code == 200
    second = client.post("/sessions").json()["session_id"]
    listed = client.get(f"/sessions/{second}").json()["memories"]
    assert [(memory["memory_id"], memory["status"]) for memory in listed] == [(memory_id, "confirmed")]
    after = turn(client, second, "请规划", 1).json()["planning"]["plan_candidates"][0]
    assert after["soft_score"]["PREFERRED_COURSE_GROUPS"] > 0
    proposed = turn(client, second, "把那条通识课程偏好删掉", 1).json()
    token = re.search(r"确认 ([a-f0-9]{32})", proposed["message"])[1]
    assert turn(client, second, "确认 " + token, 1).status_code == 200
    assert client.get(f"/sessions/{second}").json()["memories"] == []
    deleted = turn(client, second, "请规划", 2).json()["planning"]["plan_candidates"][0]
    assert "PREFERRED_COURSE_GROUPS" not in deleted["soft_score"]
    with connect(database) as db:
        assert db.execute("SELECT status FROM student_memory WHERE memory_id=?", (memory_id,)).fetchone()[0] == "deleted"


@pytest.mark.parametrize(("mode", "reason"), [("mock", "模拟候选"), ("qwen", "必要硬约束")])
def test_formal_gate_rejects_real_persisted_planner_candidate(workflow, monkeypatch, mode, reason):
    client, database = workflow
    monkeypatch.setenv("PATHPILOT_AI_MODE", mode)
    key = client.get("/curricula").json()[0]
    session = client.post("/sessions").json()["session_id"]
    draft = turn(client, session, "请规划下学期", 0).json()["planning"]["plan_candidates"][0]
    action = BusinessAction(action="CONFIRM_PLAN", target_id=draft["candidate_id"], target_version=1, curriculum=key)
    monkeypatch.setattr(IntentGateway, "__call__", lambda self, text, ctx: (None, IntentResult(
        intent_type="CONFIRM_PLAN", source="mock", prompt_version="gate-fixture",
        request_id=ctx.request_id, business_action=action, requires_confirmation=True)))
    response = turn(client, session, "申请正式确认", 0)
    assert response.status_code == 403
    assert reason in response.json()["message"]
    with connect(database) as db:
        assert db.execute("SELECT count(*) FROM plan_versions").fetchone()[0] == 0
        assert db.execute("SELECT state_version FROM students").fetchone()[0] == 0


def test_eligible_candidate_creates_draft_then_confirms(workflow, monkeypatch):
    import backend.app.business_http as http
    from backend.app.contracts.v3 import PlanCandidatePayload, PlanningResultPayload, RuleIssue

    client, database = workflow
    key = client.get("/curricula").json()[0]
    session = client.post("/sessions").json()["session_id"]

    def fake_planning(db, context, intent, state, *, synthetic_catalog=None, audit=None, change=None):
        candidate = PlanCandidatePayload(
            candidate_id="eligible-1", course_codes=["DS201"], total_credits=3,
            valid=True, has_unknown=False, unknown_count=0,
            hard_issues=[RuleIssue(rule_id=code, code=code, status="PASS", message="ok",
                                   curriculum=context.curriculum) for code in
                         ("COURSE_EXISTS", "ALREADY_COMPLETED", "PREREQUISITE_MET", "TIME_CONFLICT")],
            is_simulated=False, label="REAL",
        )
        return PlanningResultPayload(
            request_id=context.request_id, student_id=context.student_id,
            curriculum=context.curriculum, is_simulated=False,
            plan_candidates=[candidate], planning_status="OK",
        )

    monkeypatch.setattr(http, "planning_workflow", fake_planning)
    planned = turn(client, session, "请规划下学期", 0).json()
    candidate_id = planned["planning"]["plan_candidates"][0]["candidate_id"]
    assert planned["planning"]["plan_version"] is not None
    assert planned["planning"]["plan_version"]["plan_id"] == candidate_id
    assert planned["planning"]["plan_version"]["status"] == "draft"
    with connect(database) as db:
        row = db.execute("SELECT status, version FROM plan_versions WHERE plan_id=?",
                         (candidate_id,)).fetchone()
        assert row["status"] == "draft" and row["version"] == 1

    proposal = turn(client, session, f"申请确认规划 {candidate_id}", 0)
    assert proposal.status_code == 200, proposal.text
    token = re.search(r"确认 [a-f0-9]{32}", proposal.json()["message"])[0]
    confirmed = turn(client, session, token, 0)
    assert confirmed.status_code == 200
    body = confirmed.json()
    assert body["status"] == "ok" and "已确认" in body["message"]
    with connect(database) as db:
        assert db.execute("SELECT status FROM plan_versions WHERE plan_id=?",
                          (candidate_id,)).fetchone()["status"] == "confirmed"


def test_rollback_requires_a_recoverable_snapshot(workflow, monkeypatch):
    from datetime import datetime, timezone

    client, database = workflow
    key = client.get("/curricula").json()[0]
    session = client.post("/sessions").json()["session_id"]
    with connect(database) as db:
        owner = db.execute("SELECT student_id, curriculum_fk FROM chat_sessions WHERE session_id=?",
                           (session,)).fetchone()
        stamp = datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat()
        with transaction(db, immediate=True):
            db.execute("""INSERT INTO plan_versions
                (student_id, session_id, curriculum_fk, plan_id, version, status, created_at, simulated)
                VALUES (?, ?, ?, 'p1', 1, 'superseded', ?, 0)""",
                       (owner["student_id"], session, owner["curriculum_fk"], stamp))
            db.execute("""INSERT INTO plan_versions
                (student_id, session_id, curriculum_fk, plan_id, version, status, created_at, simulated)
                VALUES (?, ?, ?, 'p1', 2, 'confirmed', ?, 0)""",
                       (owner["student_id"], session, owner["curriculum_fk"], stamp))

    action = BusinessAction(action="ROLLBACK_PLAN", target_id="p1", target_version=1, curriculum=key)
    monkeypatch.setattr(IntentGateway, "__call__", lambda self, text, ctx: (None, IntentResult(
        intent_type="ROLLBACK_PLAN", source="qwen", model="fixture", prompt_version="gate-fixture",
        request_id=ctx.request_id, business_action=action, requires_confirmation=True)))
    rolled = turn(client, session, "请回滚到上一版规划", 0)
    assert rolled.status_code == 403, rolled.text
    with connect(database) as db:
        assert db.execute("SELECT status FROM plan_versions WHERE plan_id='p1' AND version=2").fetchone()["status"] == "confirmed"


def test_rollback_plan_without_previous_is_rejected(workflow, monkeypatch):
    client, database = workflow
    key = client.get("/curricula").json()[0]
    session = client.post("/sessions").json()["session_id"]
    action = BusinessAction(action="ROLLBACK_PLAN", target_id="missing", target_version=1, curriculum=key)
    monkeypatch.setattr(IntentGateway, "__call__", lambda self, text, ctx: (None, IntentResult(
        intent_type="ROLLBACK_PLAN", source="qwen", model="fixture", prompt_version="gate-fixture",
        request_id=ctx.request_id, business_action=action, requires_confirmation=True)))
    response = turn(client, session, "请回滚到上一版规划", 0)
    assert response.status_code == 403


def test_verified_group_changes_actual_candidate_ranking():
    from backend.app.planning_workflow import demo_catalog
    from planning.contracts import HardConstraints, PlanRequest, PrerequisiteRule, SoftPreferences
    from planning.solver import solve

    fixture = demo_catalog()
    courses = [course for course in fixture.courses if course.credits == 3][:2]
    courses = [course.model_copy(update={"course_group": group})
               for course, group in zip(courses, ("基础", "选修"))]
    catalog = fixture.model_copy(update={"courses": courses, "prerequisites": [
        PrerequisiteRule(course_code=course.course_code, rule_id=course.course_code,
                         curriculum_id=course.curriculum_id, evidence_state="VERIFIED")
        for course in courses
    ], "offerings": []})
    request = PlanRequest(request_id="ranking", student_id="synthetic", curriculum=catalog.curriculum,
                          candidate_courses=[course.course_code for course in courses],
                          hard_constraints=HardConstraints(min_credits=3, max_credits=3, credit_bounds_is_hard=True))
    baseline = solve(request, catalog)
    baseline_top = baseline.candidates[0].course_codes[0]
    alternative = next(course for course in courses if course.course_code != baseline_top)
    preferred = request.model_copy(update={"soft_preferences": SoftPreferences(
        preferred_course_groups=[alternative.course_group])})
    ranked = solve(preferred, catalog)
    assert ranked.candidates[0].course_codes == [alternative.course_code]
    assert ranked.candidates[0].soft_score["PREFERRED_COURSE_GROUPS"] == 100

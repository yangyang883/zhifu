import re

from fastapi.testclient import TestClient

from ai.agent_protocol import AgentModelResponse, ToolCall
from ai.provider import ProviderConfig, QwenProvider
from backend.app.business_http import TARGET_KEY, app, initialize_dev
from backend.app.chat_context import ChatContextBuilder
from backend.app.contracts.v3 import BusinessAction, IntentResult
from backend.app.db.connection import connect
from backend.app.db.repository import CurriculumRepository
from backend.app.db.transactions import transaction
from backend.app.intent_gateway import IntentGateway
from backend.app.plan_candidates import store_candidates
from planning.adapter import planning_payload
from planning.contracts import Course, CurriculumContext, HardConstraints, Offering, PlanRequest, PrerequisiteRule
from planning.solver import solve


def fixture_candidate(code, request_id, *, verified=True, simulated=False):
    """Rule-complete synthetic test input. This is never registered as official curriculum evidence."""
    common = {"course_code": code, "curriculum_id": TARGET_KEY.curriculum_id, "source_ref": "fixture-only"}
    catalog = CurriculumContext(
        curriculum=TARGET_KEY, catalog_evidence_state="VERIFIED", is_simulated=simulated,
        courses=[Course(**common, course_name="Synthetic fixture", credits=3, course_group="fixture",
                        evidence_state="VERIFIED", is_simulated=simulated)],
        prerequisites=[PrerequisiteRule(**common, rule_id="fixture-prerequisite", evidence_state="VERIFIED")],
        offerings=[Offering(**common, offering_id="fixture-offering",
                            evidence_state="VERIFIED" if verified else "PENDING", is_simulated=simulated,
                            time_slots=[dict(day_of_week=1, start_period=3, end_period=4)])],
    )
    request = PlanRequest(request_id=request_id, student_id="workflow-demo", curriculum=TARGET_KEY,
                          candidate_courses=[code], is_simulated=simulated,
                          hard_constraints=HardConstraints(min_credits=3, max_credits=3, credit_bounds_is_hard=True))
    result = planning_payload(solve(request, catalog), request)
    return result.model_copy(update={"plan_candidates": [
        candidate.model_copy(update={"candidate_id": request_id}) for candidate in result.plan_candidates
    ]})


def test_http_formal_confirmation_rollback_and_switch(tmp_path, monkeypatch, native_json):
    database = tmp_path / "formal.sqlite"
    initialize_dev(database, phase2=True)
    for suffix, value in {"DEV_DB": str(database), "DEV_TOKEN": "x" * 32, "IDENTITY_MODE": "isolated-dev",
                          "AI_MODE": "qwen", "AGENT_PROTOCOL": "native"}.items():
        monkeypatch.setenv("PATHPILOT_" + suffix, value)
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "fixture", "fake"))
    with connect(database) as db:
        repo = CurriculumRepository(db)
        from backend.app.curriculum_resolver import key_from_row
        target = next(key_from_row(row) for row in repo.catalog(2024) if row["major_code"] == "080717T")

    def provider(self, messages, *, request_id, **kwargs):
        action = "SWITCH_CURRICULUM" if "切换" in messages[1]["content"] else "ROLLBACK_PLAN"
        return AgentModelResponse(None, (ToolCall("fixture", "propose_action", {"kind": action}),),
                                  request_id, "fixture", None, None, 1)

    def parse(self, message, context):
        kind = "SWITCH_CURRICULUM" if "切换" in message else "ROLLBACK_PLAN"
        action = (BusinessAction(action=kind, curriculum=target) if kind == "SWITCH_CURRICULUM"
                  else BusinessAction(action=kind, curriculum=context.curriculum,
                                      target_id=context.previous_plan.plan_id, target_version=1))
        return None, IntentResult(intent_type=kind, model="fixture", source="qwen",
                                  request_id=context.request_id, prompt_version="fixture",
                                  entities=target.model_dump() if kind == "SWITCH_CURRICULUM" else {},
                                  business_action=action, requires_confirmation=True)

    monkeypatch.setattr(QwenProvider, "chat_tools", provider)
    monkeypatch.setattr(QwenProvider, "chat_json", native_json())
    monkeypatch.setattr(IntentGateway, "__call__", parse)
    with TestClient(app, headers={"Authorization": "Bearer " + "x" * 32}) as client:
        session = client.post("/sessions").json()["session_id"]

        def seed(candidate, code, **kwargs):
            with connect(database) as db, transaction(db, immediate=True):
                context = ChatContextBuilder(db).build(
                    trusted_student_id="workflow-demo", session_id=session, request_id=candidate)
                scope = CurriculumRepository(db).find(TARGET_KEY)["id"]
                payload = fixture_candidate(code, candidate, **kwargs)
                assert payload.plan_candidates
                store_candidates(db, context, scope, payload, context.state_version)

        def turn(message, version):
            return client.post("/chat/turn", headers={"X-State-Version": str(version)},
                               json={"session_id": session, "message": message, "curriculum": TARGET_KEY.model_dump()})

        def proposal(message, version):
            result = turn(message, version)
            assert result.status_code == 200, result.text
            return re.search(r"确认 [a-f0-9]{32}", result.json()["message"])[0]

        seed("unknown-fixture", "SYN-U", verified=False)
        seed("simulated-fixture", "SYN-S", simulated=True)
        seed("trusted-fixture", "SYN-A")
        assert "尚未全部核验" in turn("申请确认规划 unknown-fixture", 0).json()["message"]
        assert "模拟候选" in turn("申请确认规划 simulated-fixture", 0).json()["message"]
        token = proposal("申请确认规划 trusted-fixture", 0)
        assert client.get(f"/sessions/{session}").json()["state_version"] == 0
        first = turn(token, 0).json()["plan"]
        assert first["version"] == 1 and turn(token, 0).json()["plan"] == first
        seed("second-fixture", "SYN-B")
        second = turn(proposal("申请确认规划 second-fixture", 1), 1).json()["plan"]
        assert second["plan_id"] == first["plan_id"] and second["version"] == 2
        restored = turn(proposal("回滚到上一版", 2), 2).json()["plan"]
        assert restored["version"] == 3
        with connect(database) as db:
            assert [row[0] for row in db.execute("SELECT status FROM plan_versions ORDER BY version")] == [
                "superseded", "superseded", "confirmed",
            ]
            assert "SYN-A" in db.execute("SELECT payload FROM formal_plan_snapshots WHERE version=3").fetchone()[0]
        switch_token = proposal("切换到目标培养方案", 3)
        switch = turn(switch_token, 3).json()
        assert switch["session_id"] != session and switch["curriculum"] == target.model_dump()
        assert turn(switch_token, 3).json()["session_id"] == switch["session_id"]
        assert client.get(f"/sessions/{session}").status_code == 403
        new_session = client.get(f"/sessions/{switch['session_id']}").json()
        assert new_session["state_version"] == 4 and new_session["revision"] == 0 and new_session["result"] is None
        with connect(database) as db:
            assert db.execute("SELECT count(*) FROM plan_versions").fetchone()[0] == 3
            assert not db.execute("PRAGMA foreign_key_check").fetchall()

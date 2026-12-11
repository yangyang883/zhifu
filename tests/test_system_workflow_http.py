from fastapi.testclient import TestClient

from backend.app.business_http import app, demo_catalog, initialize_dev
from planning.contracts import Offering, PrerequisiteRule, TimeSlot


def test_persisted_http_planning(tmp_path, monkeypatch):
    path = tmp_path / "business.sqlite"
    demo = demo_catalog()
    courses = demo.courses[:3]
    rules = [PrerequisiteRule(rule_id=course.course_code, course_code=course.course_code,
                              curriculum_id=course.curriculum_id, evidence_state="VERIFIED")
             for course in courses]
    offerings = [
        Offering(offering_id=course.course_code, course_code=course.course_code,
                 curriculum_id=course.curriculum_id, evidence_state="VERIFIED",
                 time_slots=[TimeSlot(day_of_week=index, start_period=3, end_period=4)])
        for index, course in enumerate(courses, 1)
    ]
    catalog = demo.model_copy(update={"courses": courses, "prerequisites": rules, "offerings": offerings})
    monkeypatch.setattr("backend.app.business_http.demo_catalog", lambda: catalog)
    initialize_dev(path)
    monkeypatch.setenv("PATHPILOT_DEV_DB", str(path))
    monkeypatch.setenv("PATHPILOT_AI_MODE", "mock")
    monkeypatch.setenv("PATHPILOT_DEV_TOKEN", "x" * 32)
    with TestClient(app) as client:
        assert client.post("/sessions").status_code == 503
        monkeypatch.setenv("PATHPILOT_IDENTITY_MODE", "isolated-dev")
        assert client.post("/sessions").status_code == 401
        headers = {"Authorization": "Bearer " + "x" * 32, "X-State-Version": "0"}
        session = client.post("/sessions", headers=headers).json()["session_id"]
        query = {"message": "请规划下学期", "session_id": session}
        assert client.post("/chat/turn", headers=headers, json=query | {"session_id": "other"}).status_code == 403
        assert client.post("/chat/turn", headers=headers | {"X-State-Version": "1"}, json=query).status_code == 409
        response = client.post("/chat/turn", headers=headers, json=query)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["intent"]["intent_type"] == "PLAN_CREATE"
        assert body["source"] == "mock"
        assert body["planning"]["is_simulated"]
        assert body["planning"]["enumerated_count"] > 0
        assert body["planning"]["plan_candidates"]
        assert body["audit"] is None
        assert body["issues"][0]["status"] == "UNKNOWN"

        steps = [
            ("尽量修18学分", 0, None),
            ("必须修6到8学分", 1, {"min_credits": 6, "max_credits": 8}),
            ("改成必须修3学分", 2, {"min_credits": 3, "max_credits": 3}),
            ("不超过16学分", 3, {"min_credits": 3, "max_credits": 16}),
            ("取消刚才的学分上限", 4, {"min_credits": 3}),
        ]
        for message, version, bounds in steps:
            step = client.post("/chat/turn", headers=headers | {"X-State-Version": str(version)},
                               json=query | {"message": message})
            assert step.status_code == 200, step.text
            body = step.json()
            candidates = body["planning"]["plan_candidates"]
            assert candidates, (message, body["planning"]["planning_status"], body["planning"]["infeasibility"])
            delta, = body["state_delta"]
            if bounds is None:
                assert delta["target"] == "goal.target_credits" and delta["value"] == 18
            else:
                assert delta["target"] == "constraints.credit_bounds" and delta["value"] == bounds
                assert all(bounds.get("min_credits", 0) <= item["total_credits"] <= bounds.get("max_credits", 99)
                           for item in candidates)
        invalid = client.post("/chat/turn", headers=headers | {"X-State-Version": "5"},
                              json=query | {"message": "最少20学分、最多10学分"}).json()
        assert invalid["status"] == "clarify"
        restored = client.get(f"/sessions/{session}", headers=headers).json()
        assert restored["state_version"] == 5
        assert restored["revision"] == 7
        assert restored["result"]["turn"] == 6
        assert restored["result"]["state_version"] == 5
        assert restored["result"]["response"] == body
        assert client.get("/sessions/missing", headers=headers).status_code == 403
        scenario = client.post("/chat/turn", headers=headers | {"X-State-Version": "5"},
                               json=query | {"message": "如果下学期少修3学分"})
        assert scenario.status_code == 200, scenario.text
        assert scenario.json()["planning"]["scenario_diff"] is not None
        assert scenario.json()["planning"]["is_simulated"]
        assert scenario.json()["state_delta"] == []
        after_scenario = client.get(f"/sessions/{session}", headers=headers).json()
        assert after_scenario["state_version"] == 5
        assert after_scenario["result"] == restored["result"]

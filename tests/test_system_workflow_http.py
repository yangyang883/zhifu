from fastapi.testclient import TestClient

from backend.app.business_http import app, initialize_dev


def test_persisted_http_planning(tmp_path, monkeypatch):
    path = tmp_path / "business.sqlite"
    initialize_dev(path)
    monkeypatch.setenv("PATHPILOT_DEV_DB", str(path))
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

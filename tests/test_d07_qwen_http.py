import pytest
from fastapi.testclient import TestClient

from ai import errors
from ai.provider import ProviderConfig, QwenProvider
from backend.app.business_http import app, initialize_dev
from backend.app.db.connection import connect


@pytest.mark.parametrize(("code", "http_status"), [(errors.REQUEST_TIMEOUT, 504), (errors.INVALID_JSON, 502)])
def test_qwen_failure_does_not_write_turn(tmp_path, monkeypatch, code, http_status):
    path = tmp_path / "phase2.sqlite"
    initialize_dev(path, phase2=True, cohort=2025)
    monkeypatch.setenv("PATHPILOT_DEV_DB", str(path))
    monkeypatch.setenv("PATHPILOT_DEV_TOKEN", "x" * 32)
    monkeypatch.setenv("PATHPILOT_IDENTITY_MODE", "isolated-dev")
    monkeypatch.setenv("PATHPILOT_AI_MODE", "qwen")
    monkeypatch.setenv("PATHPILOT_AGENT_PROTOCOL", "json")
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "injected", "fake"))

    def fail(self, messages, **kwargs):
        raise errors.AIError(code, "injected", {})

    monkeypatch.setattr(QwenProvider, "chat_json", fail)
    headers = {"Authorization": "Bearer " + "x" * 32, "X-State-Version": "0"}
    with TestClient(app) as client:
        session = client.post("/sessions", headers=headers).json()["session_id"]
        reply = client.post("/chat/turn", headers=headers, json={"session_id": session, "message": "请规划"})
        assert reply.status_code == http_status
        assert reply.json()["source"] == "system"
        assert client.get(f"/sessions/{session}", headers=headers).json()["state_version"] == 0
    with connect(path) as db:
        assert db.execute("SELECT count(*) FROM chat_turn_state").fetchone()[0] == 0

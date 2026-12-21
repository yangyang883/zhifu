from fastapi.testclient import TestClient

from backend.app.business_http import app, initialize_dev
from backend.app.conversation import ConversationRepository
from backend.app.contracts.v3 import Memory
from backend.app.db.connection import connect
from backend.app.db.migration_runner import migrate_conversation
from backend.app.db.repository import MemoryRepository, SessionRepository
from backend.app.db.transactions import transaction


def setup_database(tmp_path, monkeypatch):
    path = tmp_path / "history.sqlite"
    initialize_dev(path)
    monkeypatch.setenv("PATHPILOT_DEV_DB", str(path))
    monkeypatch.setenv("PATHPILOT_IDENTITY_MODE", "isolated-dev")
    monkeypatch.setenv("PATHPILOT_DEV_TOKEN", "x" * 32)
    monkeypatch.setenv("PATHPILOT_AI_MODE", "mock")
    return path, {"Authorization": "Bearer " + "x" * 32}


def test_full_history_survives_new_session_and_model_window(tmp_path, monkeypatch):
    path, headers = setup_database(tmp_path, monkeypatch)
    with TestClient(app) as client:
        session = client.post("/sessions", headers=headers).json()["session_id"]
        with connect(path) as db:
            fk = SessionRepository(db).get("workflow-demo", session)["curriculum_fk"]
            repo = ConversationRepository(db)
            for n in range(7):
                revision, state, history, _ = repo.get("workflow-demo", session, fk)
                history += [{"role": "user", "text": f"问题{n}", "turn_index": n},
                            {"role": "assistant", "text": f"答复{n}", "turn_index": n}]
                with transaction(db, immediate=True):
                    repo.save("workflow-demo", session, fk, revision, state, history, None)
            assert len(repo.get("workflow-demo", session, fk)[2]) == 8
            with transaction(db, immediate=True):
                MemoryRepository(db).add("workflow-demo", session, Memory(
                    memory_id="saved-preference", student_id="workflow-demo", category="long_term",
                    content='{"key":"avoid_early_class","params":{"value":true}}',
                    status="confirmed", source="user", created_at="2026-12-20T00:00:00Z"), simulated=False)
        fresh = client.post("/sessions", headers=headers).json()["session_id"]
        new_state = client.get(f"/sessions/{fresh}", headers=headers).json()
        assert new_state["messages"] == []
        assert new_state["memories"][0]["memory_id"] == "saved-preference"
        old = client.get(f"/sessions/{session}", headers=headers).json()
        assert len(old["messages"]) == 14
        assert old["messages"][0]["text"] == "问题0"
        assert client.get("/sessions", headers=headers).json()[0]["title"] == "问题0"
        assert client.get("/sessions").status_code == 401
        # Switching the current student binding must hide this curriculum's history.
        with connect(path) as db, transaction(db, immediate=True):
            db.execute("UPDATE students SET curriculum_fk=NULL WHERE student_id='workflow-demo'")
        assert client.get("/sessions", headers=headers).json() == []
        assert client.get(f"/sessions/{session}", headers=headers).status_code == 403


def test_backfill_existing_history_is_idempotent(tmp_path, monkeypatch):
    path, _ = setup_database(tmp_path, monkeypatch)
    with connect(path) as db:
        with transaction(db, immediate=True):
            SessionRepository(db).add("workflow-demo", "legacy")
            fk = SessionRepository(db).get("workflow-demo", "legacy")["curriculum_fk"]
            history = [{"role": role, "text": role, "turn_index": 9} for role in ("user", "assistant")]
            ConversationRepository(db).save("workflow-demo", "legacy", fk, 0, {}, history, None)
            db.execute("DROP TABLE chat_transcript")
            db.execute("DELETE FROM schema_migrations WHERE version=18")
        migrate_conversation(db)
        migrate_conversation(db)
        restored = ConversationRepository(db).transcript("workflow-demo", "legacy", fk)
        assert len(restored) == 2
        assert restored[0]["text"] == "user"


def test_http_turn_is_archived_and_can_continue(tmp_path, monkeypatch):
    _, headers = setup_database(tmp_path, monkeypatch)
    with TestClient(app) as client:
        session = client.post("/sessions", headers=headers).json()["session_id"]
        for _ in range(2):
            state = client.get(f"/sessions/{session}", headers=headers).json()
            result = client.post("/chat/turn", headers=headers | {"X-State-Version": str(state["state_version"])},
                                 json={"session_id": session, "message": "查学分"})
            assert result.status_code == 200, result.text
        saved = client.get(f"/sessions/{session}", headers=headers).json()
        assert len(saved["messages"]) == 4
        assert saved["messages"][-1]["text"] == result.json()["message"]


def test_other_student_cannot_read_history(tmp_path, monkeypatch):
    path, headers = setup_database(tmp_path, monkeypatch)
    with TestClient(app) as client:
        session = client.post("/sessions", headers=headers).json()["session_id"]
        client.post("/chat/turn", headers=headers | {"X-State-Version":"0"},
                    json={"session_id":session,"message":"查学分"})
        monkeypatch.setattr("backend.app.business_http.development_identity", lambda request:(path,"another-student"))
        assert client.get("/sessions",headers=headers).json() == []
        assert client.get(f"/sessions/{session}",headers=headers).status_code == 403

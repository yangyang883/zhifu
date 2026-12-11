import json
from collections import Counter

import pytest
from fastapi.testclient import TestClient

from ai.provider import ModelResponse, ProviderConfig, QwenProvider
from backend.app.audit_workflow import DATA, load_supplement
from backend.app.business_http import TARGET_KEY, app, initialize_dev
from backend.app.contracts.v3 import CreditAuditResult, CurriculumKey
from backend.app.db.connection import ConflictError, connect
from backend.app.db.importer import import_bundle
from backend.app.db.repository import StagedCurriculumRepository


def test_phase2_file_reopen_and_conflict(tmp_path):
    db_path = tmp_path / "phase2.sqlite"
    source = DATA / "curriculum-source"
    bundle = DATA / "curriculum_target.json"
    initialize_dev(db_path, phase2=True)
    with connect(db_path) as db:
        assert {r["result"] for r in import_bundle(db, bundle, source, apply=True)["records"]} == {"unchanged"}
        raw = json.loads(bundle.read_bytes())
        repo = StagedCurriculumRepository(db)
        keys = [CurriculumKey.model_validate(row["key"]) for row in raw["curricula"]]
        assert len({tuple(k.model_dump().values()) for k in keys}) == len(load_supplement()) == 15
        assert sum(len(repo.payload(k)["courses"]) for k in keys) == 1034
        assert all(repo.prerequisites(k) == [] for k in keys)
        assert repo.payload(keys[0].model_copy(update={"curriculum_version": "other"})) is None
        raw["curricula"][0]["key"]["curriculum_version"] = "other"
        raw["curricula"][1]["gaps"].append("test conflict")
        changed = tmp_path / "changed.json"
        changed.write_text(json.dumps(raw), encoding="utf-8")
        with pytest.raises(ConflictError):
            import_bundle(db, changed, source, apply=True)
        assert db.execute("SELECT count(*) FROM curriculum_import_stage").fetchone()[0] == 15


def test_phase2_http_audit_and_planning(tmp_path, monkeypatch):
    db_path = tmp_path / "phase2.sqlite"
    initialize_dev(db_path, phase2=True)
    monkeypatch.setenv("PATHPILOT_DEV_DB", str(db_path))
    monkeypatch.setenv("PATHPILOT_AI_MODE", "mock")
    monkeypatch.setenv("PATHPILOT_DEV_TOKEN", "t" * 32)
    monkeypatch.setenv("PATHPILOT_IDENTITY_MODE", "isolated-dev")
    headers = {"Authorization": "Bearer " + "t" * 32, "X-State-Version": "0"}
    with TestClient(app) as client:
        assert client.get("/curricula", headers=headers).json() == [TARGET_KEY.model_dump()]
        session = client.post("/sessions", headers=headers).json()["session_id"]
        response = client.post("/chat/turn", headers=headers,
                               json={"session_id": session, "message": "请规划下学期"})
        assert response.status_code == 200, response.text
        body = response.json()
        audit = CreditAuditResult.model_validate(body["audit"])
        assert audit.curriculum == TARGET_KEY
        assert audit.simulated and audit.coverage == "PENDING"
        counts = Counter(issue.status for issue in audit.rule_issues)
        assert counts["UNKNOWN"] and counts["FAIL"]
        assert all(issue.source_ref for issue in audit.rule_issues if issue.status == "FAIL")
        planning = body["planning"]
        assert planning["curriculum"] == TARGET_KEY.model_dump()
        assert planning["is_simulated"]
        assert planning["enumerated_count"] > 0
        assert audit.unknown_reason in planning["warnings"]
        updated = client.post("/chat/turn", headers=headers,
                              json={"session_id": session, "message": "改为12学分"})
        assert updated.status_code == 200, updated.text
        assert updated.json()["planning"]["enumerated_count"] > 0
        assert updated.json()["state_delta"][0]["value"] == 12
        assert client.get(f"/sessions/{session}", headers=headers).json()["state_version"] == 1
    with connect(db_path) as db:
        assert db.execute("SELECT revision FROM chat_turn_state WHERE session_id=?", (session,)).fetchone()[0] == 2


def test_phase2_qwen_planning_uses_real_catalog(tmp_path, monkeypatch):
    db_path = tmp_path / "phase2-real.sqlite"
    initialize_dev(db_path, phase2=True)
    monkeypatch.setenv("PATHPILOT_DEV_DB", str(db_path))
    monkeypatch.setenv("PATHPILOT_DEV_TOKEN", "t" * 32)
    monkeypatch.setenv("PATHPILOT_IDENTITY_MODE", "isolated-dev")
    monkeypatch.setenv("PATHPILOT_AI_MODE", "qwen")
    monkeypatch.setenv("PATHPILOT_AGENT_PROTOCOL", "json")
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "fixture", "fake"))

    def create_plan(self, messages, *, request_id, **kwargs):
        if kwargs.get("max_tokens") == 320:
            return ModelResponse('{"keep":[0]}', request_id, "fixture", "qwen", "")
        result = ({"kind": "tool", "name": "plan_semester", "arguments": {}} if len(messages) == 2
                  else {"kind": "answer", "answer": "已生成候选，请核验未知规则。"})
        return ModelResponse(json.dumps(result), request_id, "fixture", "qwen", "")

    monkeypatch.setattr(QwenProvider, "chat_json", create_plan)
    headers = {"Authorization": "Bearer " + "t" * 32, "X-State-Version": "0"}
    with TestClient(app) as client:
        session = client.post("/sessions", headers=headers).json()["session_id"]
        response = client.post("/chat/turn", headers=headers,
                               json={"session_id": session, "message": "请规划下学期"})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["source"] == "qwen"
        assert body["audit"]["simulated"] is False
        planning = body["planning"]
        assert planning["curriculum"] == TARGET_KEY.model_dump()
        assert planning["is_simulated"] is False
        assert planning["plan_candidates"]
        assert all(not candidate["is_simulated"] for candidate in planning["plan_candidates"])
        bundle = json.loads((DATA / "curriculum_target.json").read_bytes())
        curriculum = next(row for row in bundle["curricula"] if row["key"] == TARGET_KEY.model_dump())
        official_codes = {row["code"] for row in curriculum["courses"]}
        assert all(set(candidate["course_codes"]) <= official_codes
                   for candidate in planning["plan_candidates"])
        assert not any(code.startswith("SIM-") for candidate in planning["plan_candidates"]
                       for code in candidate["course_codes"])

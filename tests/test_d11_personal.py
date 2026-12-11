from fastapi.testclient import TestClient

from backend.app.business_http import app, initialize_dev
from backend.app.db.connection import connect
from backend.app.db.repository import CourseRecordRepository
from backend.app.contracts.v3 import CurriculumKey
from backend.app.answer_coverage import supplement_answer
from backend.app.native_facts import NativeFacts


def test_declared_records_change_only_personal_audit(tmp_path, monkeypatch):
    database = tmp_path / "personal.sqlite"
    initialize_dev(database, phase2=True, cohort=2025)
    for key, value in {"DEV_DB": str(database), "IDENTITY_MODE": "isolated-dev", "DEV_TOKEN": "p"*32}.items():
        monkeypatch.setenv("PATHPILOT_"+key, value)
    with TestClient(app) as client:
        assert client.get("/personal-workspace").status_code == 401
        client.headers["Authorization"] = "Bearer " + "p"*32
        payload = client.get("/personal-workspace").json()
        key = CurriculumKey.model_validate(payload["curriculum"])
        assert payload["diagnosis"]["credits"]["PASSED"] == 0
        assert payload["diagnosis"]["audit"]["coverage"] == "PARTIAL"
        assert client.put("/personal-workspace/records/not_in_catalog", json={
            "status":"PASSED","state_version":0}).status_code == 422
        assert client.put("/personal-workspace/records/CMP330", json={
            "status":"PASSED","state_version":0,"source_type":"VERIFIED"}).status_code == 422
        saved = client.put("/personal-workspace/records/cmp330", json={"status":"PASSED","state_version":0})
        assert saved.status_code == 200, saved.text
        data = saved.json()
        assert data["records"][0]["source_type"] == "USER_DECLARED"
        assert data["diagnosis"]["credits"]["PASSED"] == 4
        assert any("已获课程学分 4" in rule["message"] for rule in data["diagnosis"]["audit"]["rule_issues"])
        with connect(database) as db:
            repo = CourseRecordRepository(db)
            assert not repo.completed("some-other-student",key)
            assert not repo.completed("workflow-demo",key.model_copy(update={"major_code":"080717T",
                "curriculum_id":"uibe-2025-080717T-none"}))
        assert client.put("/personal-workspace/records/CMP330", json={
            "state_version":0,"status":"FAILED"}).status_code == 409
        assert client.put("/personal-workspace/records/CMP330", json={
            "state_version":1,"status":"PASSED"}).json()["state_version"] == 1
        update = client.put("/personal-workspace/records/CMP330", json={"state_version":1,"status":"IN_PROGRESS"})
        assert update.json()["diagnosis"]["credits"] == {"PASSED":0,"IN_PROGRESS":4}
        removed = client.request("DELETE","/personal-workspace/records/CMP330",json={"state_version":2})
        assert removed.status_code == 200
        assert removed.json()["records"] == []
        assert client.post("/personal-workspace/drafts", json={"state_version":3,"session_id":"other-student",
            "candidate_id":"made-up","title":"invalid draft"}).status_code == 409
        assert "/personal-workspace" not in client.get("/openapi.json").json()["paths"]


def test_answer_coverage_preserves_different_facts_on_same_page():
    result = {"tool":"search_rules","status":"ok","evidence_ids":["request:1"],"covers":"毕业条件",
              "data":{"matches":[{"description":"已答规则。","reference":"request:1"},
                                 {"description":"另一项有依据的规则。","reference":"request:1"},
                                 {"description":"不能返回的规则。","reference":"elsewhere:7"}]}}
    notes, refs = supplement_answer([result],"已答规则。",{"request:1"})
    assert notes == ["规则原文摘录\n- 另一项有依据的规则。 [1]"]
    assert refs == {"request:1"}


def test_catalog_reference_cannot_upgrade_personal_declaration():
    scope = dict(cohort=2025, major_code="080910T", program_track="none",
                 curriculum_id="uibe-2025-080910T-none", curriculum_version="1")
    course = {"code":"CMP252","name":"数据库系统","credits":3,
              "reference":"turn:1","evidence":{"verification":"verified","page":7}}
    records = [{"course_code":"CMP252","completion_status":"PASSED","source_type":"USER_DECLARED","confirmed":False}]
    facts = NativeFacts([
        {"tool":"search_courses","status":"ok","curriculum":scope,"data":{"matches":[course]}},
        {"tool":"student_records","status":"ok","curriculum":scope,"data":{"records":records}},
    ], scope)
    assert facts.supports("据你的自述通过 CMP252")
    assert not facts.supports("已核验你自述通过 CMP252")
    assert not facts.supports("已核验你自述通过 CMP252 [[turn:1]]")

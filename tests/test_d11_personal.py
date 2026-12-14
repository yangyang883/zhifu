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
            assert repo.review_records("workflow-demo", key) == []
            assert [(r.course_code, r.source_type) for r in repo.review_records(
                "workflow-demo", key, personal=True)] == [("CMP330", "USER_DECLARED")]
            assert not repo.review_records("some-other-student", key, personal=True)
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

def test_pathway_versions_progress_and_scoped_recovery(tmp_path, monkeypatch):
    from backend.app.personal_workspace import saved_pathway

    database = tmp_path / "pathway.sqlite"
    initialize_dev(database, phase2=True, cohort=2025)
    monkeypatch.setenv("PATHPILOT_DEV_DB", str(database))
    monkeypatch.setenv("PATHPILOT_IDENTITY_MODE", "isolated-dev")
    monkeypatch.setenv("PATHPILOT_DEV_TOKEN", "p"*32)
    with TestClient(app, headers={"Authorization": "Bearer " + "p"*32}) as client:
        base = "/personal-workspace/pathways"
        draft = {"goal": "研究", "stages": ["学习统计", "完成实践"], "state_version": 0}
        response = client.post(base, json=draft)
        assert response.status_code == 200, response.text
        key = CurriculumKey.model_validate(response.json()["curriculum"])
        assert client.post(base, json=draft).status_code == 409
        unchanged = client.post(base, json=draft | {"state_version": 1}).json()
        assert unchanged["state_version"] == 1 and len(unchanged["pathways"]) == 1
        progress = {"completed": True, "version": 1, "state_version": 1}
        assert client.put(base+"/progress/0", json=progress).status_code == 200
        changed = client.post(base, json=draft | {"goal": "就业", "stages": ["学习统计", "项目实习"], "state_version": 2})
        assert changed.status_code == 200
        assert len(changed.json()["pathways"]) == 2
        assert client.put(base+"/progress/0", json=progress | {"state_version": 3}).status_code == 409
    with connect(database) as db:
        latest = saved_pathway(db, "workflow-demo", key)
        assert latest["goal"] == "就业"
        assert [s["completed"] for s in latest["stages"]] == [True, False]
        assert saved_pathway(db, "other", key) is None
        assert saved_pathway(db, "workflow-demo", key.model_copy(update={"curriculum_version":"other"})) is None

def test_repeated_lookup_preserves_distinct_unlabelled_results_and_retry():
    def lookup(code, reference):
        return {"tool":"search_courses","status":"ok","evidence_ids":[reference],
                "data":{"matches":[{"code":code,"name":code,"reference":reference}]}}

    empty = {"tool":"search_courses","status":"ok","data":{"matches":[]},"evidence_ids":[]}
    first = lookup("C101","turn:1")
    second = lookup("C202","turn:2")
    notes, refs = supplement_answer([empty,first,first,second], "", set())
    assert refs == {"turn:1", "turn:2"}
    assert len(notes) == 3 and "一次检索" in notes[2]
    assert "C101" in notes[0] and "C202" in notes[1]
    missing, _ = supplement_answer([empty | {"covers":"课程甲"},second | {"covers":"课程乙"}],"",set())
    assert any("课程甲" in note and "没有找到" in note for note in missing)

def test_course_coverage_checks_code_and_credit_boundaries():
    from backend.app.answer_coverage import course_reported

    course = {"code": "CS10", "credits": 3}
    assert course_reported(course, "CS10 · 3 学分")
    assert not course_reported(course, "CS101 · 3 学分")
    assert not course_reported(course, "CS10 · 13 学分")

def test_course_intake_scoped_atomic_and_declared(tmp_path, monkeypatch):
    database = tmp_path / "intake.sqlite"
    initialize_dev(database, phase2=True)
    monkeypatch.setenv("PATHPILOT_DEV_DB", str(database))
    monkeypatch.setenv("PATHPILOT_IDENTITY_MODE", "isolated-dev")
    monkeypatch.setenv("PATHPILOT_DEV_TOKEN", "p"*32)
    with TestClient(app) as client:
        url = "/personal-workspace/intake"
        assert client.get(url).status_code == 401
        client.headers["Authorization"] = "Bearer " + "p"*32
        initial = client.get(url).json()
        assert initial["needed"]
        codes = [c["code"] for c in initial["courses"][:2]]
        edit = {"curriculum":initial["curriculum"],"state_version":0,"passed_codes":codes}
        assert client.post(url,json=edit | {"curriculum":initial["curriculum"] | {"curriculum_version":"other"}}).status_code == 409
        assert client.post(url,json=edit | {"passed_codes":[*codes,"NOT-A-COURSE"]}).status_code == 422
        assert client.get("/personal-workspace").json()["records"] == []
        assert client.post(url,json=edit | {"passed_codes":[*codes,*codes]}).json() == {"count":2,"state_version":1}
        assert client.post(url,json=edit).status_code == 409
        assert not client.get(url).json()["needed"]
        workspace = client.get("/personal-workspace").json()
        assert {r["code"] for r in workspace["records"]} == set(codes)
        assert all(r["status"]=="PASSED" and r["source_type"]=="USER_DECLARED" for r in workspace["records"])
        assert not workspace["confirmed_preferences"]

def test_member2_supplement_scope_and_negative_evidence():
    import json
    from backend.app.audit_workflow import DATA, additional_rules, prerequisite_scan

    curricula = json.loads((DATA / "curriculum_target.json").read_bytes())["curricula"]
    for staged in curricula:
        key = CurriculumKey.model_validate(staged["key"])
        rows = additional_rules(key, staged)
        notes = [r for r in rows if r["evidence"]["file"].endswith("02_非专业部分.pdf")]
        if key.cohort == 2025:
            assert len(notes) == 17
            assert {r["evidence"]["page"] for r in notes} == {14,15,16}
            assert any("ENG654" in r["description"] for r in notes)
        else:
            assert not notes
        if key.cohort == 2024 and key.major_code in {"110209W","120102"}:
            amount = 43 if key.major_code == "110209W" else 45
            assert any(f"学科基础课程学分要求：{amount} 学分" == r["description"] for r in rows)
        if key.program_track != "none":
            assert not prerequisite_scan(key, staged)
        if key.curriculum_id == "uibe-2024-080910T-none":
            assert "仍需核实" in prerequisite_scan(key, staged)
            assert not prerequisite_scan(key, staged | {"evidence": {"file":"other.pdf"}})
            assert not prerequisite_scan(key.model_copy(update={"curriculum_version":"2"}), staged)

def test_unprovided_teaching_material_location_cannot_come_from_assistant_history():
    facts = NativeFacts([], {})
    text = "先回忆一个概念。再对照课件第七章。"
    grounded, withheld, _ = facts.ground(text, "怎么复习？", [{"role":"assistant","text":text}], None)
    assert "先回忆" in grounded and "第七章" not in grounded and withheld
    assert "第七章" in facts.ground(text, "我在读课件第七章", [], None)[0]


def test_common_courses_and_editable_study_note(tmp_path, monkeypatch):
    database = tmp_path / "intake-general.sqlite"
    initialize_dev(database, phase2=True)
    monkeypatch.setenv("PATHPILOT_DEV_DB", str(database))
    monkeypatch.setenv("PATHPILOT_IDENTITY_MODE", "isolated-dev")
    monkeypatch.setenv("PATHPILOT_DEV_TOKEN", "p"*32)
    with TestClient(app, headers={"Authorization":"Bearer "+"p"*32}) as client:
        base = "/personal-workspace"
        intake = client.get(base+"/intake").json()
        courses = intake["courses"]
        assert len({c["code"] for c in courses}) == len(courses)
        assert any(c["code"]=="GED200" and c["group"] for c in courses)
        assert all(c["category"] != "来华留学生公共基础课程" for c in courses)
        edit = {"state_version":0,"curriculum":intake["curriculum"],"passed_codes":["GED200"]}
        assert client.post(base+"/intake",json=edit).status_code == 200
        data = client.get(base).json()
        assert data["diagnosis"]["credits"]["PASSED"] == 1
        assert data["records"][0]["source_type"] == "USER_DECLARED"
        assert client.put(base+"/records/GED200",json={"state_version":1,"status":"IN_PROGRESS"}).json()["diagnosis"]["credits"]["IN_PROGRESS"] == 1
        note = {"state_version":2,"study_note":"最近在练习检索论文"}
        assert client.put(base+"/profile",json=note).status_code == 200
        assert client.put(base+"/profile",json=note).status_code == 409
        old_client = client.put(base+"/profile",json={"state_version":3,"goal":"研究"}).json()
        assert old_client["profile"]["study_note"] == note["study_note"]
        cleared = client.put(base+"/profile",json={"state_version":4,"study_note":""}).json()
        assert cleared["profile"]["goal"] == "研究"
        assert not cleared["profile"]["study_note"]
        assert not cleared["confirmed_preferences"]


def test_suggested_topic_cannot_become_a_fact_about_class_notes():
    facts = NativeFacts([], {})
    unsupported = "请重读关于「示例专题」的课堂笔记。"
    result, count, _ = facts.ground(unsupported, "怎么复习？", [{"role":"assistant","text":unsupported}], None)
    assert count and "示例专题" not in result
    assert "示例专题" in facts.ground(unsupported, "我有关于「示例专题」的课堂笔记", [], None)[0]


def test_self_reported_grade_is_optional_and_scoped(tmp_path, monkeypatch):
    db_path = tmp_path / "grades.sqlite"
    initialize_dev(db_path, phase2=True, cohort=2025)
    for key, value in {"DEV_DB":str(db_path),"IDENTITY_MODE":"isolated-dev","DEV_TOKEN":"p"*32}.items():
        monkeypatch.setenv("PATHPILOT_"+key, value)
    with TestClient(app, headers={"Authorization":"Bearer "+"p"*32}) as client:
        url = "/personal-workspace/records/CMP330"
        payload = {"state_version":0,"status":"PASSED","grade":83.5}
        assert client.put(url,json=payload | {"grade":101}).status_code == 422
        assert client.put(url,json=payload | {"status":"IN_PROGRESS"}).status_code == 422
        saved = client.put(url,json=payload).json()
        assert saved["records"][0]["grade"] == 83.5
        assert saved["records"][0]["source_type"] == "USER_DECLARED"
        with connect(db_path) as db:
            repo = CourseRecordRepository(db)
            key = CurriculumKey.model_validate(saved["curriculum"])
            assert repo.declared_grades("workflow-demo",key) == {"CMP330":83.5}
            assert not repo.declared_grades("other",key)
        assert client.put(url,json={"state_version":1,"status":"PASSED"}).json()["state_version"] == 1
        assert client.put(url,json={"state_version":1,"status":"IN_PROGRESS"}).json()["records"][0]["grade"] is None


def test_unsupplied_section_titles_cannot_be_recalled_as_course_content():
    facts = NativeFacts([], {})
    text = "快速重读「主题甲」和「主题乙」两个小节。"
    assert not facts.ground(text, "如何复习", [], None)[0]
    assert facts.ground(text, "课件有主题甲和主题乙", [], None)[0] == text

def test_chat_course_batch_is_scoped_atomic_and_versioned(tmp_path, monkeypatch):
    database = tmp_path / "courses.sqlite"
    initialize_dev(database, phase2=True, cohort=2025)
    for key, value in {"DEV_DB": str(database), "IDENTITY_MODE": "isolated-dev", "DEV_TOKEN": "p"*32}.items():
        monkeypatch.setenv("PATHPILOT_"+key, value)
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer " + "p"*32
        path = "/personal-workspace"
        key = client.get(path).json()["curriculum"]
        first = {"code":"CMP330", "status":"PASSED", "grade":85}
        second = {"code":"AIT202", "status":"IN_PROGRESS"}
        def post(other, curriculum=key):
            return client.post(path+"/records", json={"state_version":0, "curriculum":curriculum,
                                                       "records":[first, other]})
        assert post(second, dict(key, curriculum_version="other")).status_code == 409
        for invalid in (dict(first,code="cmp330"),dict(second,grade=80),dict(second,code="UNKNOWN999"),
                        dict(second,source_type="VERIFIED")):
            assert post(invalid).status_code == 422
            assert client.get(path).json()["records"] == []
        data = post(second).json()
        assert data["state_version"] == 1
        assert {r["code"]:r["grade"] for r in data["records"]} == {"CMP330":85,"AIT202":None}
        assert all(r["source_type"] == "USER_DECLARED" for r in data["records"])
        assert post(second).status_code == 409


def test_local_major_picker_is_scoped(tmp_path, monkeypatch):
    from backend.app.business_http import provision_local
    db = tmp_path / "catalog.sqlite"
    initialize_dev(db, phase2=True)
    for key, value in {"DEV_DB":str(db),"DEV_TOKEN":"p"*32,"IDENTITY_MODE":"isolated-dev",
                       "LOCAL_WORKSPACES":"1"}.items():
        monkeypatch.setenv("PATHPILOT_"+key,value)
    provision_local()
    provision_local()
    with TestClient(app) as client:
        assert client.get("/local-workspaces").status_code == 401
        client.headers["Authorization"] = "Bearer " + "p"*32
        options = client.get("/local-workspaces").json()
        assert {o["key"]["cohort"] for o in options} == {2024,2025}
        assert len({o["workspace"] for o in options}) == len(options) >= 14
        original = client.post("/sessions").json()["session_id"]
        for o in options:
            client.headers["X-Local-Workspace"] = o["workspace"]
            assert client.get("/curricula").json() == [o["key"]]
            workspace = client.get("/personal-workspace").json()
            assert workspace["workspaces"] == options
            assert workspace["curriculum"] == o["key"]
            assert workspace["major_name"] == o["name"]
            assert workspace["catalog"]["activated"]
            if o["workspace"]:
                assert client.get("/sessions/"+original).status_code == 403
        client.headers["X-Local-Workspace"] = "workflow-demo"
        assert client.get("/curricula").status_code == 403


def test_pathway_card_rechecks_generated_prose_without_changing_scoped_rows():
    from backend.app.native_runtime import grounded_pathway
    route = {"goal": "学会数据分析", "stages": [{"title": "入门", "skills": ["Python"],
        "practice": "必须通过 CS428 才能毕业。", "courses": [{"code": "CMP330"}]}]}
    card = grounded_pathway(route, NativeFacts([], None), "", [], None)
    assert card["goal"] == route["goal"]
    assert "CS428" not in card["stages"][0]["practice"]
    assert card["stages"][0]["courses"] == route["stages"][0]["courses"]
    assert "CS428" in route["stages"][0]["practice"]

def test_opt_in_memory_revision_and_erasure(tmp_path,monkeypatch):
    database=tmp_path/"hints.sqlite"
    initialize_dev(database,phase2=True,cohort=2025)
    for k,v in {"DEV_DB":str(database),"IDENTITY_MODE":"isolated-dev","DEV_TOKEN":"p"*32}.items():
        monkeypatch.setenv("PATHPILOT_"+k,v)
    with TestClient(app) as c:
        c.headers["Authorization"]="Bearer "+"p"*32
        url="/personal-workspace"
        data=c.get(url).json()
        assert not data["memory"]
        def write(**values):
            return c.put(url+"/memory",json={"state_version":data["state_version"],
                "curriculum":data["curriculum"],"enabled":True,
                "revision":(data["memory"] or {}).get("revision",0),**values})
        data=write().json()
        assert data["memory"]["enabled"]
        assert write(kind="goal",value="身份证12345678").status_code==422
        data=write(kind="goal",value="统计建模").json()
        assert write(revision=0).status_code==409
        data=write(kind="goal",value="工程开发").json()
        assert len(data["memory"]["items"])==1
        data=write(kind="goal").json()
        assert not data["memory"]["items"]
        data=write(enabled=False).json()
        assert not data["memory"]["enabled"]
        with connect(database) as db:
            assert not db.execute("SELECT 1 FROM academic_hints WHERE value!=''").fetchone()


def test_scoped_hint_lifecycle_and_untrusted_inputs(tmp_path):
    from types import SimpleNamespace
    from backend.app import academic_memory as hints
    from backend.app.personal_workspace import _scope
    from backend.app.db.transactions import transaction
    import json
    import pytest
    path=tmp_path/"auto.sqlite"
    initialize_dev(path,phase2=True,cohort=2024)
    with connect(path) as db:
        s="workflow-demo"
        fk,key,_=_scope(db,s)
        context=SimpleNamespace(curriculum=key,student_id=s,request_id="synthetic")
        with transaction(db,immediate=True):
            db.execute("INSERT INTO hint_settings VALUES (?,1,1)",(s,))
            hints.apply(db,s,fk,1,{"goal":("统计",1)},"synthetic")
            assert not hints.read(db,s,fk+1)["items"]
            assert hints.read(db,"other",fk) is None
            with pytest.raises(ValueError):
                hints.apply(db,s,fk,1,{"goal":("过期",1)},"duplicate")
        def extract(text, quote, score=.99, kind="goal"):
            decision=dict.fromkeys(("goal","strengths","difficulties","interest","method","category","credits"))
            decision.update({kind:dict(quote=quote,operation="set",confidence=score),"relevant":[kind]})
            provider=SimpleNamespace(chat_json=lambda *a,**kw:SimpleNamespace(content=json.dumps(decision)))
            return hints.prepare(db,provider,context,text)["changes"]
        assert not extract("我是管理学专业学生","管理学专业",kind="category")
        assert not extract("能否帮我判断培养缺口？","培养缺口")
        assert not extract("按工程方向推荐课程","工程方向")
        assert not extract("以后每学期尽量修18学分","18学分")
        assert not extract("假设目标是科研","科研")
        assert not extract("我的目标是科研","伪造")
        assert not extract("我的目标是科研","科研",.6)
        assert not extract("只想了解科研","科研")
        assert extract("我的目标是科研","科研")
        with transaction(db,immediate=True):
            db.execute("UPDATE hint_settings SET enabled=0")
        assert not hints.prepare(db,None,context,"普通咨询")["enabled"]

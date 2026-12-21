"""Regression tests for team testing feedback (Items 001-005):
001/004: Credit audit prose never leaves blank sections after colons; verified citations on audit lines survive grounding; progress template included.
002: Graduation-oriented recommendations return concrete courses when no career goal is stated, using audit credit gaps.
003: Student-ID signin auto-registers on first login, isolates student_id archives, verifies password, and restores on re-login.
005: OCR endpoint recognizes image into editable draft rows and imports strictly as USER_DECLARED records.
"""
import json

from fastapi.testclient import TestClient

from ai.agent_protocol import AgentModelResponse, ToolCall
from ai.provider import ModelResponse, ProviderConfig, QwenProvider
from backend.app import student_records
from backend.app.business_http import TARGET_KEY, app, initialize_dev
from backend.app.native_facts import NativeFacts


def _setup_env(tmp_path, monkeypatch, *, cohort=2024):
    db_path = tmp_path / "team-feedback.sqlite"
    initialize_dev(db_path, phase2=True, cohort=cohort)
    for k, v in dict(
        DEV_DB=str(db_path),
        DEV_TOKEN="t" * 32,
        IDENTITY_MODE="isolated-dev",
        AI_MODE="qwen",
        AGENT_PROTOCOL="native",
    ).items():
        monkeypatch.setenv("PATHPILOT_" + k, v)
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "fixture", "fake"))
    monkeypatch.setattr(ProviderConfig, "check_real_call", lambda self: None)
    return db_path


def test_native_facts_keeps_cited_credit_audit_summary_lines():
    pdf = {"verification": "verified", "file": "official.pdf", "page": 1}
    key = TARGET_KEY.model_dump()
    results = [
        {
            "status": "ok",
            "tool": "credit_audit",
            "curriculum": key,
            "data": {
                "simulated": False,
                "rule_issues": [
                    {
                        "rule_id": "cat-通修课程",
                        "status": "UNKNOWN",
                        "message": "仅按已录入记录估算，实际缺口可能更小或为零。通修课程已获 9 学分，要求 70，缺口上限为 61",
                        "evidence": pdf,
                        "reference": "req:1",
                    },
                    {
                        "rule_id": "cat-专业课程",
                        "status": "UNKNOWN",
                        "message": "仅按已录入记录估算，实际缺口可能更小或为零。专业课程已获 5 学分，要求 58，缺口上限为 53",
                        "evidence": pdf,
                        "reference": "req:2",
                    },
                ],
            },
        }
    ]
    facts = NativeFacts(results, key)
    draft = "\n".join([
        "分模块来看：",
        "- 通修课程：要求 70 学分，已修 9 学分，缺口上限 61 学分 [[req:1]]",
        "- 专业课程：要求 58 学分，已修 5 学分，差额 53 学分 [[req:2]]",
    ])
    grounded, withheld, _ = facts.ground(draft, "离毕业要求还有多少", [], key["curriculum_id"])
    assert withheld == 0
    assert "70 学分" in grounded and "61 学分" in grounded
    assert "58 学分" in grounded and "53 学分" in grounded
    # Unverified / bogus citation still blocked
    assert not facts.supports("通修课程：要求 70 学分，已修 9 学分，缺口上限 61 学分 [[req:99]]")


def test_credit_audit_never_returns_blank_colon_body_and_attaches_progress_template(tmp_path, monkeypatch):
    _setup_env(tmp_path, monkeypatch, cohort=2024)

    def fake_chat_json(self, messages, *, request_id, stage="", **kw):
        data = json.loads(messages[-1]["content"])
        if stage == "task_decision":
            return ModelResponse(json.dumps({"operation": "personal_credit_audit"}), request_id, "fixture", "qwen", "")
        if stage == "answer_review":
            return ModelResponse(json.dumps({"keep": list(range(len(data["paragraphs"])))}), request_id, "fixture", "qwen", "")
        return ModelResponse("{}", request_id, "fixture", "qwen", "")

    def fake_chat_tools(self, messages, *, request_id, **kw):
        tool_msgs = [m for m in messages if m["role"] == "tool"]
        if not tool_msgs:
            return AgentModelResponse(None, (ToolCall("a1", "credit_audit", {}),), request_id, "fixture", None, None, 5, "native")
        # Simulate model returning ONLY an empty colon lead-in (the exact bug in Screenshots 2 & 3).
        return AgentModelResponse(
            "按你在学业档案中录入的自报记录，目前主要学分模块的完成与上限缺口情况如下：\n\n分模块来看：",
            (), request_id, "fixture", None, None, 5, "native",
        )

    monkeypatch.setattr(QwenProvider, "chat_json", fake_chat_json)
    monkeypatch.setattr(QwenProvider, "chat_tools", fake_chat_tools)

    headers = {"Authorization": "Bearer " + "t" * 32}
    with TestClient(app, headers=headers) as client:
        s1 = client.put("/personal-workspace/records/MAT109", json={"state_version": 0, "status": "PASSED", "grade": 90})
        assert s1.status_code == 200
        v1 = s1.json()["state_version"]
        sid = client.post("/sessions").json()["session_id"]

        res = client.post(
            "/chat/turn",
            json={"session_id": sid, "message": "你根据这个培养方案里的内容告诉我离毕业要求还有多少"},
            headers={"X-State-Version": str(v1), "accept": "application/x-ndjson"},
        )
        assert res.status_code == 200, res.text
        final_event = json.loads(res.text.strip().splitlines()[-1])
        cards = final_event["cards"]
        body = cards["answer"]
        # Dangling empty colon lead-in is cleaned and concrete module breakdown is rendered.
        assert "通修课程" in body and "通识课程" in body and "专业课程" in body
        assert "实践教学" in body
        assert "分模块来看：" not in body
        # Teammate progress template is attached cleanly for frontend table rendering.
        progress = cards["credit_audit"]["progress"]
        assert progress and progress["modules"]
        assert any(m["name"] == "通修课程" and m["earned"] > 0 for m in progress["modules"])


def test_graduation_oriented_recommendation_works_without_career_goal(tmp_path, monkeypatch):
    _setup_env(tmp_path, monkeypatch, cohort=2024)

    def fake_chat_json(self, messages, *, request_id, stage="", **kw):
        data = json.loads(messages[-1]["content"])
        if stage == "task_decision":
            return ModelResponse(json.dumps({"operation": "recommend_courses", "count": 4}), request_id, "fixture", "qwen", "")
        if stage == "objective_analysis":
            raise AssertionError("Generic semester selection must not invent a career objective")
        if stage == "answer_review":
            return ModelResponse(json.dumps({"keep": list(range(len(data["paragraphs"])))}), request_id, "fixture", "qwen", "")
        return ModelResponse("{}", request_id, "fixture", "qwen", "")

    def fake_chat_tools(self, messages, *, request_id, **kw):
        return AgentModelResponse(
            "按当前培养方案的学分缺口与你的已修记录，已为你筛选下学期优先修读课程。",
            (), request_id, "fixture", None, None, 5, "native",
        )

    monkeypatch.setattr(QwenProvider, "chat_json", fake_chat_json)
    monkeypatch.setattr(QwenProvider, "chat_tools", fake_chat_tools)

    headers = {"Authorization": "Bearer " + "t" * 32}
    with TestClient(app, headers=headers) as client:
        s1 = client.put("/personal-workspace/records/CMP330", json={"state_version": 0, "status": "PASSED", "grade": 88})
        assert s1.status_code == 200
        v1 = s1.json()["state_version"]
        sid = client.post("/sessions").json()["session_id"]

        res = client.post(
            "/chat/turn",
            json={"session_id": sid, "message": "我下学期应该在选什么课呢"},
            headers={"X-State-Version": str(v1), "accept": "application/x-ndjson"},
        )
        assert res.status_code == 200, res.text
        final_event = json.loads(res.text.strip().splitlines()[-1])
        recs = final_event["cards"].get("recommend_courses", {}).get("recommendations", [])
        assert len(recs) >= 3, final_event["cards"].get("recommendationTrace")
        rec_codes = {item["course"]["code"] for item in recs}
        # Passed course CMP330 is excluded from recommendations.
        assert "CMP330" not in rec_codes
        assert all("学分" in r["reason"] and "基础偏弱" not in r["reason"] for r in recs)
        assert "按目标能力" not in final_event["cards"]["answer"]
        assert final_event["cards"]["recommendationTrace"]["matching"]["goalSource"] == "graduation_progress"
        assert final_event["cards"]["recommendationTrace"]["publication"] in {"published", "partial"}
        # The student follows a prior recommendation with two clauses, with no new career goal.
        retry = client.post(
            "/chat/turn",
            json={"session_id": sid, "message": "我还有什么课程学，下学期应该选什么课程呢"},
            headers={"X-State-Version": str(v1), "accept": "application/x-ndjson"},
        )
        assert retry.status_code == 200
        cards = json.loads(retry.text.strip().splitlines()[-1])["cards"]
        assert cards["recommendationTrace"]["matching"]["goalSource"] == "graduation_progress"
        assert "按目标能力" not in cards["answer"]
        assert len({item["skill"] for item in cards["recommend_courses"]["recommendations"]}) == 4


def test_unstarted_module_and_passed_electives_guide_semester_choices():
    from types import SimpleNamespace
    from backend.app.native_runtime import progress_selection, stated_goal
    from backend.app.recommendation_task import graduation_fallback_matches
    assert stated_goal("我下一步可以做什么呀", "我下一步可以做什么呀", []) is None
    assert progress_selection("我还有什么课程学，下学期应该选什么课程呢")
    assert not progress_selection("我想走游戏开发方向，下学期应该选什么课程呢")
    def course(name, attribute="选修"):
        return dict(name=name, category="通识课程", credits=2, attribute=attribute)
    catalog = {"A101":course("油画基础"), "A102":course("创造性思维与表达"),
               "H101":course("演讲与表达"), "H102":course("绘画基础","必修"),
               "P201":dict(name="云计算",category="专业课程",attribute="必修",credits=3,suggested_term=6)}
    art = dict(category="通识课程",name="美育",earned=0,in_progress=0,remaining=2,required=2)
    major = dict(category="专业课程",name="方向必修",earned=7,in_progress=0,remaining=3,required=10)
    scope = SimpleNamespace(context=SimpleNamespace(effective_state=[]),saved_profile={},courses={"P201":catalog["P201"]},
                            credit_modules={"A101":art,"A102":art,"P201":major})
    records = {"H101":"PASSED","H102":"PASSED"}
    picks = graduation_fallback_matches(scope,catalog,records,next_term=6)
    assert [item.code for item in picks] == ["A102","P201"]
    assert "《演讲与表达》" in scope.match_basis["A102"]["credit_reason"]
    records["H101"]="IN_PROGRESS"
    picks = graduation_fallback_matches(scope,catalog,records,next_term=6)
    assert picks[0].code == "A101"
    assert "感兴趣" not in scope.match_basis["A101"]["credit_reason"]
    art["in_progress"]=2
    assert [m.code for m in graduation_fallback_matches(scope,catalog,records)] == ["P201"]


def test_unstudied_courses_precede_retakes_across_modules():
    from types import SimpleNamespace
    from backend.app.recommendation_task import graduation_fallback_matches
    catalog = {code:dict(name=code,category="专业课程",credits=2,attribute="必修")
               for code in ["NEW1", "NEW2", "RETAKE", "PASSED", "CURRENT"]}
    def module(name):
        return dict(name=name, category="专业课程", earned=0, in_progress=0, required=10, remaining=10)
    fresh = module("专业必修")
    scope = SimpleNamespace(context=SimpleNamespace(effective_state=[]), saved_profile={}, courses=catalog,
        credit_modules={code:(module("重修必修") if code=="RETAKE" else fresh) for code in catalog})
    matches = graduation_fallback_matches(scope, catalog,
        {"RETAKE":"FAILED", "PASSED":"PASSED", "CURRENT":"IN_PROGRESS"})
    assert [m.code for m in matches] == ["NEW1", "NEW2", "RETAKE"]


def test_graduation_respects_independent_module_gaps():
    from types import SimpleNamespace
    from backend.app.recommendation_task import graduation_fallback_matches
    from backend.app.native_runtime import progress_selection
    assert progress_selection("我下学期应该在选什么课呢")
    assert progress_selection("我的选修通识已经修读完毕了，下学期选哪些课？")
    assert not progress_selection("我想走AI工程方向，下学期选哪些课？")
    catalog = {code:dict(category=category, credits=2) for code,category in [
        ("GE101","通识课程"),("AI101","专业课程"),("AI102","专业课程"),("AI103","专业课程")]}
    def module(name,required,earned):
        return dict(name=name,category="通识课程" if "通识" in name else "专业课程",
                    required=required,earned=earned,remaining=required-earned,in_progress=0)
    scope = SimpleNamespace(context=SimpleNamespace(effective_state=[]),saved_profile={},courses=catalog,
        credit_modules={"GE101":module("其他选修通识",8,8),"AI101":module("学科基础课程选修课",8,8),
                        "AI102":module("专业方向课程必修课",26,19),"AI103":module("学科基础课程必修课",34,28)})
    matches = graduation_fallback_matches(scope,catalog,{"AI103":"IN_PROGRESS"})
    assert [m.code for m in matches] == ["AI102"]
    assert "还差 7 学分" in scope.match_basis["AI102"]["credit_reason"]
    assert not graduation_fallback_matches(scope,catalog,{"AI103":"PASSED","AI102":"IN_PROGRESS"})


def test_student_signin_auto_registers_isolates_and_restores_archive(tmp_path, monkeypatch):
    _setup_env(tmp_path, monkeypatch, cohort=2024)
    csrf = {"X-PathPilot-Request": "student-app"}

    # Student A first login -> auto-registers & saves CMP330
    with TestClient(app, headers=csrf) as client_a:
        r1 = client_a.post("/student/signin", json={"username": "2024080911", "password": "mypassword", "display_name": "甲同学"})
        assert r1.status_code == 200, r1.text
        assert r1.json()["is_new"] is True
        assert r1.json()["display_name"] == "甲同学"

        ws0 = client_a.get("/personal-workspace")
        assert ws0.status_code == 200
        assert ws0.json()["records"] == []
        sv = ws0.json()["state_version"]

        save = client_a.put("/personal-workspace/records/CMP330", json={"state_version": sv, "status": "PASSED", "grade": 91})
        assert save.status_code == 200, save.text
        assert len(save.json()["records"]) == 1

    # Student B first login -> completely isolated archive (0 records)
    with TestClient(app, headers=csrf) as client_b:
        r2 = client_b.post("/student/signin", json={"username": "2024080922", "password": "otherpass"})
        assert r2.status_code == 200
        assert r2.json()["is_new"] is True
        ws_b = client_b.get("/personal-workspace")
        assert ws_b.status_code == 200
        assert ws_b.json()["records"] == []

    # Student A wrong password -> 401; correct password -> restores CMP330
    with TestClient(app, headers=csrf) as client_a2:
        bad = client_a2.post("/student/signin", json={"username": "2024080911", "password": "wrong"})
        assert bad.status_code == 401
        ok = client_a2.post("/student/signin", json={"username": "2024080911", "password": "mypassword"})
        assert ok.status_code == 200
        assert ok.json()["is_new"] is False
        ws_restored = client_a2.get("/personal-workspace")
        assert ws_restored.status_code == 200
        assert [r["code"] for r in ws_restored.json()["records"]] == ["CMP330"]
        assert ws_restored.json()["records"][0]["grade"] == 91.0


def test_ocr_recognize_endpoint_and_user_declared_import(tmp_path, monkeypatch):
    _setup_env(tmp_path, monkeypatch, cohort=2024)
    monkeypatch.setattr(
        student_records,
        "recognize_image",
        lambda raw, catalog=None: student_records.ImageResult(
            document_type="transcript",
            courses=[
                student_records.ImageCourse(name="程序设计基础", code="CMP330", status="PASSED", grade=93),
                student_records.ImageCourse(name="", code="ENG598", status="PASSED", grade=89),
            ],
        ),
    )

    headers = {"Authorization": "Bearer " + "t" * 32, "X-PathPilot-Request": "student-app"}
    with TestClient(app, headers=headers) as client:
        png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
        rec = client.post("/student/recognize", content=png_bytes, headers={"Content-Type": "image/png"})
        assert rec.status_code == 200, rec.text
        payload = rec.json()
        assert payload["document_type"] == "transcript"
        rows = {r["code"]: r for r in payload["rows"]}
        assert "CMP330" in rows and rows["CMP330"]["grade"] == 93
        assert "ENG598" in rows and rows["ENG598"]["grade"] == 89

        # Confirming import persists strictly as USER_DECLARED (never VERIFIED).
        imported = client.post(
            "/personal-workspace/records",
            json={
                "curriculum": payload["curriculum"],
                "state_version": payload["state_version"],
                "records": [
                    {"code": "CMP330", "status": "PASSED", "grade": 93},
                    {"code": "ENG598", "status": "PASSED", "grade": 89},
                ],
            },
        )
        assert imported.status_code == 200, imported.text
        saved = {r["code"]: r for r in imported.json()["records"]}
        assert saved["CMP330"]["source_type"] == "USER_DECLARED"
        assert saved["CMP330"]["grade"] == 93.0
        assert saved["ENG598"]["source_type"] == "USER_DECLARED"

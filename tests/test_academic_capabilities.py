import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from ai.agent_protocol import AgentModelResponse, ToolCall
from ai.provider import ModelResponse, ProviderConfig, QwenProvider
from backend.app import academic_advice
from backend.app.agent_tools import AcademicPathway
from backend.app.db.import_validation import Prerequisite
from backend.app.business_http import TARGET_KEY, app, initialize_dev
from backend.app.contracts.v3 import CompletedCourseRecord
from backend.app.db.repository import CourseRecordRepository


def test_same_records_new_goal_path_and_risk_keep_advisory_scope(tmp_path, monkeypatch, native_json):
    path = tmp_path / "capabilities.sqlite"
    initialize_dev(path, phase2=True, cohort=2025)
    for name, value in {"DEV_DB": str(path), "DEV_TOKEN": "x" * 32, "IDENTITY_MODE": "isolated-dev",
                        "AI_MODE": "qwen", "AGENT_PROTOCOL": "native"}.items():
        monkeypatch.setenv("PATHPILOT_" + name, value)
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "fixture", "fake"))
    target = TARGET_KEY.model_copy(update={"cohort": 2025, "curriculum_id": "uibe-2025-080910T-none"})
    # The demo schema intentionally cannot persist a non-simulated school transcript.
    record = CompletedCourseRecord(student_id="workflow-demo", curriculum=target, course_code="CMP252",
                                   completion_status="PASSED", source_type="VERIFIED", confirmed=True,
                                   source_ref="synthetic-school-evidence")
    original_records = CourseRecordRepository.completed

    def records(self, student_id, key, *, include_simulated=False):
        current = original_records(self, student_id, key, include_simulated=include_simulated)
        return [*current, record] if student_id == record.student_id and key == target else current

    monkeypatch.setattr(CourseRecordRepository, "completed", records)
    choices = {}

    def model(self, messages, *, request_id, **kwargs):
        user = json.loads(messages[1]["content"])
        question = user["question"]
        results = [json.loads(row["content"]) for row in messages if row["role"] == "tool"]
        if not results:
            if "毕业" in question:
                calls = (ToolCall("risk", "academic_risk", {}),)
            else:
                topic = "数据库" if "数据库" in question else "算法"
                if topic == "算法":
                    assert any("数据库" in row["text"] for row in user["history"])
                calls = (ToolCall("rec", "recommend_courses", {
                    "goal": topic, "queries": [topic, "数据" if topic == "数据库" else "算法设计"],
                    "background": ["希望控制学习负担"],
                }),)
            return AgentModelResponse(None, calls, request_id, "fixture", None, None, 1)
        if results[0]["call_id"] == "rec":
            assert results[0]["curriculum"] == target.model_dump()
            assert results[0]["status"] == "ok"
            records = results[0]["data"]["recommendations"]
            choices[question] = [item["course"]["code"] for item in records]
            assert records and "CMP252" not in choices[question]
            if "路径" in question and len(results) == 1:
                return AgentModelResponse(None, (ToolCall("stages", "academic_pathway", {
                    "current_stage": "基础巩固", "goal": "算法研究", "gaps": ["实验设计"],
                    "stages": [{"title": "探索", "objective": "理解分析方法", "skills": ["复杂度分析"],
                                "practice": "实现两种算法并比较耗时", "courses": choices[question][:1]},
                               {"title": "实践", "objective": "完成小项目", "skills": ["实验复现"],
                                "practice": "写一份实验记录"}],
                    "advisory_risks": ["CS428 是学校开设的研究方向必修课"],
                }),), request_id, "fixture", None, None, 1)
        elif results[0]["call_id"] == "risk":
            assert results[0]["data"]["verified_records"] == {"PASSED": 1}
            assert results[0]["data"]["rules"]
        return AgentModelResponse("请结合当前目标与其数据边界作决定。", (), request_id, "fixture", None, None, 1)

    def review(self, messages, *, request_id, **kwargs):
        data = json.loads(messages[-1]["content"])
        return ModelResponse(json.dumps({"keep": [i for i, _ in data["paragraphs"]]}),
                             request_id, "fixture", "qwen", "")

    monkeypatch.setattr(QwenProvider, "chat_tools", model)
    monkeypatch.setattr(QwenProvider, "chat_json", native_json(review))
    with TestClient(app, headers={"Authorization": "Bearer " + "x" * 32, "X-State-Version": "0"}) as client:
        session = client.post("/sessions").json()["session_id"]

        def turn(message):
            response = client.post("/chat/turn", json={"session_id": session, "message": message})
            assert response.status_code == 200, response.text
            return response.json()

        first = turn("想往数据库方向发展，帮我推荐课程。")
        assert first["planning"] is None and "官方来源" in first["message"] and "相关课程" in first["message"]
        assert client.get(f"/sessions/{session}").json()["result"] is None
        path_reply = turn("改成算法研究方向，请调整学习路径。")
        assert choices["想往数据库方向发展，帮我推荐课程。"] != choices["改成算法研究方向，请调整学习路径。"]
        assert "复杂度分析" in path_reply["message"] and "实验记录" in path_reply["message"]
        assert "CS428" not in path_reply["message"]
        assert "未求解跨学期硬约束" in path_reply["message"] and path_reply["planning"] is None
        graduation = turn("帮我核对毕业风险。")
        assert graduation["audit"]["coverage"] == "PARTIAL"
        assert "不能判断完整毕业资格" in graduation["message"] and "证据不足" in graduation["message"]
        assert graduation["planning"] is None and not graduation["memory_candidates"]
        assert client.get(f"/sessions/{session}").json()["state_version"] == 0


def test_pathway_checks_verified_prerequisites_against_completed_and_prior_stages(monkeypatch):
    evidence = {"file": "fixture.pdf", "page": 2, "verification": "verified",
                "excerpt": "课程先修记录", "extraction": "manual"}
    catalog = {code: {"code": code, "name": name, "evidence": evidence}
               for code, name in [("CMP252", "数据库系统"), ("CMP330", "程序设计基础")]}
    rule = Prerequisite(rule_id="PREREQ-252", curriculum=TARGET_KEY, course_code="CMP252",
                        prereq_status="HAS_PREREQ", required_courses=["CMP330"],
                        evidence_state="VERIFIED", evidence=evidence)
    tools = SimpleNamespace(courses=catalog, key=TARGET_KEY,
                            repo=SimpleNamespace(prerequisites=lambda key: [rule] if key == TARGET_KEY else []),
                            course=lambda row: row, evidence=lambda row: row | {"reference": 1})
    monkeypatch.setattr(academic_advice, "records_for", lambda _: [])
    args = AcademicPathway(current_stage="开始", goal="打好基础", stages=[
        {"title": "基础", "objective": "开始写程序", "skills": ["数据模型"], "practice": "实现一个小程序",
         "courses": ["CMP330", "CMP252"]},
        {"title": "实践", "objective": "熟悉数据查询", "skills": ["查询"], "practice": "完成一次小型实验",
         "courses": ["CMP252"]},
    ])
    first, second = academic_advice.pathway(tools, args)["stages"]
    assert [course["code"] for course in first["courses"]] == ["CMP330"]
    assert first["deferred"][0]["needed"] == ["CMP330"]
    assert first["deferred"][0]["sources"][0]["reference"] == 1
    assert [course["code"] for course in second["courses"]] == ["CMP252"]

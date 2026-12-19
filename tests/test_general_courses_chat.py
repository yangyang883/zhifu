"""Regression tests for reading general-education (通识/通修/荣誉) courses in chat."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from ai.agent_protocol import AgentModelResponse, ToolCall
from ai.provider import ModelResponse, ProviderConfig, QwenProvider
from backend.app.academic_agent import wire
from backend.app.agent_tools import AcademicPathway, AcademicTools, PathStage, Search
from backend.app.business_http import TARGET_KEY, app, initialize_dev
from backend.app.db.connection import connect
from backend.app.native_runtime import (
    MAX_TOOL_CHARS,
    ToolExecutor,
    excluded_course_categories,
    semantic_need,
)
from backend.app.official_evidence import COURSE, RULE, asked_domains


@pytest.mark.parametrize("msg,expected_queries", [
    ("我们有哪些通识课？", ["通识课程"]),
    ("查一下通修课程有哪些？", ["通修课程"]),
    ("通识必修课有哪些？", ["通识必修"]),
    ("核心通识课有哪些？", ["核心通识"]),
    ("看看通修必修课程列表", ["通修必修"]),
    ("我还有什么通识通修课程要学", ["通识课程", "通修课程"]),
    ("通识通修课程还要修啥", ["通识课程", "通修课程"]),
    ("通修课还要学什么", ["通修课程"]),
])
def test_general_course_listing_routes_to_search_courses_not_rules(msg, expected_queries):
    domains = asked_domains(msg)
    assert COURSE in domains
    assert RULE not in domains
    need = semantic_need(msg, [], None)
    assert need is not None
    assert need.first_tool == "search_courses"
    assert need.queries == expected_queries


def test_combined_general_search_returns_both_categories_and_personal_audit_counts_them(tmp_path, monkeypatch):
    db_path = tmp_path / "general-audit.sqlite"
    initialize_dev(db_path, phase2=True, cohort=2024)
    for k, v in dict(DEV_DB=str(db_path), DEV_TOKEN="p" * 32, IDENTITY_MODE="isolated-dev").items():
        monkeypatch.setenv("PATHPILOT_" + k, v)
    ctx = SimpleNamespace(
        student_id="workflow-demo",
        session_id="s1",
        request_id="req-combo",
        curriculum=TARGET_KEY,
        effective_state=[],
        state_version=0,
        current_plan=None,
        profile=SimpleNamespace(cohort=2024),
    )
    with connect(db_path) as db:
        tools = AcademicTools(db, ctx, {}, None, None)
        res = tools.search_courses(Search(queries=["通识课程", "通修课程"]))
        cats = {row["category"] for row in res["matches"]}
        assert {"通识课程", "通修课程"} <= cats
        assert res["category_totals"]["通识课程"] >= 80
        assert res["category_totals"]["通修课程"] >= 150

    headers = {"Authorization": "Bearer " + "p" * 32}
    with TestClient(app, headers=headers) as client:
        s1 = client.put("/personal-workspace/records/MAT109", json={"state_version": 0, "status": "PASSED", "grade": 100})
        assert s1.status_code == 200, s1.text
        v1 = s1.json()["state_version"]
        s2 = client.put("/personal-workspace/records/ENG598", json={"state_version": v1, "status": "PASSED", "grade": 90})
        assert s2.status_code == 200, s2.text
        audit = s2.json()["diagnosis"]["audit"]
        issues = audit["rule_issues"]
        # ENG598 & MAT109 are valid cohort 通修课程, must NOT be flagged as UNKNOWN_COURSE.
        assert not any(i.get("code") == "UNKNOWN_COURSE" for i in issues), issues
        # 通修课程 and 通识课程 rules must NOT say "课程学分合计不足 / 课程目录可能未完整列出该类别".
        assert not any("课程目录可能未完整列出该类别" in i["message"] for i in issues), issues
        tx_issue = next(i for i in issues if i["rule_id"].startswith("cat-通修课程"))
        assert "通修课程已获" in tx_issue["message"] and "已获 0" not in tx_issue["message"]
        assert {"MAT109", "ENG598"} <= set(tx_issue.get("course_codes") or [])
        course_issue = next(i for i in issues if i["rule_id"].startswith("grad-course_credits"))
        assert "已获课程学分 0" not in course_issue["message"]
        assert {"MAT109", "ENG598"} <= set(course_issue.get("course_codes") or [])
        assert not any(i["rule_id"] == "audit-gap-personal-review" for i in issues)
        assert audit["coverage"] == "PARTIAL"
        # course_options carries rich metadata for the frontend course picker modal.
        opts = {o["code"]: o for o in s2.json()["course_options"]}
        assert opts["ENG598"]["category"] == "通修课程"
        assert opts["ENG598"]["credits"] is not None


def test_credit_rule_questions_still_light_rule_domain():
    msg = "我们这届通识、通修、专业三类分别要修够多少学分，毕业最低总学分是多少？"
    assert RULE in asked_domains(msg)
    need = semantic_need(msg, [], None)
    assert need is None or need.first_tool != "search_courses"


def test_excluded_course_categories_supports_general_and_major_symmetrically():
    assert excluded_course_categories("推荐几门通识课") == {"专业课程", "通修课程"}
    assert excluded_course_categories("只看通识选修课") == {"专业课程", "通修课程"}
    assert excluded_course_categories("从通修课程里挑两门") == {"专业课程", "通识课程"}
    assert excluded_course_categories("从专业课程里推荐3门") == {"通识课程", "通修课程"}
    assert excluded_course_categories("只看专业课程，不要通识") == {"通识课程", "通修课程"}


def test_search_courses_reads_full_general_catalog_within_tool_size_limit(tmp_path):
    db_path = tmp_path / "general.sqlite"
    initialize_dev(db_path, phase2=True, cohort=2025)
    ctx = SimpleNamespace(
        student_id="workflow-demo",
        session_id="s1",
        request_id="req1",
        curriculum=TARGET_KEY,
        effective_state=[],
        state_version=0,
        current_plan=None,
        profile=SimpleNamespace(cohort=2025),
    )
    with connect(db_path) as db:
        tools = AcademicTools(db, ctx, {}, None, None)
        # Upstream boundary preserved: Planner's tools.courses stays scoped to program courses.
        assert "GED200" not in tools.courses

        # Searching "通识" must NOT be shadowed by single title "政治学通识".
        res = tools.search_courses(Search(queries=["通识"]))
        assert len(res["matches"]) == 10
        assert all(row["category"] == "通识课程" for row in res["matches"])
        assert res["total_matches"] >= 80
        assert res["matched_groups"]

        # ToolExecutor payload must stay safely below MAX_TOOL_CHARS.
        exec_res = ToolExecutor(tools, "我们有哪些通识课？").run(
            ToolCall("c1", "search_courses", {"queries": ["通识课程"]})
        )
        assert exec_res.status == "ok", exec_res.limitation
        assert len(wire(exec_res.wire())) <= MAX_TOOL_CHARS

        # Attribute filtering (必修 / 选修) and module filtering (核心通识) work.
        req_ts = tools.search_courses(Search(queries=["通识必修"]))
        assert req_ts["matches"]
        assert all(row["category"] == "通识课程" and row.get("attribute") == "必修" for row in req_ts["matches"])
        assert any(row["code"] == "GED200" for row in req_ts["matches"])

        req_tx = tools.search_courses(Search(queries=["通修必修"]))
        assert req_tx["matches"]
        assert all(row["category"] == "通修课程" and row.get("attribute") == "必修" for row in req_tx["matches"])

        core_ts = tools.search_courses(Search(queries=["核心通识"]))
        assert core_ts["matches"]
        assert all("核心" in (row.get("group") or "") for row in core_ts["matches"])

        # academic_pathway accepts verified general-ed courses alongside major courses.
        route = tools.academic_pathway(AcademicPathway(
            current_stage="大一打基础",
            goal="数据科学",
            stages=[
                PathStage(
                    title="基础阶段",
                    objective="完成通修数学与编程基础",
                    skills=["编程", "高等数学"],
                    practice="完成基础作业",
                    courses=["GED200", "MAT108", "CMP330"],
                )
            ],
        ))
        stage_codes = {c["code"] for c in route["stages"][0]["courses"]}
        assert {"GED200", "MAT108", "CMP330"} <= stage_codes
        assert route["structured"]["unverified_course_count"] == 0


def test_chat_turn_can_read_general_courses_end_to_end(tmp_path, monkeypatch):
    db_path = tmp_path / "general-chat.sqlite"
    initialize_dev(db_path, phase2=True, cohort=2025)
    for k, v in dict(
        DEV_DB=str(db_path),
        DEV_TOKEN="p" * 32,
        IDENTITY_MODE="isolated-dev",
        AI_MODE="qwen",
        AGENT_PROTOCOL="native",
    ).items():
        monkeypatch.setenv("PATHPILOT_" + k, v)
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "fixture", "fake"))
    monkeypatch.setattr(ProviderConfig, "check_real_call", lambda self: None)

    seen_tool_results = []

    def fake_chat_json(self, messages, *, request_id, stage="", **kw):
        data = json.loads(messages[-1]["content"])
        if stage == "task_decision":
            return ModelResponse(json.dumps({"operation": "public_facts"}), request_id, "fixture", "qwen", "")
        if stage == "answer_review":
            return ModelResponse(
                json.dumps({"keep": list(range(len(data["paragraphs"])))}, ensure_ascii=False),
                request_id, "fixture", "qwen", "",
            )
        return ModelResponse("{}", request_id, "fixture", "qwen", "")

    def fake_chat_tools(self, messages, *, request_id, **kw):
        tool_msgs = [json.loads(m["content"]) for m in messages if m["role"] == "tool"]
        seen_tool_results.extend(tool_msgs)
        assert tool_msgs and tool_msgs[0]["status"] == "ok"
        first = tool_msgs[0]["data"]["matches"][0]
        ref = first["reference"]
        text = f"同届通识课程目录共收录多门课程，例如《{first['name']}》（{first['code']}，{first['credits']:g} 学分）[[{ref}]]。"
        return AgentModelResponse(text, (), request_id, "fixture", None, None, 10, "native")

    monkeypatch.setattr(QwenProvider, "chat_json", fake_chat_json)
    monkeypatch.setattr(QwenProvider, "chat_tools", fake_chat_tools)

    headers = {"Authorization": "Bearer " + "p" * 32}
    with TestClient(app, headers=headers) as client:
        sid = client.post("/sessions").json()["session_id"]
        res = client.post(
            "/chat/turn",
            json={"session_id": sid, "message": "我们有哪些通识课？"},
            headers={"X-State-Version": "0", "accept": "application/x-ndjson"},
        )
        assert res.status_code == 200, res.text
        event = json.loads(res.text.strip().splitlines()[-1])
        answer = event["result"]["message"]
        assert seen_tool_results
        assert seen_tool_results[0]["data"]["total_matches"] >= 80
        assert "国家安全教育" in answer or "GED200" in answer

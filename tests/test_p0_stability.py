"""Synthetic-only business boundary replays."""
import json
from time import monotonic
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient
from ai.agent_protocol import ToolCall
from ai.provider import ModelResponse, ProviderConfig, QwenProvider
from backend.app import academic_memory as hints
from backend.app.business_http import app, initialize_dev
from backend.app.db.connection import connect
from backend.app.db.transactions import transaction
from backend.app.personal_workspace import _scope
from backend.app.decision_state import session_limits, memory_operation
from backend.app.native_runtime import (ToolExecutor, policy_question, policy_explanation,
    explicit_preference_save, evidence_decision)


@pytest.mark.parametrize("text,tool", [
    ("《数据库系统与前沿技术》有多少学分？","search_courses"),
    ("我学Java有什么好办法？",None), ("Java里怎么读取文件？",None),
    ("你之前记住了我什么长期偏好？","confirmed_preferences"),
    ("下学期请给我一版选课方案","plan_semester"),
    ("我的毕业学分还差多少学分？","credit_audit"),
    ("请推荐几门课程","recommend_courses"),
])
def test_recover_without_unrelated_policy(text,tool):
    assert not policy_question(text)
    for payload in ("{}", '{"operation":"bogus"}', "not json"):
        provider = NS(chat_json=lambda *a,**k:NS(content=payload))
        need,_ = evidence_decision(provider,text,[],"r",monotonic()+25,trace={})
        assert need and need.first_tool == tool


@pytest.mark.parametrize("text,op", [
    ("你还记得我让你记住的长期偏好吗？","read"),
    ("我不希望你记住我以后的选课偏好。","refuse"),
    ("请不要保存我的长期偏好","refuse"),
    ("别删除我保存的偏好","refuse"),
    ("我的长期偏好保持不变，重新规划","unchanged"),
    ("假设以后我喜欢早课，请记住","temporary"),
])
def test_no_candidate(text,op):
    assert memory_operation(text)==op and not explicit_preference_save(text)
    call=ToolCall("x","propose_action",{"kind":"MEMORY_CANDIDATE"})
    assert ToolExecutor(NS(key=None),text).run(call).status!="ok"
    assert not hints.asserted("goal",text,text)


@pytest.mark.parametrize("text,bounds", [
    ("最多修十二学分",{"max_credits":12}),
    ("这次别超过12个学分",{"max_credits":12}),
    ("至少修九点五个学分",{"min_credits":9.5}),
    ("平常尽量15学分，下学期控制在十到十二学分",{"min_credits":10,"max_credits":12}),
    ("下学期固定十二点五学分",{"min_credits":12.5,"max_credits":12.5}),
    ("本学期最多九学分，下学期至少十学分，下下学期最多八学分",{"min_credits":10}),
    ("假设我下学期只修十学分",{}), ("最多修十二个学分可以吗",{}),
    ("平时尽量十五学分",{}),
])
def test_bounds_override_model(text,bounds):
    assert session_limits(text,{})==bounds
    call=ToolCall("x","plan_semester",{"max_credits":22,"min_credits":2})
    assert ToolExecutor(NS(state={}),text).arguments(call)==bounds


def test_revoke_single_side():
    bounds=session_limits("至少修十个学分，最多十二学分",{})
    assert session_limits("取消刚才的上限，长期偏好保持不变，重新规划",bounds)=={"min_credits":10}
    assert hints.safe_value("credits","平常尽量十五点五个学分")=="15.5学分"


@pytest.mark.parametrize("source,wrong", [
    ("绩点不低于2.0","绩点不高于2.0"), ("学生必须申请","学生可以申请"),
    ("禁止重修","允许重修"), ("未满足毕业条件","满足毕业条件"),
    ("毕业条件为通过考试","学位授予条件为通过考试"),
    ("适用于2024级本科生","适用于2025级本科生"),
    ("适用于本科生","适用于研究生"),
])
def test_fact_is_bound_to_one_clause(source,wrong):
    rows=[{"excerpt":source+"。","status":"已核实"},{"excerpt":"2025级另行通知。"}]
    assert policy_explanation(source+"。"+wrong+"。",rows)==source+"。"
    assert not policy_explanation("目前有效。",[{"status":"历史原件","excerpt":"目前有效。"}])


def test_cross_session_update_erasure(tmp_path):
    path=tmp_path/"h.sqlite"
    initialize_dev(path,phase2=True)
    with connect(path) as db, transaction(db,immediate=True):
        student="workflow-demo"
        fk,key,_=_scope(db,student)
        db.execute("INSERT INTO hint_settings VALUES (?,1,1)",(student,))
        for revision,goal in enumerate(("统计","编程",""),1):
            hints.apply(db,student,fk,revision,{"goal":(goal,1)},"fixture")
            context=NS(student_id=student,curriculum=key,session_id=str(revision),request_id="r")
            result=hints.prepare(db,None,context,"你还记得我让你记住的长期偏好吗？")
            assert result["selected"].get("goal","")==goal
            assert ("goal" in result["erased"]) == (not goal)


def test_isolated_followup_and_restoration(tmp_path,monkeypatch):
    path=tmp_path/"scope.sqlite"
    initialize_dev(path,phase2=True)
    for k,v in dict(DEV_DB=str(path),DEV_TOKEN="x"*32,IDENTITY_MODE="isolated-dev",
                    AI_MODE="qwen",AGENT_PROTOCOL="native").items():
        monkeypatch.setenv("PATHPILOT_"+k,v)
    monkeypatch.setattr(ProviderConfig,"from_env",lambda:ProviderConfig("http://unused","fixture","fake"))
    monkeypatch.setattr(ProviderConfig,"check_real_call",lambda self:None)
    goals=[]
    def model(self,messages,*,request_id,**kw):
        data=json.loads(messages[-1]["content"])
        if "recorded_courses" in data:
            goals.append(data["goal"])
            term="数据库" if len(goals)==1 else "算法"
            answer={"objectives":[{"skill":term,"domains":[term],"terms":[term],"weight":"core"}]}
        elif "顺序" in data["question"]:
            answer={"operation":"sequence"}
        elif "方案" in data["question"]:
            answer={"deliverable":"semester","action_quote":"生成选课方案","plan":{"max_credits":25}}
        else:
            answer={"operation":"recommend_courses","count":2}
            if "假设" in data["question"]:
                assert "数据库" not in json.dumps(data,ensure_ascii=False)
                answer.update(target_scope="hypothetical",topic_quote="算法研究")
            else:
                answer.update(goal_quote="数据库开发")
        return ModelResponse(json.dumps(answer,ensure_ascii=False),request_id,"fixture","qwen","")
    monkeypatch.setattr(QwenProvider,"chat_json",model)
    monkeypatch.setattr(QwenProvider,"chat_tools",lambda *a,**k:pytest.fail("unexpected model request"))
    with TestClient(app,headers={"Authorization":"Bearer "+"x"*32,"X-State-Version":"0"}) as client:
        sid=client.post("/sessions").json()["session_id"]
        def ask(text):
            response=client.post("/chat/turn",json={"session_id":sid,"message":text},
                                 headers={"accept":"application/x-ndjson"})
            event=json.loads(response.text.strip().splitlines()[-1])
            assert "result" in event,event
            return event
        def codes(event):
            rows=event["cards"]["recommend_courses"]["recommendations"]
            assert rows
            return {r["course"]["code"] for r in rows}
        actual=codes(ask("我的目标是数据库开发，推荐两门课程"))
        alt=codes(ask("假设方向换成算法研究，推荐两门课程"))
        assert alt!=actual
        assert codes(ask("那这几门按什么顺序学？"))==alt
        assert codes(ask("回到原目标，之前几门按什么顺序学？"))==actual
        plan=ask("本学期最多八学分，下学期十到十二个学分，请生成选课方案")
        assert plan["cards"]["basis"]["bounds"]=={"min_credits":10,"max_credits":12}
        candidates=plan["result"]["planning"]["plan_candidates"]
        assert candidates and all(10<=r["total_credits"]<=12 for r in candidates)
        assert len(goals)==2


def test_provider_timeout_preserves_policy_and_read_scope():
    def timeout(*a,**kw):
        raise TimeoutError()
    for text,tool in [("学校的推免选拔细则有哪些规定？","search_policies"),
                      ("我上次让你记住了什么？","confirmed_preferences"),
                      ("假设改为十二学分","simulate_plan")]:
        need,_=evidence_decision(NS(chat_json=timeout),text,[],"r",monotonic()+25,trace={})
        assert need.first_read(text,[]).name==tool


def test_policy_reference_cannot_be_swapped():
    rows=[{"excerpt":"本科生必须申请。","reference":"r:1"},
          {"excerpt":"研究生可以申请。","reference":"r:2"}]
    assert not policy_explanation("本科生必须申请[[r:2]]。",rows)
    assert policy_explanation("本科生必须申请[[r:1]]。",rows)


def test_public_course_cannot_enter_solver_from_recommendation():
    from backend.app.agent_tools import AcademicTools, Plan
    scope=NS(plan=None,staged=True,planning=lambda *a:pytest.fail("ineligible course reached solver"),
             courses={"A":{}},state={},personal_records=[
                 NS(course_code="A",source_type="USER_DECLARED",completion_status="IN_PROGRESS")])
    assert not AcademicTools.run_planner(scope,Plan(required_courses=["A"]))["available"]
    assert not AcademicTools.run_planner(scope,Plan(required_courses=["PUBLIC"]))["available"]


@pytest.mark.parametrize("enabled",[0,1])
def test_manual_preference_still_requires_authorization(tmp_path,monkeypatch,enabled):
    path=tmp_path/"consent.sqlite"
    initialize_dev(path,phase2=True)
    with connect(path) as db, transaction(db,immediate=True):
        db.execute("INSERT INTO hint_settings VALUES (?,?,1)",("workflow-demo",enabled))
    for k,v in dict(DEV_DB=str(path),DEV_TOKEN="x"*32,IDENTITY_MODE="isolated-dev",
                    AI_MODE="qwen",AGENT_PROTOCOL="native").items():
        monkeypatch.setenv("PATHPILOT_"+k,v)
    monkeypatch.setattr(ProviderConfig,"from_env",lambda:ProviderConfig("http://unused","fixture","fake"))
    monkeypatch.setattr(ProviderConfig,"check_real_call",lambda self:None)
    def model(self,messages,*,request_id,**kw):
        return ModelResponse('{"deliverable":"confirmed_preferences"}',request_id,"fixture","qwen","")
    monkeypatch.setattr(QwenProvider,"chat_json",model)
    monkeypatch.setattr(QwenProvider,"chat_tools",lambda *a,**k:pytest.fail("unexpected model request"))
    with TestClient(app,headers={"Authorization":"Bearer "+"x"*32,"X-State-Version":"0"}) as client:
        sid=client.post("/sessions").json()["session_id"]
        client.post("/chat/turn",json={"session_id":sid,"message":"以后每学期尽量修十五学分，请记住这个长期偏好。"},
                    headers={"accept":"application/x-ndjson"})
        saved=client.get("/sessions/"+sid).json()
        assert saved["state_version"]==0
        assert saved["memory_authorization"]["target_id"]==saved["memories"][0]["memory_id"]
        assert saved["memories"][0]["status"]=="pending"

"""Profile → verified tool receipt → planning and scenario boundaries."""
import json
from time import monotonic
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from ai.provider import ModelResponse, ProviderConfig, QwenProvider
from backend.app.business_http import app, initialize_dev
from backend.app.native_runtime import decode_dependency, evidence_decision
from backend.app.recommendation_task import parse_objectives, reusable_skills


@pytest.mark.parametrize("delivery", ["advice","catalog","pathway","semester","audit","risk","simulation"])
def test_primary_delivery_cannot_be_promoted_by_contradictory_modifier(delivery):
    decision, _ = decode_dependency(json.dumps(dict(deliverable=delivery,recommendation="explain")), {})
    assert decision.recommendation == "none"
    assert decision.requires_workspace == (delivery != "advice")
    assert decision.needs_semester_plan == (delivery == "semester")


@pytest.mark.parametrize("op,delivery,tool", [
    ("advice","advice",None), ("records","records","student_records"),
    ("confirmed_preferences","confirmed_preferences","confirmed_preferences"),
    ("public_facts","catalog",None), ("personal_credit_audit","audit","credit_audit"),
    ("student_records","records","student_records"), ("recommend_courses","selection","recommend_courses"),
    ("draft","draft",None), ("new","selection","recommend_courses"),
    ("replace","selection","recommend_courses"), ("sequence","selection","recommend_courses"),
    ("pathway","pathway",None), ("refresh","selection","recommend_courses"),
])
def test_single_operation_contract(op, delivery, tool):
    raw = dict(operation=op, target_scope="hypothetical" if op=="refresh" else "actual")
    trace = {}
    model = SimpleNamespace(chat_json=lambda *a,**kw:SimpleNamespace(content=json.dumps(raw)))
    need, _ = evidence_decision(model,"对比各方案",[],"r",monotonic()+30,
                                prior={"items":[{"name":"目录项目","code":"A101"}]},trace=trace)
    assert trace["deliverable"]==delivery and need.first_tool==tool
    assert need.reuse == (op in {"replace","sequence"})
    assert trace["targetScope"]==raw["target_scope"] and not trace.get("decisionError")


def test_replacing_one_slot_does_not_request_a_one_item_result():
    data = dict(operation="replace", positions=[2], count=1)
    model = SimpleNamespace(chat_json=lambda *a,**kw: SimpleNamespace(content=json.dumps(data)))
    prior = {"items":[{"code":f"A{i}", "name":f"甲{i}"} for i in range(3)]}
    need, _ = evidence_decision(model,"换一门",[],"r",monotonic()+30,prior=prior)
    assert need.limit==3 and need.positions==[2] and need.reuse


def test_credit_string_only_applies_when_grounded():
    model = SimpleNamespace(chat_json=lambda *a,**kw: SimpleNamespace(
        content=json.dumps(dict(operation="simulate_plan",scenario_target="13.5 学分"))))
    need, _ = evidence_decision(model,"模拟13.5学分",[],"r",monotonic()+30)
    assert need.first_read("模拟13.5学分",[]).arguments=={"target_credits":13.5}
    assert need.first_read("模拟15学分",[]) is None


def test_catalog_expansion_is_indirect_and_keeps_skill_and_background():
    from backend.app.recommendation_task import add_catalog_domains, recall
    raw = [{"skill":"资料组织","domains":["图书馆学"],"terms":["元数据"],"weight":"core"}]
    rows = parse_objectives(json.dumps(raw),{"valid":0,"compat":False})
    candidate = rows[0].model_copy(update={"domains":["信息检索","编造领域","工具"]})
    catalog = {"A":{"name":"信息检索与利用"}}
    assert not recall(catalog,rows)[0]
    assert add_catalog_domains(rows,[candidate],["信息检索与利用"])==1
    assert rows[0].domains==["图书馆学","信息检索"] and rows[0].weight=="core"
    assert recall(catalog,rows)[0][0]["A"]==("domain","信息检索","name")


def test_sequence_uses_published_terms_when_prior_order_was_echoed():
    from backend.app.recommendation_task import select_prior
    catalog={"C":{"name":"乙","suggested_term":4},"B":{"name":"甲","suggested_term":1}}
    items=[{"code":code,"name":row["name"]} for code,row in catalog.items()]
    scope=SimpleNamespace(operation="sequence",positions=[1,2],previous_advice={"items":items},previous_rows=catalog)
    assert select_prior(scope,catalog,{})==["B","C"]
    assert select_prior(scope,catalog,{"B":"IN_PROGRESS"})==["C"]


def test_misplaced_tools_do_not_count_as_knowledge_domains():
    rows = parse_objectives(json.dumps({"objectives":[dict(skill="服务开发",weight="core",
        domains=["API","工具","Spring Boot"],terms=["HTTP"])]}), {"valid":0,"compat":False})
    assert rows and not rows[0].domains
    assert "Spring Boot" in rows[0].terms and not reusable_skills(rows,"目标",{})


def test_term_bound_and_counterfactual_are_different_scopes():
    data = dict(operation="semester", target_scope="temporary", action_quote="重新安排课程",
                plan={"target_credits":11})
    model = SimpleNamespace(chat_json=lambda *a,**kw: SimpleNamespace(content=json.dumps(data)))
    for prefix, expected in [("最多11学分，", "plan_semester"), ("假设目标改为11学分，", "simulate_plan")]:
        trace = {}
        text = prefix + data["action_quote"]
        need,_ = evidence_decision(model,text,[],"r",monotonic()+30,
                                   profile={"session_limits":{"max_credits":11}}, trace=trace)
        assert need.first_read(text,[]).name == expected
        if expected=="plan_semester":
            assert trace["targetScope"]=="actual"


def test_general_load_statement_cannot_become_a_semester_plan_by_quoting_it():
    data = dict(operation="plan_semester", action_quote="修18学分")
    model = SimpleNamespace(chat_json=lambda *a,**kw: SimpleNamespace(content=json.dumps(data)))
    need, _ = evidence_decision(model,"我每学期希望尽量修18学分",[],"r",monotonic()+30,
                                profile={"credits":"18学分"})
    assert not need.first_tool and need.deliverable=="advice"


def test_unquoted_solver_operation_is_not_preexecuted():
    model = SimpleNamespace(chat_json=lambda *a,**kw: SimpleNamespace(content='{"deliverable":"semester"}'))
    need, _ = evidence_decision(model, "每学期负担轻一点", [], "r", monotonic()+30)
    assert need.first_read("每学期负担轻一点", []) is None


def test_real_stream_checks_personal_snapshot_before_matching_and_planning(tmp_path, monkeypatch):
    db = tmp_path/"turn.sqlite"
    initialize_dev(db, phase2=True)
    for name,value in {"DEV_DB":str(db),"DEV_TOKEN":"x"*32,"IDENTITY_MODE":"isolated-dev",
                       "AI_MODE":"qwen","AGENT_PROTOCOL":"native"}.items():
        monkeypatch.setenv("PATHPILOT_"+name,value)
    monkeypatch.setattr(ProviderConfig,"from_env",lambda: ProviderConfig("http://unused","fixture","fake"))
    monkeypatch.setattr(ProviderConfig,"check_real_call",lambda self:None)

    def json_reply(self,messages,*,request_id,**kwargs):
        data = json.loads(messages[-1]["content"])
        if "recorded_courses" in data:
            assert data["goal"]=="数据分析"
            answer = {"objectives":[{"skill":"数据分析","domains":["数据库系统"],"terms":["数据库"],"weight":"core"}]}
        elif "模拟" in data["question"]:
            answer = {"deliverable":"simulation","scenario_target":9}
        else:
            answer = {"deliverable":"semester","action_quote":"生成修读组合","goal_quote":"数据分析",
                      "plan":{"max_credits":22}}
        return ModelResponse(json.dumps(answer,ensure_ascii=False),request_id,"fixture","qwen","")

    monkeypatch.setattr(QwenProvider,"chat_json",json_reply)
    monkeypatch.setattr(QwenProvider,"chat_tools",lambda *a,**kw:pytest.fail("Unexpected extra synthesis"))
    with TestClient(app,headers={"Authorization":"Bearer "+"x"*32,"X-State-Version":"0"}) as client:
        session = client.post("/sessions").json()["session_id"]

        def ask(message):
            response = client.post("/chat/turn",json={"session_id":session,"message":message},
                                   headers={"accept":"application/x-ndjson"})
            event = json.loads(response.text.strip().splitlines()[-1])
            assert "result" in event,event
            return event["cards"],event["result"]["planning"]

        cards, plan = ask("我的目标是数据分析，下学期最多12学分，请生成修读组合。")
        assert cards["tools"]==["credit_audit: ok","recommend_courses: ok","plan_semester: ok","academic_risk: ok"]
        assert cards["goal_courses"] and cards["basis"]["bounds"]=={"max_credits":12}
        assert cards["academic_risk"]["record_status"]=="MISSING" and "实际已获学分未知" in cards["answer"]
        assert plan["plan_candidates"] and not plan["is_simulated"]
        credits = {r["code"]:r["credits"] for r in cards["planCourses"]}
        for candidate, detail in zip(plan["plan_candidates"],cards["basis"]["candidates"],strict=True):
            assert candidate["candidate_id"]==detail["id"]
            assert sum(credits[c] for c in candidate["course_codes"])==candidate["total_credits"]<=12
            assert set(detail["goal_hits"])==set(candidate["course_codes"]) & set(cards["goal_courses"])
        before = client.get("/sessions/"+session).json()
        second, simulated = ask("请模拟改为9学分。")
        assert second["tools"]==["simulate_plan: ok"] and simulated["is_simulated"]
        assert second["basis"]["bounds"]==cards["basis"]["bounds"]
        after = client.get("/sessions/"+session).json()
        assert before["result"]==after["result"] and before["state_version"]==after["state_version"]

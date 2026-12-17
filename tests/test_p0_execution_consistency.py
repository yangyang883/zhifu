"""P0 第一轮：任务语义识别与真实业务执行一致性的针对性回归。

只调用确定性产品函数，不请求模型、不写数据库。覆盖：
同词不同上下文、旧业务对象与新需求冲突、缺有效回执、硬约束重算。
"""
import json
from types import SimpleNamespace
from time import monotonic

import pytest

from backend.app import decision_state as ds
from backend.app import native_runtime as nr
from backend.app.agent_tools import Details, Plan


S1_T1 = "我在人工智能专业念大二，成绩中等，但一直没想清楚将来偏算法还是偏应用。能不能结合我们专业的课程设置，帮我看看两条路线各自会用到哪些课？"
S1_T6 = "聊到这儿，把我告诉过你的个人情况整理一遍，别加我没说过的内容。"
S2_T4 = "我这学期能投入的时间比较碎，想选负担轻一点的课，从本专业里挑三门给我。"
S2_T5 = "你挑的这三门里，有没有两门在内容上其实是重叠的？说说差别。"
S3_T4 = "这学期我还要去实习，课时得压一压，改成上限 10 学分重新排一版。"
S3_T5 = "假如把新方案里学分最高的那门换成同方向的另一门，结果会变多少？"
PRIOR = {"items": [{"code": "BDT209", "name": "数据结构与算法分析"},
                   {"code": "BDT214", "name": "数据库系统与前沿技术"}]}


def fake_provider(raw):
    return SimpleNamespace(chat_json=lambda *a, **kw: SimpleNamespace(content=json.dumps(raw, ensure_ascii=False)),
                           model="test", config=SimpleNamespace(model="test"))


# 1. 相同词语在不同上下文下的任务判断
@pytest.mark.parametrize("text,degree,compare", [
    ("我这学期能投入的时间比较碎，想选负担轻一点的课", True, False),
    ("你挑的这三门里，有没有两门在内容上其实是重叠的？说说差别。", False, True),
    ("这 5 门里哪几门跟后端开发关联比较弱？为什么？", False, False),
    ("比较一下第 2 门和第 4 门，哪个更适合先学？", False, True),
])
def test_same_word_different_context(text, degree, compare):
    assert ds.degree_expression(text) is degree
    assert nr.object_comparison(text) is compare


def test_consultation_not_catalog():
    assert ds.consultation_intent(S1_T1) and ds.consultation_intent(S1_T6)
    assert not ds.consultation_intent("对比各方案")
    assert not ds.consultation_intent(S3_T4)
    assert not ds.consultation_intent(S2_T4)


def test_unreferenced_selection_becomes_consultation():
    d, _ = nr.decode_dependency(json.dumps({"operation": "compare"}), {}, has_prior=False, message=S1_T1)
    assert d.deliverable == "advice" and d.recommendation == "none"


def test_explicit_catalog_operation_not_downgraded():
    need, _ = nr.evidence_decision(fake_provider({"operation": "public_facts"}),
                                   "对比各方案", [], "r", monotonic() + 30,
                                   prior=PRIOR, trace={})
    assert need.deliverable == "catalog"


def test_personal_summary_stays_consultation():
    trace = {}
    need, _ = nr.evidence_decision(fake_provider({"operation": "public_facts"}),
                                   S1_T6, [], "r", monotonic() + 30, trace=trace)
    assert need.deliverable == "advice" and need.first_tool is None
    assert trace["decisionBasis"] == "个人总结/方向探索不转成目录查询"


# 2. 旧业务对象与新需求冲突
def test_snapshot_does_not_capture_new_selection():
    assert nr.followup_on_prior(S2_T4, PRIOR)[0] is None
    assert ds.new_object_request(S2_T4)
    assert nr.followup_on_prior(S2_T5, PRIOR)[0] == "compare"
    assert not ds.new_object_request(S2_T5)


def test_new_selection_reaches_recommendation_tool():
    need, _ = nr.evidence_decision(fake_provider({"operation": "recommend_courses", "count": 3}),
                                   S2_T4, [], "r", monotonic() + 30, prior=PRIOR, trace={})
    assert need.first_tool == "recommend_courses" and need.recommendation == "new"
    assert need.limit == 3


def test_weak_relation_keeps_lower_operation():
    assert nr.followup_on_prior("这 5 门里哪几门跟后端开发关联比较弱？为什么？", PRIOR)[0] == "lower"


# 3. 调整硬约束并明确重算必须真正进入 planner
def test_bound_with_reoperation_is_a_solver_turn():
    assert ds.reoperation(S3_T4)
    assert ds.session_limits(S3_T4, {}) == {"max_credits": 10.0}
    need = nr.semantic_need(S3_T4, [], None)
    assert need.deliverable == "semester" and need.first_tool == "plan_semester"
    assert nr.semantic_need("最多修十二学分", [], None) is None
    assert ds.session_limits("本学期最多九学分，下学期至少十学分，下下学期最多八学分", {}) == {"min_credits": 10}


def test_receipt_call_for_solver_is_bounded_and_grounded():
    scope = SimpleNamespace(key=object(), isolated=False)
    executor = SimpleNamespace(available={"plan_semester": object()})
    need = nr.semantic_need(S3_T4, [], None)
    call = nr.deterministic_receipt_call(need, S3_T4, scope, [], {"targetScope": "actual"},
                                         executor, monotonic() + 30)
    assert call is not None and call.name == "plan_semester"
    assert nr.deterministic_receipt_call(need, S3_T4, scope, [], {"targetScope": "actual"},
                                         executor, monotonic() + 2) is None


# 4. 必要工具缺少回执：六阶段与真实回执判定
def test_trace_task_is_not_a_receipt():
    need = nr.EvidenceNeed(requires_workspace=True, deliverable="simulation", first_tool="simulate_plan")
    exec6 = nr.business_execution(need, {"task": "simulate_plan"}, [], None, "我会帮你模拟一下")
    assert exec6["identified"] and exec6["prepared"]
    assert not exec6["called"] and not exec6["succeeded"]
    assert not exec6["effective"] and not exec6["delivered"]


@pytest.mark.parametrize("row,ok", [
    ({"tool": "simulate_plan", "status": "ok", "data": {"plan_candidates": [{"label": "A"}], "planning_status": "OK"}}, True),
    ({"tool": "simulate_plan", "status": "ok", "data": {"available": False}}, False),
    ({"tool": "simulate_plan", "status": "failed", "data": {"plan_candidates": []}}, False),
    ({"tool": "simulate_plan", "status": "ok", "data": {}}, False),
])
def test_effective_receipt_requires_result(row, ok):
    assert nr.effective_receipt(row) is ok


def test_execution_reaches_delivery_only_with_effective_receipt():
    need = nr.EvidenceNeed(requires_workspace=True, deliverable="simulation", first_tool="simulate_plan")
    rows = [{"tool": "simulate_plan", "status": "ok",
             "data": {"plan_candidates": [{"label": "A"}], "planning_status": "OK"}}]
    trace = {"publication": "not_requested"}
    exec6 = nr.business_execution(need, trace, rows, None, "已运行本轮情景模拟")
    assert all(exec6[k] for k in ("identified", "prepared", "called", "succeeded", "effective", "delivered"))
    assert not nr.business_execution(need, trace, rows, None, "")["delivered"]


def test_simulation_receipt_call_needs_deterministic_parameters():
    scope = SimpleNamespace(key=object(), isolated=True)
    executor = SimpleNamespace(available={"simulate_plan": object()})
    need = nr.EvidenceNeed(requires_workspace=True, deliverable="simulation", first_tool="simulate_plan")
    assert nr.deterministic_receipt_call(need, S3_T5, scope, [], {}, executor, monotonic() + 30) is None
    need2 = nr.EvidenceNeed(requires_workspace=True, deliverable="simulation",
                            first_tool="simulate_plan", scenario_target=14.0)
    call = nr.deterministic_receipt_call(need2, S3_T5, scope, [], {}, executor, monotonic() + 30)
    assert call is not None and call.arguments == {"target_credits": 14.0}
    assert nr._receipt_arguments(need, S3_T5, scope, "simulate_plan") is None or isinstance(
        nr._receipt_arguments(need, S3_T5, scope, "simulate_plan"), dict)


def test_hypothetical_never_gets_real_solver_receipt_call():
    scope = SimpleNamespace(key=object(), isolated=True)
    executor = SimpleNamespace(available={"plan_semester": object()})
    need = nr.EvidenceNeed(requires_workspace=True, deliverable="semester", first_tool="plan_semester", plan=Plan())
    assert nr.deterministic_receipt_call(need, "假设重新排一版", scope, [],
                                         {"targetScope": "hypothetical"}, executor, monotonic() + 30) is None

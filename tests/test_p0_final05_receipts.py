"""FINAL-05 风险二：发布门禁、六阶段执行与确定性补调共用同一回执语义。

区分工具未执行/执行失败/结果不可用/正常无解/正常无匹配/有效候选/有效官方证据；
已执行过的工具不得因结果不可用被自动重试（避免写入副作用与无意义重复调用）。
"""
from time import monotonic
from types import SimpleNamespace

import pytest

from backend.app import native_runtime as nr


def row(tool, data, status="ok"):
    return {"tool": tool, "status": status, "data": data, "covers": ""}


def need_for(tool):
    return SimpleNamespace(first_tool=tool, deliverable="audit", plan=None,
                           scenario_target=None, queries=[])


def execution(tool, results):
    need = need_for(tool)
    return nr.business_execution(need, {"attempted": True, "task": "t", "required": False,
                                        "publication": "published"}, results, final="回答")


CASES = [
    ("未执行", "credit_audit", [], False),
    ("执行失败", "credit_audit", [row("credit_audit", {}, "error")], False),
    ("available=False", "credit_audit", [row("credit_audit", {"available": False})], False),
    ("空推荐", "recommend_courses", [row("recommend_courses", {"recommendations": []})], False),
    ("空规划候选", "plan_semester",
     [row("plan_semester", {"plan_candidates": [], "warnings": [], "infeasibility": None})], False),
    ("只有warnings", "plan_semester",
     [row("plan_semester", {"plan_candidates": [], "warnings": ["目录不完整"], "infeasibility": None})], True),
    ("真实不可行证明", "plan_semester",
     [row("plan_semester", {"plan_candidates": [], "warnings": [], "infeasibility": {"reason": "无组合"}})], True),
    ("无匹配课程", "search_courses",
     [row("search_courses", {"matches": [], "groups": [], "coverage": "COMPLETE"})], True),
    ("无对应证据", "search_rules", [row("search_rules", {"matches": []})], True),
    ("有效候选", "plan_semester", [row("plan_semester", {"plan_candidates": [{"label": "A"}]})], True),
    ("有效官方证据", "search_policies", [row("search_policies", {"matches": [{"text": "规则"}]})], True),
]


@pytest.mark.parametrize("name,tool,results,effective", CASES)
def test_publication_boundary_matches_execution(name, tool, results, effective):
    assert nr.receipt_satisfies(tool, results) is effective
    assert execution(tool, results)["effective"] is effective
    assert execution(tool, results)["delivered"] is effective


def test_trace_task_alone_is_not_a_receipt():
    need = nr.EvidenceNeed(requires_workspace=True, deliverable="simulation", first_tool="simulate_plan")
    state = nr.business_execution(need, {"task": "simulate_plan", "attempted": True}, [], final="我会模拟")
    assert state["identified"] and state["prepared"]
    assert not state["called"] and not state["effective"] and not state["delivered"]


def test_rule_read_is_official_catalog_evidence():
    rules = row("search_rules", {"matches": [{"description": "实践教学学分要求：28 学分"}]})
    assert nr.receipt_satisfies("search_courses", [rules])
    assert not nr.receipt_satisfies("credit_audit", [rules])


RECHECK_TOOLS = ["credit_audit", "recommend_courses", "plan_semester", "search_courses"]


@pytest.mark.parametrize("tool", RECHECK_TOOLS)
def test_never_retries_a_tool_that_already_ran(tool):
    executor = SimpleNamespace(available=set(RECHECK_TOOLS))
    scope = SimpleNamespace(key="k", isolated=False, scenario=None, plan=None)
    deadline = monotonic() + 100
    # Only tools with deterministically constructible arguments may be called.
    if tool in {"credit_audit", "search_courses"}:
        fresh = nr.deterministic_receipt_call(need_for(tool), "msg", scope, [],
                                              {"decision": "x"}, executor, deadline)
        assert fresh is not None and fresh.name == tool
    for status in ("ok", "error"):
        call = nr.deterministic_receipt_call(need_for(tool), "msg", scope,
                                             [row(tool, {"available": False}, status)],
                                             {"decision": "x"}, executor, deadline)
        assert call is None, f"{tool} must not be retried after status={status}"


@pytest.mark.parametrize("tool,data", [
    ("plan_semester", {"plan_candidates": [], "warnings": ["目录不完整"], "infeasibility": None}),
    ("plan_semester", {"plan_candidates": [], "warnings": [], "infeasibility": {"reason": "无组合"}}),
    ("search_courses", {"matches": [], "groups": [], "coverage": "COMPLETE"}),
])
def test_normal_no_solution_and_no_match_do_not_trigger_recheck(tool, data):
    executor = SimpleNamespace(available={tool})
    scope = SimpleNamespace(key="k", isolated=False, scenario=None, plan=None)
    call = nr.deterministic_receipt_call(need_for(tool), "msg", scope, [row(tool, data)],
                                         {"decision": "x"}, executor, monotonic() + 100)
    assert call is None

"""P0-FINAL-03: answer completeness, fact consistency and business explanation.

These checks are offline and deterministic: they exercise the same decision,
aggregation and projection helpers used by the real native agent, without any
model call or persisted student state.
"""
from time import monotonic
from types import SimpleNamespace

import pytest

from backend.app.business_http import TARGET_KEY
from backend.app.native_facts import NativeFacts
from backend.app.native_runtime import (
    business_execution, compound_receipt_calls, compound_request,
    compound_subtask_answer, formal_plan_status_answer, plan_goal_explanation,
    quoted_topics, receipt_satisfies, verified_rule_answer, _SOFT_TARGET,
)
from backend.app.answer_coverage import _NAME_CONDITION, supplement_answer

KEY = TARGET_KEY.model_dump()
PDF = {"verification": "verified", "file": "official.pdf", "page": 4}


def row(name, data, key=KEY):
    return {"status": "ok", "tool": name, "curriculum": key, "data": data}


def course(code, name, credits, ref="turn:1", **extra):
    return {"code": code, "name": name, "credits": credits, "category": "专业课程",
            "evidence": PDF, "reference": ref, **extra}


def lookup_result(rows, ref="turn:1"):
    return {"tool": "search_courses", "status": "ok", "covers": "",
            "data": {"matches": rows}, "evidence_ids": {row["reference"] for row in rows}}


# --- compound turns -------------------------------------------------------

@pytest.mark.parametrize("message", [
    "顺带查一下『管理信息系统』有没有列出先修课，再帮我挑两门跟数据分析沾边的选修。",
    "先帮我推荐三门课，另外说明一下学习顺序。",
    "把上学期没过的课列出来，同时给一份下学期的组合。",
    "查一下《数据库系统》的先修，并推荐两门与数据分析相关的选修课。",
])
def test_compound_turn_is_recognized(message):
    assert compound_request(message)


@pytest.mark.parametrize("message", [
    "帮我查一下『数据结构』的学分。",
    "毕业审核里对实践教学这块是怎么卡的？依据哪份文件？",
    "给我排一版下学期的课程组合，目标 15 学分上下。",
])
def test_single_ask_is_not_compound(message):
    assert not compound_request(message)


def test_compound_missing_subtask_gets_one_deterministic_lookup():
    message = "顺带查一下『管理信息系统』有没有列出先修课，再帮我挑两门跟数据分析沾边的选修。"
    scope = SimpleNamespace(key=KEY, lookup_courses={"CMP126": course("CMP126", "信息管理概论", 2)})
    executor = SimpleNamespace(available={"course_details", "search_courses"})
    calls = compound_receipt_calls(message, scope, [], executor, monotonic() + 100)
    assert len(calls) == 1 and calls[0].name == "search_courses"
    assert calls[0].arguments == {"queries": ["管理信息系统"]}
    # Already answered: no second lookup, no extra model call.
    assert compound_receipt_calls(message, scope, [row("course_details", {"courses": [], "known_relations": []})],
                                  executor, monotonic() + 100) == []
    assert compound_receipt_calls(message, scope, [], executor, monotonic() + 1) == []
    assert quoted_topics(message) == ["管理信息系统"]


def test_exact_course_code_lookup_is_preferred():
    message = "顺便查一下《数据库系统》有没有列出先修课，另外挑两门选修。"
    scope = SimpleNamespace(key=KEY, lookup_courses={"CMP252": course("CMP252", "数据库系统", 3)})
    executor = SimpleNamespace(available={"course_details", "search_courses"})
    calls = compound_receipt_calls(message, scope, [], executor, monotonic() + 100)
    assert len(calls) == 1 and calls[0].name == "course_details"
    assert calls[0].arguments == {"codes": ["CMP252"]}


def test_prerequisite_subtask_answer_only_reports_verified_state():
    message = "顺带查一下『管理信息系统』有没有列出先修课，再帮我挑两门跟数据分析沾边的选修。"
    no_record = compound_subtask_answer(message, [lookup_result([course("CMP126", "信息管理概论", 2)])])
    assert "未核实" in no_record and "不能解释为没有先修要求" in no_record
    assert "没有列出先修关系" not in no_record
    detail = row("course_details", {"courses": [course("CMP252", "管理信息系统", 3)],
                                    "known_relations": []})
    assert "未核实" in compound_subtask_answer(message, [detail])
    detail["data"]["known_relations"] = [
        {"course_code": "CMP252", "required_courses": ["CMP330"], "evidence_state": "VERIFIED"}]
    assert "CMP330" in compound_subtask_answer(message, [detail])
    assert compound_subtask_answer("帮我推荐两门选修。", [detail]) == ""


# --- exact filter vs semantic recommendation -----------------------------

def test_name_condition_only_supplements_matching_catalog_rows():
    assert (_NAME_CONDITION.search("信息管理这个专业里带『数据』字样的课程有哪些？").group(1)) == "数据"
    rows = [course("CMP126", "信息管理概论", 2, "turn:1"),
            course("EBU211", "大数据营销", 2, "turn:2"),
            course("CMP135", "商务数据处理与分析", 2, "turn:3",
                   match_kind="ANALYTICAL_CAPABILITY")]
    notes, refs = supplement_answer([lookup_result(rows)], "", set(),
                                    "信息管理这个专业里带『数据』字样的课程有哪些？")
    text = "\n".join(notes)
    assert "EBU211" in text and "大数据营销" in text
    assert "CMP126" not in text and "信息管理概论" not in text
    assert "CMP135" not in text and "商务数据处理与分析" not in text


def test_capability_only_hits_are_never_published_as_official_catalog():
    rows = [course("CMP135", "商务数据处理与分析", 2, match_kind="ANALYTICAL_CAPABILITY")]
    notes, _ = supplement_answer([lookup_result(rows)], "", set(),
                                 "推荐两门跟数据分析沾边的选修。")
    assert not notes


# --- numeric and status consistency ---------------------------------------

def test_aggregate_claims_are_checked_against_the_result_set():
    facts = NativeFacts([row("search_courses", {"matches": [
        course("A101", "课程甲", 2), course("A102", "课程乙", 2)], "coverage": "COMPLETE"})], KEY)
    assert not facts.supports("最高 4 学分。")
    assert not facts.supports("最低 1 学分。")
    assert not facts.supports("一共 8 学分。")
    assert facts.supports("《课程甲》（A101）2 学分 [[turn:1]]")


def test_universal_claim_requires_a_complete_catalog():
    partial = NativeFacts([row("search_courses", {"matches": [
        course("A101", "课程甲", 2), course("A102", "课程乙", 1)], "coverage": "PARTIAL"})], KEY)
    assert not partial.supports("所有课程均为 2 学分。")
    complete = NativeFacts([row("search_courses", {"matches": [
        course("A101", "课程甲", 2), course("A102", "课程乙", 2)], "coverage": "COMPLETE"})], KEY)
    assert complete.supports("所有课程均为 2 学分。")


def test_official_rule_extremum_is_not_treated_as_a_result_set_extremum():
    facts = NativeFacts([row("course_details", {"courses": [course("CMP330", "程序设计基础", 4)],
                                                "known_relations": []}),
                        row("search_rules", {"matches": [
                            {"description": "毕业最低总学分 142", "evidence": PDF, "reference": "turn:3"}]})], KEY)
    assert facts.supports("毕业最低要求 142 学分 [[turn:3]]")
    assert not facts.supports("毕业最低要求 143 学分 [[turn:3]]")


def test_in_progress_credits_are_not_earned_credits_or_retakes():
    facts = NativeFacts([row("student_records", {"records": [
        {"course_code": "BDT224", "completion_status": "IN_PROGRESS", "source_type": "USER_DECLARED"}]}),
                        row("credit_audit", {"rule_issues": [
                            {"message": "已获课程学分 6", "status": "FAIL"}], "simulated": False})], KEY)
    assert not facts.supports("这门课正在修读，不计入已获学分，需重修或替换。")
    assert not facts.supports("累计获得约 152 学分。")
    assert facts.supports("按已录入记录（含自报），已通过 6 学分、在修 3 学分。")


# --- soft target, hard bounds and simulation state ------------------------

def test_soft_credit_target_survives_the_argument_boundary():
    stated = _SOFT_TARGET.search("给我排一版下学期的课程组合，目标 15 学分上下。")
    assert stated and float(stated.group(1) or stated.group(2)) == 15
    assert not _SOFT_TARGET.search("平时尽量十五学分")


def test_plan_gap_explains_target_actual_gap_and_supported_causes():
    scope = SimpleNamespace(
        plan_basis={"target": 15, "bounds": {}, "candidates": []},
        plan=SimpleNamespace(truncated=True, warnings=["组合总数超过上限（20000），已停止枚举",
                                                       "通修课程课程目录不完整",
                                                       "以下课程缺少已核实的教学班或上课时间"]))
    plans = [SimpleNamespace(total_credits=10.0), SimpleNamespace(total_credits=10.0)]
    text = plan_goal_explanation("给我排一版下学期的课程组合，目标 15 学分上下。", scope, plans)
    assert "15" in text and "10" in text and "差距 5" in text
    assert "枚举已截断" in text and "不能据此断定不存在更接近目标" in text
    assert "目录不完整" in text and "教学班" in text
    assert "软目标允许差距" in text and "不得宣称为完全满足" in text
    reached = SimpleNamespace(plan_basis={"target": 10, "bounds": {}},
                              plan=SimpleNamespace(truncated=False, warnings=[]))
    reached_text = plan_goal_explanation("目标 10 学分", reached, plans)
    assert "已达到该目标数值" in reached_text and "尚未完全达到目标" not in reached_text
    bound = SimpleNamespace(plan_basis={"target": 15, "bounds": {"max_credits": 12}, "candidates": []},
                            plan=SimpleNamespace(truncated=False, warnings=[]))
    assert "硬上限 12 学分低于该目标" in plan_goal_explanation("目标 15 学分", bound, plans)
    no_target = SimpleNamespace(plan_basis={"target": None}, plan=scope.plan)
    assert plan_goal_explanation("帮我排一版", no_target, plans) == ""


def test_formal_plan_status_comes_from_real_receipts():
    scope = SimpleNamespace(scenario=None)
    answer = formal_plan_status_answer("刚才的推演有没有动过我正式保存的方案？", [], scope)
    assert "没有情景模拟回执" in answer and "没有写入正式方案版本" in answer
    assert "不存在推演修改正式保存方案" in answer
    simulated = formal_plan_status_answer("刚才的推演有没有动过我正式保存的方案？",
                                         [row("simulate_plan", {"plan_candidates": []})], scope)
    assert "模拟不会修改原方案" in simulated
    assert formal_plan_status_answer("给我排一版下学期的课程组合", [], scope) == ""


def test_policy_and_rule_read_satisfies_catalog_receipt_boundary():
    rules = row("search_rules", {"matches": [{"description": "实践教学学分要求：28 学分"}]})
    assert receipt_satisfies("search_courses", [rules])
    assert not receipt_satisfies("credit_audit", [rules])
    trace = {"required": False}
    need = SimpleNamespace(first_tool=None, deliverable="catalog")
    assert business_execution(need, trace, [rules])["effective"]
    assert not business_execution(need, trace, [])["effective"]


def test_rule_answer_uses_verified_excerpts_and_official_sources():
    rules = [{"description": "实践教学学分要求：28 学分", "reference": "r:3", "rule_topic": "实践教学"},
             {"description": "课程学分要求：145 学分", "reference": "r:1", "rule_topic": "课程学分"}]
    answer = verified_rule_answer("毕业审核里对实践教学这块是怎么卡的？依据哪份文件？", rules)
    assert "实践教学学分要求：28 学分" in answer and "[3]" in answer
    assert "官方来源" in answer and "现行性" in answer
    assert verified_rule_answer("随便聊聊", rules) == ""

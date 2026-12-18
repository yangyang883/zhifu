"""FINAL-08A: current business object must outrank a saved recommendation object.

Offline regressions for the two production failures (career-direction comparison
and off-list course lookup being hijacked by a prior recommendation snapshot),
plus legal-history reuse and broad generalization. No real model calls here.
"""
import pytest

from backend.app.native_runtime import (
    current_object_outside_prior, followup_on_prior, semantic_need,
)
from backend.app.decision_state import consultation_intent, official_fact_request

PRIOR = {
    "items": [
        {"code": "BDT201", "name": "操作系统原理"},
        {"code": "BDT211", "name": "数据结构与算法基础"},
        {"code": "BDT308", "name": "数据库系统原理"},
    ],
    "student": "local-x", "session": "s", "version": 1,
    "key": {"cohort": 2025, "major_code": "080910T", "program_track": "none",
            "curriculum_id": "uibe-2025-080910T-none", "curriculum_version": "1"},
}


# ------------------------------------------------------------------ production failures
def test_prod_career_compare_with_negation_is_not_course_compare():
    """Request 60eb5bbd…: with a prior list, career compare must not reuse it."""
    msg = ("我只想比较数据库系统开发和算法研究这两个职业方向，结合我刚才说的基础，"
           "哪个更适合我先尝试？暂时不要推荐课程。")
    assert current_object_outside_prior(msg, PRIOR) is True
    assert followup_on_prior(msg, PRIOR, None) == (None, [])


def test_prod_off_list_course_fact_is_not_explain():
    """Request f6e2e09e…: off-list course lookup keeps its own fact query."""
    msg = ("我的培养方案里有《数据库系统与前沿技术》吗？如果有，请告诉我学分、类别、"
           "先修要求和出处，再解释为什么它没进刚才的前三。")
    assert current_object_outside_prior(msg, PRIOR) is True
    assert followup_on_prior(msg, PRIOR, None) == (None, [])
    need = semantic_need(msg, [], PRIOR)
    assert need is not None and need.first_tool == "search_courses"


# ------------------------------------------------------------------- legal reuse preserved
@pytest.mark.parametrize("text,expected", [
    ("第二门课主要学什么", "detail"),
    ("刚才那几门哪门更适合我", None),          # still a reuse op (explain), never outside
    ("这三门课的先后顺序", "sequence"),
    ("把第一门替换掉", "replace"),
    ("为什么推荐第二门", "explain"),
    ("只保留最重要的两门", "filter"),
    ("比较刚才推荐的第一门和第三门", "compare"),
])
def test_legal_history_reuse_not_blocked(text, expected):
    assert current_object_outside_prior(text, PRIOR) is False
    op, _ = followup_on_prior(text, PRIOR, None)
    assert op is not None and (expected is None or op == expected)


# ------------------------------------------------------------------- generalization: outside objects
@pytest.mark.parametrize("text", [
    "我不想让你推荐课程，就聊聊方向",
    "别再给我列课程了，想听听职业发展建议",
    "暂时不用推荐课，先分析下我适合哪条路",
    "比较算法研究和数据库开发这两个方向",
    "数据工程和产品分析两条职业路线哪个更适合我",
    "帮我对比一下继续深造和直接就业",
    "我的培养方案里有《计算机网络》吗？学分和先修是什么",
    "查一下BDT999的中文课名、类别和官方页码",
    "《机器学习》是必修还是选修，几学分，出处在哪",
])
def test_outside_objects_not_captured(text):
    assert current_object_outside_prior(text, PRIOR) is True
    assert followup_on_prior(text, PRIOR, None) == (None, [])


# ------------------------------------------------------------------- generalization: legal reuse
@pytest.mark.parametrize("text", [
    "刚才第一门讲什么内容",
    "这几门里哪门最值得先学",
    "把第三门去掉",
    "第二门和第一门对调顺序",
    "为什么把数据结构排前面",
    "它们分别是什么课",
    "刚才那门换成基础一点的",
])
def test_history_objects_still_reused(text):
    assert current_object_outside_prior(text, PRIOR) is False
    op, _ = followup_on_prior(text, PRIOR, None)
    assert op is not None


# ------------------------------------------------------------------- no prior: never captured
@pytest.mark.parametrize("text", [
    "比较两个职业方向",
    "帮我分析下适合什么方向",
    "《数据库系统与前沿技术》几学分",
    "暂时不要推荐课程",
])
def test_no_prior_never_reuses(text):
    assert followup_on_prior(text, None, None) == (None, [])
    assert current_object_outside_prior(text, None) in (True, False)  # total function


# ------------------------------------------------------------------- cross-task / negation
@pytest.mark.parametrize("text", [
    "换个方向，重新推荐三门",
    "先不说课程，回到我刚才的目标",
    "假设我去做算法研究，重新排一下",
    "不比较课程了，仅比较两条职业路线",
])
def test_cross_task_switching(text):
    # Either a genuine new object or a legal return; must not be mis-captured as
    # a plain explain of the old list.
    outside = current_object_outside_prior(text, PRIOR)
    op, _ = followup_on_prior(text, PRIOR, None)
    assert outside or op in (None, "replace", "refresh", "new", "sequence", "compare")


# ------------------------------------------------------------------- semantic contracts intact
def test_consultation_and_fact_contracts():
    assert consultation_intent("比较两个职业方向哪个更适合我")
    assert official_fact_request("《数据库系统与前沿技术》学分和先修是什么")

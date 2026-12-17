"""FINAL-05 风险三：复合问题的目标课程识别与回执覆盖判断。

不依赖引号/书名号，优先用绑定目录、官方课程代码与实际工具回执定位目标；
已有回执只覆盖其真正持有的课程，历史指代不猜测。
"""
from time import monotonic
from types import SimpleNamespace

import pytest

from backend.app import native_runtime as nr

CATALOG = {"C001": {"name": "数据结构"}, "C002": {"name": "机器学习"},
           "C005": {"name": "数据库系统原理"}}


def course(code, name):
    return {"code": code, "name": name, "credits": 3}


def scope():
    return SimpleNamespace(key="k", lookup_courses=CATALOG)


def executor():
    return SimpleNamespace(available={"course_details", "search_courses"})


def calls(message, results=None):
    return [(c.name, c.arguments) for c in nr.compound_receipt_calls(
        message, scope(), results or [], executor(), monotonic() + 100)]


def detail(*rows):
    return {"tool": "course_details", "status": "ok",
            "data": {"courses": list(rows), "known_relations": []}}


@pytest.mark.parametrize("message,expected", [
    ("《数据结构》的先修课是什么，另外帮我看一下学分审核", ("course_details", {"codes": ["C001"]})),
    ("数据结构的先修课是什么，另外帮我看一下学分审核", ("course_details", {"codes": ["C001"]})),
    ("C001 的先修课是什么，另外帮我看一下学分审核", ("course_details", {"codes": ["C001"]})),
    ("《数据结构》和《机器学习》的先修课分别是什么，另外帮我看一下学分审核",
     ("course_details", {"codes": ["C001", "C002"]})),
    ("顺便查一下数据库系统的先修课，另外挑两门选修", ("course_details", {"codes": ["C005"]})),
    ("推荐几门课，同时查一下《数据结构》的先修课", ("course_details", {"codes": ["C001"]})),
    ("数据结构的先修课是什么，顺便查一下机器学习多少学分", ("course_details", {"codes": ["C001", "C002"]})),
])
def test_target_course_is_resolved_without_quotation_marks(message, expected):
    assert calls(message) == [expected]


def test_historical_reference_is_not_guessed():
    assert calls("刚才那门课的先修课是什么，另外帮我看一下学分审核") == []


def test_receipt_covering_target_prevents_repeat():
    message = "《数据结构》的先修课是什么，另外帮我看一下学分审核"
    assert calls(message, [detail(course("C001", "数据结构"))]) == []


def test_receipt_of_a_different_course_does_not_cover_the_requested_one():
    message = "《机器学习》的先修课是什么，另外帮我看一下学分审核"
    assert calls(message, [detail(course("C001", "数据结构"))]) == [
        ("course_details", {"codes": ["C002"]})]
    # Only the missing subtask is filled, never a repeat of the covered one.
    both = "《数据结构》和《机器学习》的先修课分别是什么，另外帮我看一下学分审核"
    assert calls(both, [detail(course("C001", "数据结构"))]) == [
        ("course_details", {"codes": ["C002"]})]


def test_blank_lookup_receipt_is_an_attempt_not_a_repeat_trigger():
    message = "顺带查一下『管理信息系统』有没有列出先修课，再帮我挑两门跟数据分析沾边的选修。"
    assert calls(message, [{"tool": "course_details", "status": "ok",
                            "data": {"courses": [], "known_relations": []}}]) == []


def test_short_name_is_covered_by_official_full_name():
    message = "顺便查一下数据库系统的先修课，另外挑两门选修"
    assert calls(message, [detail(course("C005", "数据库系统原理"))]) == []


def test_subtask_answer_accepts_bare_code_and_unquoted_name():
    rows = [detail(course("C001", "数据结构"))]
    assert "没有列出可核实的先修关系" in nr.compound_subtask_answer(
        "C001 的先修课是什么，另外帮我看一下学分审核", rows)
    assert "《数据结构》" in nr.compound_subtask_answer(
        "数据结构的先修课是什么，另外帮我看一下学分审核", rows)

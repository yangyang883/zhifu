"""FINAL-05 风险四：情景模拟只在用户指定的候选内定位课程对象。

不合并全部候选猜测；并列最高、无指定或纯指代时走最小澄清；模拟不触碰
真实方案、正式状态与长期记忆。
"""
from time import monotonic
from types import SimpleNamespace

import pytest

from backend.app import academic_memory as hints
from backend.app import decision_state as ds
from backend.app import native_runtime as nr
from backend.app.agent_tools import Scenario

CATALOG = {"C001": {"name": "数据结构", "credits": 4}, "C002": {"name": "机器学习", "credits": 3},
           "C003": {"name": "高级算法", "credits": 5}, "C004": {"name": "数据库原理", "credits": 4}}
DRAFTS = [{"candidate_id": "A", "label": "方案A", "course_codes": ["C001", "C002"]},
          {"candidate_id": "B", "label": "方案B", "course_codes": ["C003", "C004"]}]
ONE = [DRAFTS[0]]
TIE = [{"candidate_id": "A", "label": "方案A", "course_codes": ["C001", "C004"]}]


def scope(drafts):
    return SimpleNamespace(
        plan_versions=lambda args: {"draft_candidates": drafts, "current": None, "versions": []},
        courses=CATALOG, key="k", isolated=False, scenario=None, plan=None)


def need():
    return SimpleNamespace(plan=None, scenario_target=None, queries=[],
                           first_tool="simulate_plan", deliverable="simulation")


@pytest.mark.parametrize("message,drafts,expected", [
    ("把方案A里学分最高的那门课去掉", DRAFTS, "C001"),
    ("把方案B里学分最高的那门课去掉", DRAFTS, "C003"),
    ("把第二个候选里学分最高的一门移除", DRAFTS, "C003"),
    ("把方案A里的C001去掉", DRAFTS, "C001"),
    ("把方案A里的数据结构去掉", DRAFTS, "C001"),
    ("首选方案里学分最高的课拿掉", DRAFTS, "C001"),
    ("把学分最高的一门移除", ONE, "C001"),
    # 无法唯一确定：不猜，交给既有澄清路径
    ("把学分最高的一门移除", DRAFTS, None),
    ("那门课拿掉会怎样", DRAFTS, None),
    ("把学分最高的一门移除", TIE, None),
    ("把学分最高的一门移除", [], None),
])
def test_course_object_stays_inside_the_selected_candidate(message, drafts, expected):
    assert nr._highest_credit_course(scope(drafts), message) == expected


@pytest.mark.parametrize("message,drafts,expected", [
    ("把方案A里学分最高的那门课去掉", DRAFTS, {"remove_course": "C001"}),
    ("把方案B里学分最高的那门课去掉", DRAFTS, {"remove_course": "C003"}),
    ("把学分最高的一门移除", DRAFTS, None),
    ("那门课拿掉会怎样", DRAFTS, None),
    ("把学分最高的一门移除", TIE, None),
])
def test_only_deterministic_course_entities_become_simulation_arguments(message, drafts, expected):
    assert nr._receipt_arguments(need(), message, scope(drafts), "simulate_plan") == expected


def test_ambiguous_simulation_gets_clarification_not_a_guess():
    executor = SimpleNamespace(available={"simulate_plan"})
    call = nr.deterministic_receipt_call(need(), "把学分最高的一门移除", scope(DRAFTS),
                                         [], {"decision": "x"}, executor, monotonic() + 100)
    assert call is None
    source = (nr.__file__ and open(nr.__file__, encoding="utf-8").read())
    assert "请明确新的目标学分或要移除的课程" in source


def test_scenario_args_accept_only_one_change():
    assert Scenario(remove_course="C001").remove_course == "C001"
    assert Scenario(target_credits=15).target_credits == 15
    with pytest.raises(Exception):
        Scenario(remove_course="C001", target_credits=15)


def test_simulation_does_not_touch_formal_state_or_memory(tmp_path):
    answer = nr.formal_plan_status_answer(
        "刚才的推演有没有动过我正式保存的方案？",
        [{"tool": "simulate_plan", "status": "ok", "data": {"plan_candidates": []}}], scope(DRAFTS))
    assert "模拟不会修改原方案" in answer and "正式保存的方案版本" in answer
    message = "把方案A里学分最高的那门课去掉"
    assert hints.may_hold_self_report(message) is False
    # 情景模拟请求不进入记忆提取，也不写任何 hint。
    import json
    import sqlite3
    from backend.app.business_http import initialize_dev
    from backend.app.contracts.v3 import CurriculumKey
    path = tmp_path / "scenario.sqlite"
    initialize_dev(path, phase2=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    fk = con.execute("SELECT id FROM curricula WHERE curriculum_id=?",
                     ("uibe-2024-080910T+020303-none",)).fetchone()[0]
    con.execute("INSERT INTO hint_settings VALUES (?,?,?)", ("local-sim", 1, 1))
    con.commit()
    key = CurriculumKey(cohort=2024, major_code="080910T+020303", program_track="none",
                        curriculum_id="uibe-2024-080910T+020303-none", curriculum_version="1")
    ctx = SimpleNamespace(curriculum=key, student_id="local-sim", request_id="r", session_id="s")
    class Provider:
        calls = 0
        def chat_json(self, *a, **k):
            self.calls += 1
            return SimpleNamespace(content=json.dumps({"goal": None, "strengths": None,
                "difficulties": None, "interest": None, "method": None, "category": None,
                "credits": None, "relevant": []}))
    provider = Provider()
    state = hints.prepare(con, provider, ctx, message, extract=True)
    assert provider.calls == 0 and state["changes"] == {}
    assert con.execute("SELECT count(*) FROM academic_hints").fetchone()[0] == 0
    con.close()

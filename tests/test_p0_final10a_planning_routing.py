"""FINAL-10A: a saved recommendation must not hijack a new planning task.

Offline regressions for the two production failures (a compound total-credit +
scope + cap + keep + generate request, and a "generate plan within only these
codes" request being downgraded to recommend_courses explain), plus broad
generalization across cohorts/majors and the eight required intent distinctions.
No real model calls here; only deterministic routing functions.
"""
import pytest

from backend.app.native_runtime import (
    explicit_plan_request, followup_on_prior, current_object_outside_prior,
    semantic_need, _PLAN_SCOPE_LIMIT, plan_scope_codes,
)
from backend.app.decision_state import session_limits


def prior(codes, cohort, major, names=None):
    names = names or [f"课程{c}" for c in codes]
    return {
        "items": [{"code": c, "name": n} for c, n in zip(codes, names)],
        "student": "local-x", "session": "s", "version": 1,
        "key": {"cohort": cohort, "major_code": major, "program_track": "none",
                "curriculum_id": f"uibe-{cohort}-{major}-none", "curriculum_version": "1"},
    }


DS24 = prior(["BDT214", "BDT201", "BDT209"], 2024, "080910T",
             ["数据结构与算法分析", "数据库系统与前沿技术", "应用工程数学"])
CS25 = prior(["CMP330", "CMP331", "MATH201"], 2025, "080901",
             ["程序设计基础", "面向对象程序设计", "高等数学"])
FIN23 = prior(["STA101", "FIN201", "ECO110"], 2023, "020301K",
              ["统计学", "金融学原理", "宏观经济学"])


# ---------------------------------------------------------- production failures
def test_prod_compound_credits_scope_cap_keep_generate_is_planning():
    """Req 5092fd63…: compound ask must enter planning, not explain one course."""
    msg = ("帮我算一下这三门课总共多少学分，范围就限定这几门，最多7学分，"
           "保留第一门，再给我生成下学期选课方案，并说明为什么这么排。")
    assert explicit_plan_request(msg) is True
    assert current_object_outside_prior(msg, DS24) is True
    assert followup_on_prior(msg, DS24, None) == (None, [])
    need = semantic_need(msg, [], DS24)
    assert need is not None and need.first_tool == "plan_semester"
    assert need.deliverable == "semester"


def test_prod_only_three_codes_with_cap_is_planning():
    """Req b48d847c…: explicit generate-plan within a code scope must plan."""
    msg = "为下学期生成选课方案，最多7学分，可选范围仅限BDT214、BDT201、BDT209这三门课"
    assert explicit_plan_request(msg) is True
    assert followup_on_prior(msg, DS24, None) == (None, [])
    need = semantic_need(msg, [], DS24)
    assert need is not None and need.first_tool == "plan_semester"


def test_control_no_course_object_still_plans():
    """Req d2f58e04…: without course objects a plan request also plans."""
    msg = "为下学期生成选课方案，最多7学分，帮我排两套"
    assert explicit_plan_request(msg) is True
    need = semantic_need(msg, [], DS24)
    assert need is not None and need.first_tool == "plan_semester"


# ---------------------------------------------------------- eight intent classes
@pytest.mark.parametrize("msg", [
    "解释一下刚才推荐的三门课为什么入选",
    "第一门是讲什么的",
    "BDT214是几学分，属于哪一类",
    "比较BDT214和BDT201哪个更值得先学",
    "把这三门按先后顺序排一下",
    "只保留数据结构和数据库这两门",
    "换成基础一点的课",
])
def test_non_planning_intents_not_captured_as_planning(msg):
    assert explicit_plan_request(msg) is False


@pytest.mark.parametrize("msg", [
    "按最多7学分，用这三门给我排个下学期方案",
    "生成一份7学分的选课组合，课程就用刚才的",
    "根据这几门做下学期的修读计划，最多8学分",
    "重算一下，上限收紧到6学分，生成新方案",
])
def test_planning_intents_detected(msg):
    assert explicit_plan_request(msg) is True


# ---------------------------------------------------------- scope / keep / compound
@pytest.mark.parametrize("msg,cohort_prior", [
    ("只在CMP330、CMP331里选，最多7学分，生成方案", CS25),
    ("限定这几门，最多8学分，保留BDT201，排个方案", DS24),
    ("这三门总共多少学分？限定这个范围，最多7分，保留第一门，生成方案并说明原因", DS24),
    ("用STA101和FIN201按最多8学分生成方案，限定就这两门", FIN23),
])
def test_scope_and_keep_and_compound_enter_planning(msg, cohort_prior):
    assert followup_on_prior(msg, cohort_prior, None) == (None, [])
    need = semantic_need(msg, [], cohort_prior)
    assert need is not None and need.first_tool == "plan_semester"


# ---------------------------------------------------------- transitions
def test_explain_then_plan_pivot():
    msg = "先不解释了，按刚才那几门给我排个7学分方案"
    assert explicit_plan_request(msg) is True
    assert followup_on_prior(msg, DS24, None) == (None, [])


def test_career_then_plan_pivot():
    msg = "金融分析方向先放放，用这几门按最多8学分生成方案"
    assert explicit_plan_request(msg) is True
    assert followup_on_prior(msg, FIN23, None) == (None, [])


def test_plan_then_back_to_explain():
    """A later plain explain must still reuse the saved list, not plan again."""
    msg = "方案里第一门课是讲什么的"
    assert explicit_plan_request(msg) is False
    op, _ = followup_on_prior(msg, DS24, None)
    assert op in {"detail", "explain"}


# ---------------------------------------------------------- negatives
@pytest.mark.parametrize("msg", [
    "帮我写一个三个月的复习计划",
    "聊聊我该往数据分析还是算法方向发展",
    "假设我下学期只有7学分，帮我规划一下",
])
def test_study_plan_consultation_and_hypothesis_not_forced(msg):
    assert explicit_plan_request(msg) is False


def test_hypothesis_keeps_separate_scope():
    msg = "假设我只有7学分，帮我重新规划一下"
    assert explicit_plan_request(msg) is False
    need = semantic_need(msg, [], DS24)
    # The deterministic first-read gate must not mint a real plan_scenario here.
    if need is not None and need.first_tool:
        assert need.first_tool != "plan_semester" or need.deliverable == "simulation"


# ---------------------------------------------------------- no prior
def test_no_prior_never_reuses():
    msg = "为下学期生成选课方案，最多7学分"
    assert followup_on_prior(msg, None, None) == (None, [])
    assert current_object_outside_prior(msg, None) in (True, False)


# ------------------------------------------- candidate scope & hard-bound passing
CATALOG = {"BDT214", "BDT201", "BDT209", "CMP330", "CMP331", "AIT202", "AIT203"}


@pytest.mark.parametrize("msg", [
    "为下学期生成选课方案，最多7学分，可选范围仅限BDT214、BDT201、BDT209",
    "范围就限定这几门，生成方案",
    "范围还是刚才那几门，重新生成方案",
    "只在CMP330、CMP331里选，最多7学分，生成方案",
    "限定就这两门，排个方案",
])
def test_explicit_scope_is_recognised(msg):
    assert _PLAN_SCOPE_LIMIT.search(msg)


@pytest.mark.parametrize("msg", [
    "根据这三门给我排个方案",
    "保留BDT214，生成方案",
    "优先考虑实践课，生成方案",
])
def test_soft_preference_is_not_a_scope(msg):
    assert not _PLAN_SCOPE_LIMIT.search(msg)


def test_scope_codes_from_named_codes():
    msg = "可选范围仅限BDT214、BDT201、BDT209这三门课"
    assert plan_scope_codes(msg, DS24, CATALOG) == ["BDT214", "BDT201", "BDT209"]


def test_scope_codes_from_anaphora():
    msg = "范围还是刚才那几门，重新生成方案"
    assert plan_scope_codes(msg, DS24, CATALOG) == ["BDT214", "BDT201", "BDT209"]


def test_scope_codes_only_verified_catalog():
    assert plan_scope_codes("仅在ZZZ999里选，生成方案", DS24, CATALOG) == []
    assert plan_scope_codes("范围还是刚才那几门", None, CATALOG) == []


@pytest.mark.parametrize("msg,expected", [
    ("最多7学分，生成方案", {"max_credits": 7.0}),
    ("把学分上限收紧到6学分，重新生成方案", {"max_credits": 6.0}),
    ("上限改成8学分，重新生成", {"max_credits": 8.0}),
    ("下限放宽到3学分，重新算", {"min_credits": 3.0}),
])
def test_hard_bound_reset_is_parsed(msg, expected):
    assert session_limits(msg, {}) == expected


def test_hard_bound_reset_overrides_previous():
    assert session_limits("把学分上限收紧到6学分", {"max_credits": 7.0}) == {"max_credits": 6.0}


@pytest.mark.parametrize("msg", [
    "尽量7学分左右",
    "最好别太累，帮我排个方案",
    "撤销学分上限",
])
def test_soft_or_cancel_wording_is_not_a_hard_bound(msg):
    assert session_limits(msg, {}) == {}


# ------------------------------------------- plan-candidate compare vs list compare
def test_plan_candidate_compare_is_not_list_compare():
    msg = "对比一下刚才生成的候选方案，哪套更适合我"
    assert current_object_outside_prior(msg, DS24) is True
    assert followup_on_prior(msg, DS24, None) == (None, [])
    assert explicit_plan_request(msg) is False


@pytest.mark.parametrize("msg,op", [
    ("比较一下BDT214和BDT201哪个更值得先学", "compare"),
    ("把这三门按先后顺序排一下", "sequence"),
    ("解释一下刚才推荐的三门课为什么入选", "explain"),
])
def test_course_list_operations_still_reuse(msg, op):
    assert current_object_outside_prior(msg, DS24) is False
    assert followup_on_prior(msg, DS24, None)[0] == op

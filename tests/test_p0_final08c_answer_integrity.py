"""FINAL-08C: answer completeness, citation consistency and query efficiency.

Offline regressions for the real defects captured in FINAL-06/07C acceptance:
single-course lookups wrongly running search_rules, dangling [N] citations,
internal field leakage, broken parentheticals, repeated caveats and the
single-course fast route. No real model calls; generic patterns only, no course
or career wording is hard-coded in product logic.
"""
import pytest

from backend.app.official_evidence import asked_domains, RULE, COURSE, PREREQUISITE
from backend.app.native_runtime import (
    semantic_need, verified_rule_answer, strip_internal_meta,
    dedupe_prerequisite_hints, balance_fullwidth_parens,
)
from backend.app.answer_coverage import citation_subset_ok, cited_ids


# ------------------------------------------------ simple course query routing
@pytest.mark.parametrize("message", [
    "BDT214这门课叫什么名字，多少学分，属于哪一类，在培养方案第几页？",
    "《数据库系统与前沿技术》的代码、学分、类别和页码是多少？",
    "查一下BDT214的名称、学分、类别、页码。",
    "CMP252 的学分和类别",
])
def test_single_course_fact_query_fast_route(message):
    need = semantic_need(message, [], None)
    assert need is not None and need.first_tool == "search_courses"


@pytest.mark.parametrize("message", [
    "刚才那门讲数据库的课，凭什么算对口？它的先修课在官方目录里查得到吗，查不到就说查不到。",
    "通识、通修、专业三类分别要修多少钱，毕业最低多少？",
    "结合我现在的编程基础，推荐几门数据库方向的课。",
])
def test_analysis_and_rule_asks_not_fast_routed(message):
    need = semantic_need(message, [], None)
    assert need is None or need.first_tool != "search_courses"


# ------------------------------------------------ domain misclassification
@pytest.mark.parametrize("message", [
    "BDT214这门课叫什么名字，多少学分，属于哪一类，在培养方案第几页？",
    "《数据库系统与前沿技术》的代码、学分、类别和页码是多少？",
    "这门课是专业课程吗，学分类别和出处告诉我。",
    "BDT214的名称、学分、类别、页码，照官方目录给。",
])
def test_single_course_lookup_does_not_light_rule_domain(message):
    domains = asked_domains(message)
    assert COURSE in domains
    assert RULE not in domains, "single-course catalog lookup must not trigger search_rules"


@pytest.mark.parametrize("message", [
    "通识、通修、专业三类分别要修够多少学分，毕业最低多少？",
    "毕业要求里我最该盯紧哪几类学分？规则状态分开说。",
])
def test_rule_combination_still_lights_rule_domain(message):
    assert RULE in asked_domains(message)


def test_prerequisite_subquestion_still_lights_prerequisite():
    assert PREREQUISITE in asked_domains("它的先修课在官方目录里查得到吗？")


def test_plan_request_with_catalog_scope_not_rule():
    assert asked_domains("这学期想尽量凑到 18 学分，按正式培养方案给我排一组课程组合。") == set()


# ------------------------------------------------ course-code ASCII boundary
def test_course_code_next_to_chinese_detected():
    need = semantic_need("BDT214这门课的学分和类别", [], None)
    assert need is not None and need.first_tool == "search_courses"


# ------------------------------------------------ citation consistency
def test_citation_subset_detects_dangling_source():
    assert citation_subset_ok("课程 A 是 4 学分 [2]。规则见 [1]。", [1, 2])
    assert not citation_subset_ok("课程 A 是 4 学分 [3]。", [1, 2])
    assert cited_ids("见 [1] 与 [2] 和 [1]") == {1, 2}


def test_verified_rule_answer_uses_plain_numeric_citations():
    rules = [
        {"description": "通修课程学分要求：70 学分", "reference": "turn:2", "rule_topic": "通修"},
        {"description": "毕业最低总学分：171 学分", "reference": "turn:1", "rule_topic": "毕业最低"},
    ]
    text = verified_rule_answer("通识通修专业分别多少学分，毕业最低多少？", rules)
    assert "70 学分 [2]" in text and "171 学分 [1]" in text
    # The cited ids must be registrable from the scoped references.
    assert cited_ids(text) <= {int(r["reference"].rsplit(":", 1)[-1]) for r in rules}


# ------------------------------------------------ internal field leakage
@pytest.mark.parametrize("text", [
    "根据unknown_codes和gaps，这门课的receipt状态如下。",
    "系统中有target_scope字段，matching结果为空。",
    "deliverable为空，无法确认。",
    "trace 中的 matching 和 gaps 字段如下。",
])
def test_internal_fields_removed(text):
    assert strip_internal_meta(text).strip() == ""


@pytest.mark.parametrize("text", [
    "课程学分是4学分，属于专业课程。",
    "本轮没有取得官方先修关系回执。",
    "推荐理由基于你的数据分析兴趣。",
    "官方来源见第40页。",
])
def test_factual_prose_kept(text):
    assert strip_internal_meta(text).strip() == text.strip()


# ------------------------------------------------ answer structure repair
def test_broken_parenthesis_closed():
    text = "（注：无记载 ≠ 无要求；实际教学中教师可能默认某些基础。"
    assert balance_fullwidth_parens(text).endswith("。）")


def test_balanced_parenthesis_untouched():
    text = "这是一段正常的（括号内容），保持不动。"
    assert balance_fullwidth_parens(text) == text


def test_repeated_prerequisite_caveat_collapsed():
    text = (
        "《数据库系统》没有列出可核实的先修关系，缺少先修资料只表示未核实。\n"
        "本轮没有取得官方先修关系回执，无法确认是否列出先修要求；缺少先修资料只表示未核实，不能解释为没有先修要求。\n"
        "课程目录不能证明没有先修限制，也不能保证实际开课或时间不冲突。"
    )
    out = dedupe_prerequisite_hints(text)
    assert out.count("本轮没有取得官方先修关系回执") == 1
    assert out.count("课程目录不能证明没有先修限制") == 0
    assert "《数据库系统》没有列出可核实的先修关系" in out


def test_distinct_substantive_answers_kept():
    text = "课程 A 是 4 学分。\n课程 B 是 3 学分。"
    assert dedupe_prerequisite_hints(text) == text


def test_course_specific_prerequisite_answer_kept():
    text = (
        "《数据库系统与前沿技术》（BDT214）在当前绑定的官方资料里没有列出可核实的先修关系。\n"
        "缺少先修资料只能表示未核实，不能据此断定没有先修要求。\n"
        "本轮没有取得官方先修关系回执，无法确认是否列出先修要求。\n"
        "课程目录不能证明没有先修限制，也不能保证实际开课或时间不冲突。"
    )
    out = dedupe_prerequisite_hints(text)
    assert "《数据库系统与前沿技术》（BDT214）" in out
    assert "不能据此断定没有先修要求" in out
    assert out.count("本轮没有取得官方先修关系回执") == 1
    assert "课程目录不能证明没有先修限制" not in out


def test_generic_templates_collapsed_to_one():
    text = (
        "本轮没有取得官方先修关系回执，无法确认是否列出先修要求。\n"
        "本轮没有取得官方先修关系回执，无法确认是否列出先修要求。"
    )
    out = dedupe_prerequisite_hints(text)
    assert out.count("本轮没有取得官方先修关系回执") == 1

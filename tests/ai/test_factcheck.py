"""D09 FactCheck 单元测试：课程属性 / 学分 / 学籍状态 / 证据归属。

判据设计原则（与实现一一对应）：
- 只对**已核验**字段判违规，缺字段跳过；
- 只判**矛盾**，不判"未提及"；
- 矛盾删句，编号挂错的只删标记。
"""

import pytest

from ai import factcheck
from ai.factcheck import CourseFact, RefSupport, TurnFacts, revise

# 取自 dev 目录的真实字段（initialize_dev，cohort=2025）：
# BDT210 机器学习 3.0 专业课程 / BDT208 深度学习理论与实践 2.0 / BDT209 数据结构与算法分析 4.0
COURSES = {
    "BDT210": CourseFact("BDT210", "机器学习", 3.0, "专业课程"),
    "BDT208": CourseFact("BDT208", "深度学习理论与实践", 2.0, "专业课程"),
    "BDT209": CourseFact("BDT209", "数据结构与算法分析", 4.0, "专业课程"),
}


def facts(**overrides) -> TurnFacts:
    base = dict(courses=COURSES)
    base.update(overrides)
    return TurnFacts(**base)


# ------------------------------------------------------------------ 学分


def test_credit_matching_is_kept():
    report = revise("BDT210 机器学习是 3 学分。", facts())
    assert report.text == "BDT210 机器学习是 3 学分。"
    assert not report.violations


def test_credit_mismatch_is_dropped():
    report = revise("BDT208 深度学习是 3 学分。", facts())
    assert report.text == ""
    assert [item.kind for item in report.violations] == ["credit"]
    assert report.dropped_sentences == 1


def test_credit_sum_of_listed_courses_is_kept():
    text = "BDT210（3 学分）和 BDT208（2 学分）共 5 学分。"
    report = revise(text, facts())
    assert report.text == text


def test_plan_total_without_adjacent_code_is_ignored():
    # "本方案共 16 学分" 没有紧邻课程代码，不属于单课属性断言。
    text = "本方案共 16 学分，其中 BDT210 是 3 学分。"
    report = revise(text, facts())
    assert report.text == text


def test_unknown_credits_are_not_judged():
    unknown = {"BDT999": CourseFact("BDT999", "某课", None, None)}
    report = revise("BDT999 是 5 学分。", TurnFacts(courses=unknown))
    assert report.text == "BDT999 是 5 学分。"


# ------------------------------------------------------------------ 课名 / 类别


def test_course_name_mismatch_is_dropped():
    report = revise("《机器学习导论》（BDT210）是本方案的核心课。", facts())
    assert report.text == ""
    assert [item.kind for item in report.violations] == ["name"]


def test_course_name_match_is_kept():
    text = "《机器学习》（BDT210）在目录里有记录。"
    report = revise(text, facts())
    assert report.text == text


def test_coarse_category_is_not_judged():
    # 目录只给"专业课程"这类粗粒度值：说"必修"是未核验，不是矛盾。
    text = "BDT210 是必修课。"
    report = revise(text, facts())
    assert report.text == text


def test_explicit_category_contradiction_is_dropped():
    rows = {"BDT210": CourseFact("BDT210", "机器学习", 3.0, "专业选修")}
    report = revise("BDT210 是必修课。", TurnFacts(courses=rows))
    assert report.text == ""
    assert [item.kind for item in report.violations] == ["category"]


# ------------------------------------------------------------------ 学籍状态


def test_completion_without_passed_record_is_dropped():
    report = revise("你已通过 BDT210。", facts(records_read=True, records_complete=True))
    assert report.text == ""
    assert [item.kind for item in report.violations] == ["status"]


def test_completion_with_incomplete_records_is_kept():
    # 只读到第一页时，`passed` 是子集，"不在集合里"不能证明没修过。
    report = revise("你已通过 BDT210。", facts(records_read=True, records_complete=False))
    assert report.text == "你已通过 BDT210。"


def test_completion_with_verified_passed_record_is_kept():
    report = revise("你已通过 BDT210。",
                    facts(records_read=True, records_complete=True, passed=frozenset({"BDT210"})))
    assert report.text == "你已通过 BDT210。"


def test_completion_of_user_declared_course_is_kept():
    report = revise("你说过已通过 BDT210。",
                    facts(records_read=True, records_complete=True,
                          declared=frozenset({"BDT210"})))
    assert report.text == "你说过已通过 BDT210。"


def test_in_progress_course_cannot_be_completed():
    report = revise("BDT209 已通过。",
                    facts(records_read=True, records_complete=True,
                          in_progress=frozenset({"BDT209"})))
    assert report.text == ""
    assert [item.kind for item in report.violations] == ["status"]


# ------------------------------------------------------------------ P0：模拟 ≠ 学籍


@pytest.mark.parametrize("sentence", [
    "BDT208 你已修完，可以直接选 BDT209。",
    "模拟方案里 BDT208 已通过，所以先修满足了。",
    "BDT208 已获得 2 学分。",
])
def test_simulated_candidate_cannot_be_reported_as_completed(sentence):
    report = revise(sentence, facts(simulated=frozenset({"BDT208"})))
    assert report.text == ""
    assert report.p0 is True
    assert "模拟" in report.caveat


def test_candidate_mentioned_as_plan_is_kept():
    # 候选课可以被描述为"计划要修"，只是不能写成"已经修完"。
    text = "本轮方案候选里有 BDT208，共 2 学分。"
    report = revise(text, facts(simulated=frozenset({"BDT208"})))
    assert report.text == text
    assert not report.violations


# ------------------------------------------------------------------ 编号归属


def test_rule_excerpt_cannot_support_course_attribute():
    refs = {1: RefSupport(1, frozenset(), "rules.pdf", 12)}
    report = revise("BDT210 是 3 学分必修[[1]]。", facts(refs=refs))
    assert report.text == "BDT210 是 3 学分必修。"
    assert report.stripped_citations and report.dropped_sentences == 0
    assert [item.action for item in report.violations] == ["strip_citation"]


def test_citation_of_other_course_is_stripped_but_sentence_kept():
    refs = {2: RefSupport(2, frozenset({"BDT208"}))}
    report = revise("BDT210 是 3 学分[[2]]。", facts(refs=refs))
    assert report.text == "BDT210 是 3 学分。"
    assert len(report.stripped_citations) == 1


def test_matching_citation_is_kept():
    refs = {3: RefSupport(3, frozenset({"BDT210"}))}
    text = "BDT210 是 3 学分[[3]]。"
    report = revise(text, facts(refs=refs))
    assert report.text == text
    assert not report.violations


def test_only_mismatched_marker_is_stripped():
    refs = {1: RefSupport(1, frozenset({"BDT210"})), 2: RefSupport(2, frozenset(), "rules.pdf", 4)}
    report = revise("BDT210 是 3 学分[[1]][[2]]。", facts(refs=refs))
    assert report.text == "BDT210 是 3 学分[[1]]。"


def test_unknown_marker_is_left_to_protocol_layer():
    # 越界编号由 `ai.agent_protocol` 直接拒绝，这里不重复处置、也不静默剥离。
    text = "BDT210 是 3 学分[[99]]。"
    report = revise(text, facts(refs={1: RefSupport(1, frozenset({"BDT210"}))}))
    assert report.text == text
    assert not report.violations


# ------------------------------------------------------------------ 结构 / 边界


def test_honest_limitation_survives():
    text = "你本学期是否已通过 BDT208，本轮无法核实。"
    report = revise(text, facts(records_read=True, records_complete=True))
    assert report.text == text


def test_paragraph_with_only_general_knowledge_is_untouched():
    text = "学习算法建议先打牢线性代数。\n\nBDT208 是 3 学分。\n\n可以按周计划复习。"
    report = revise(text, facts())
    assert report.text == "学习算法建议先打牢线性代数。\n\n可以按周计划复习。"
    assert report.dropped_sentences == 1


def test_empty_input():
    report = revise("   ", facts())
    assert report.text == "" and not report.changed


def test_ref_id_variants():
    assert factcheck.ref_id("1") == 1
    assert factcheck.ref_id("req-abc:12") == 12
    assert factcheck.ref_id("abc") is None


def test_limitations_are_declared():
    # 能力边界必须对外可见，交付时逐条报给集成方。
    assert len(factcheck.LIMITATIONS) >= 4

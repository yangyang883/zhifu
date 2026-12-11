"""接地闸门三层语义的边界测试（D08）。

D07 的单层实现把"用户原话 / 历史 / 工具结果"合成一个允许集合，等于默认
"用户提过的代码可以当官方事实讲"。组员3 的修正是：**可以作为查询对象，
不能作为官方事实依据**。本文件锁住这条边界，以及四类容易误伤的场景。
"""

import pytest

from ai.grounding import (
    LIMITATIONS,
    course_codes,
    course_titles,
    curriculum_ids,
    ground_answer,
)
from ai.prompts.academic_agent import citation_clause

CUR = "uibe-2025-080910T-none"
OTHER = "uibe-2024-080910T-none"


# ---------- 一、已核验：可以陈述官方事实 ----------

def test_verified_code_can_carry_official_facts():
    result = ground_answer(
        "CMP330 是必修课，共 3 学分，先修要求为 CMP210。",
        verified_codes={"CMP330", "CMP210"},
    )
    assert result.text == "CMP330 是必修课，共 3 学分，先修要求为 CMP210。"
    assert not result.changed
    assert result.unverified_claims == ()


# ---------- 二、仅可提及：能回显、能讨论、不能当事实 ----------

def test_user_mentioned_code_can_be_echoed_without_fact_claim():
    result = ground_answer(
        "你说的 CS428 我可以在方案目录里帮你查一下。",
        mentionable_codes={"CS428"},
    )
    assert result.text == "你说的 CS428 我可以在方案目录里帮你查一下。"
    assert not result.changed


def test_user_mentioned_code_cannot_carry_credit_claim():
    """用户说过不等于学校规定过：拿它断学分就是越权。"""
    result = ground_answer(
        "CS428 是 3 学分。",
        mentionable_codes={"CS428"},
    )
    assert result.text == ""
    assert result.unverified_claims == ("CS428",)
    assert result.caveat and result.truthful_drops


def test_limitation_sentence_survives_even_with_fact_markers():
    """「查不到」这类诚实说明必须保留，否则把限制也删掉了。"""
    text = "CS428 的学分和先修要求目前没有官方记录，无法核实。"
    result = ground_answer(text, mentionable_codes={"CS428"})
    assert result.text == text
    assert not result.changed


def test_historical_hallucination_cannot_become_official():
    """上一轮模型编的代码进了历史，下一轮再拿它说事实也必须被拦。"""
    history = "如需结合你当前修读的《机器学习导论》（课程代码：CS428）的实验设计……"
    code = course_codes(history)
    assert code == {"CS428"}

    result = ground_answer("CS428 是必修课，3 学分。", mentionable_codes=code)
    assert result.text == ""
    assert result.unverified_claims == ("CS428",)


# ---------- 三、本轮结果：可叙述结果，不可升级为官方 ----------

def test_reported_simulation_can_be_narrated():
    text = "模拟求解给出 PLAN-A，合计 8 学分，规则状态含 UNKNOWN。"
    result = ground_answer(text, reported_codes={"BDT102", "BDT201", "BDT213"})
    assert result.text == text
    assert not result.changed


def test_reported_codes_cannot_be_upgraded_to_official():
    result = ground_answer("BDT102 已经官方确认是必修课。", reported_codes={"BDT102"})
    assert result.text == ""
    assert result.unverified_claims == ("BDT102",)


# ---------- 四、跨培养方案引用 ----------

def test_cross_curriculum_reference_is_rejected():
    text = f"按 {OTHER} 的规定，这门课属于必修。"
    result = ground_answer(text, current_curriculum=CUR)
    assert result.text == ""
    assert result.cross_curriculum == (OTHER,)


def test_current_curriculum_reference_is_kept():
    text = f"按 {CUR} 的规定，这门课属于专业必修。"
    result = ground_answer(text, current_curriculum=CUR)
    assert result.text == text


def test_curriculum_ids_are_extractable():
    assert curriculum_ids(f"{CUR} 与 {OTHER}") == {CUR, OTHER}
    assert curriculum_ids("uibe-2025-080910T-none") == {CUR}
    # 学生号、时间戳这类不能误抽成方案键
    assert curriculum_ids("080910T 与 2025-080910") == set()


def test_code_from_another_curriculum_is_reported_as_cross():
    result = ground_answer(
        "CS428 在另一个方案里是必修。",
        foreign_codes={"CS428": OTHER},
        current_curriculum=CUR,
    )
    assert result.text == ""
    assert result.cross_curriculum == (OTHER,)


# ---------- 五、无代码课程幻觉（《课程名》） ----------

def test_hallucinated_course_title_without_code_is_caught():
    result = ground_answer(
        "你正在修读的《机器学习导论》是本方案的必修课。",
        current_curriculum=CUR,
    )
    assert result.text == ""
    assert result.hallucinated_titles == ("机器学习导论",)


def test_textbook_style_reference_is_not_treated_as_course():
    """一般学科建议里提教材不算课程幻觉。"""
    text = "可以先读《机器学习》前六章，再动手做交叉验证。"
    result = ground_answer(text, current_curriculum=CUR)
    assert result.text == text
    assert not result.changed


def test_known_course_title_is_kept():
    text = "《程序设计基础》（CMP210）是本方案的课程。"
    result = ground_answer(
        text,
        verified_codes={"CMP210"},
        verified_names={"程序设计基础"},
        current_curriculum=CUR,
    )
    assert result.text == text


def test_course_titles_are_extractable():
    assert course_titles("《程序设计基础》与《 机器学习导论 》") == {"程序设计基础", "机器学习导论"}


# ---------- 六、不误伤：非课程 token 与逐句删除 ----------

@pytest.mark.parametrize("token", ["ISO9001", "GPT4", "Python3", "HTML5", "B2B", "v1.2.9"])
def test_non_course_tokens_never_trigger_the_gate(token):
    text = f"{token} 这类写法与课程无关。"
    assert ground_answer(text, current_curriculum=CUR).text == text


def test_only_the_bad_sentence_is_removed():
    text = "交叉验证降低了方差。CS428 是必修课。它比留出法更稳。"
    result = ground_answer(text, mentionable_codes={"CS428"})
    assert "交叉验证降低了方差。" in result.text
    assert "它比留出法更稳。" in result.text
    assert "CS428" not in result.text


# ---------- 七、条件化引用规则（方案 a）的两种分支 ----------

def test_citation_clause_without_ids_forbids_markers():
    clause = citation_clause(())
    assert "本轮没有任何可引用的证据 ID" in clause
    assert "[[...]]" in clause
    assert "references 必须留空" in clause
    # 无编号分支不得给出任何可照抄的编号
    assert '"' not in clause


def test_citation_clause_with_ids_lists_exact_set():
    clause = citation_clause({"2", "1"})
    assert '["1", "2"]' in clause
    assert "只有下列值" in clause
    assert "会导致整轮回答被拒绝" in clause


def test_two_branches_are_mutually_exclusive():
    assert "本轮没有任何可引用的证据 ID" not in citation_clause({"1"})
    assert "只有下列值" not in citation_clause(())


# ---------- 八、能力边界必须显式登记 ----------

def test_limitations_are_declared():
    assert len(LIMITATIONS) >= 5
    assert any("数字" in item for item in LIMITATIONS)
    assert any("课名" in item for item in LIMITATIONS)
    joined = "".join(LIMITATIONS)
    assert "第二套" not in joined  # 边界清单不是待办的遮羞布

"""个人语义理解层（`ai.profile`）的判定纪律。

这层的价值在"同一句话永远得到同一个结论"，所以测试全部钉在**词表边界**上：
命中要稳、误报要少、歧义不许冒充确定结论。
"""

import pytest

from ai.profile import GOALS, ProfileSignals, read


def test_goal_categories_are_recognised_from_plain_speech():
    cases = {
        "我想保研，最好能推免": "保研",
        "准备考研，明年统考": "考研",
        "打算出国留学，申请海外硕士": "出国留学",
        "以后想读博做科研": "科研/读博",
        "想找工作，先就业再说": "就业",
        "准备考公，走选调生": "公考/事业单位",
        "想转专业，转到别的专业": "转专业",
    }
    for text, label in cases.items():
        assert read(text).goal_label == label, text


def test_goal_absent_or_ambiguous_yields_no_claim():
    assert read("帮我看看 CMP252 的先修要求。").goal is None
    ambiguous = read("保研和出国我都考虑，先把数据库学扎实。")
    assert ambiguous.goal_label == "保研"
    assert ambiguous.goal_ambiguous is True
    # 歧义时不许宣布"目标变了"，否则跨轮调整会在两个目标之间抖。
    assert ambiguous.goal_changed is False


def test_goal_change_is_only_claimed_on_explicit_different_goal():
    signals = read("我改主意了，先就业吧。", "我想保研，主要做数据库方向。")
    assert signals.goal_label == "就业"
    assert signals.previous_goal_label == "保研"
    assert signals.goal_changed is True
    assert signals.previous_label == "保研"
    # 同一目标反复提不算变化。
    same = read("还是想保研，帮我看看路径。", "我想保研。")
    assert same.goal_changed is False


def test_interest_vocabulary_avoids_substring_false_positives():
    # 「程序设计」属于软件开发，不应命中「设计」；「数据管理」不应命中「管理」。
    programming = read("我在学程序设计，想补软件工程基础。")
    assert "software" in programming.interests
    assert "design" not in programming.interests
    data = read("想了解数据管理相关课程。")
    assert "management" not in data.interests
    explicit = read("对交互设计和用户体验感兴趣。")
    assert "design" in explicit.interests


def test_foundation_gaps_strengths_loads_and_difficulties():
    signals = read("我想保研，但数学不太好，时间也不多，压力有点大。")
    assert signals.gaps == ("数学",)
    assert signals.loads and signals.difficulties
    strong = read("我编程能力不错，英语也好。")
    assert set(strong.strengths) == {"编程", "英语"}
    assert strong.gaps == ()


def test_ascii_terms_need_word_boundary():
    assert "ai" not in read("我把材料 MAIL 给老师。").interests
    assert "ai" in read("想做大模型和深度学习。").interests


def test_signals_are_declared_not_official_and_notes_are_labelled():
    signals = read("我想保研，数学不太好，时间有限。")
    brief = signals.brief()
    assert brief["evidence"] == "USER_DECLARED"
    assert "不是官方" in brief["note"]
    assert brief["goal"] == "保研"
    notes = signals.advisory_notes()
    assert notes and all("建议" in note for note in notes)
    assert any("不是官方要求" in note for note in notes)


def test_interest_search_terms_are_retrieval_ready():
    assert read("对数据库和算法感兴趣。").search_terms()[:2] == ("数据库", "SQL")
    assert read("什么都没说。").search_terms() == ()


def test_goal_table_is_unique_and_ordered():
    keys = [key for key, _label, _terms in GOALS]
    assert len(keys) == len(set(keys))
    # 保研必须排在考研之前："想保研"不该被"读研"类词抢走。
    assert keys.index("baoyan") < keys.index("grad_exam")


@pytest.mark.parametrize("text", ["", "   ", "这条消息和学业目标无关。"])
def test_empty_or_unrelated_text_degrades_to_no_signals(text):
    signals = read(text)
    assert signals == ProfileSignals()
    assert signals.brief().get("goal") is None

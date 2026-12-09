"""课程代码接地闸门（`ai/grounding.py`）的单元测试。

真实缺陷来源：`artifacts/member1-agent-model/qwen-evidence.json` 的 `direct` 用例，
模型在正确解释交叉验证之后自行补了「《机器学习导论》（课程代码：CS428）」，
而 CS428 不在本轮任何工具结果里。这些用例锁住"删得掉、删得准、不误伤"三件事。
"""

import pytest

from ai import errors
from ai.grounding import assert_course_grounded, course_codes, ground_answer


def test_forged_code_drops_the_paragraph_it_lives_in():
    text = ("交叉验证比单次留出法更稳定，因为多次划分取平均降低了方差。\n\n"
            "如需结合你当前修读的《机器学习导论》（课程代码：CS428）的实验设计，我可以帮你定位。")
    result = ground_answer(text, allowed_codes={"CMP330"})

    assert result.text == "交叉验证比单次留出法更稳定，因为多次划分取平均降低了方差。"
    assert result.dropped_codes == ("CS428",)
    assert result.withheld_blocks == 1
    assert result.changed


def test_single_paragraph_falls_back_to_sentence_level():
    text = ("交叉验证比单次留出法更稳定，因为多次划分取平均。"
            "顺带一提，CS428 的实验设计也可以参考。")
    result = ground_answer(text, allowed_codes=set())

    assert result.text == "交叉验证比单次留出法更稳定，因为多次划分取平均。"
    assert result.dropped_codes == ("CS428",)


def test_codes_from_tool_results_survive():
    text = "BDT211 和 BDT102 都在候选方案里，合计 8 学分。"
    result = ground_answer(text, allowed_codes={"BDT211", "BDT102"})

    assert result.text == text
    assert result.dropped_codes == ()
    assert not result.changed


def test_code_the_user_said_is_not_a_hallucination():
    """用户自己说的代码允许回显，闸门只负责拦模型自己编的。"""
    text = "CS428 的先修要求目前没有官方记录。"
    result = ground_answer(text, allowed_codes=course_codes("CS428 和 CS429 哪个更难？"))

    assert result.text == text


def test_codes_are_normalized_across_separators():
    assert course_codes("CS-428 与 cs428") == {"CS428"}
    result = ground_answer("CS-428 是课程。", allowed_codes={"CS428"})
    assert result.changed is False


def test_evidence_ids_yield_their_course_code():
    """证据编号形如 `catalog-CMP330`，里面的代码要能抽出来，否则合法引用会被误删。"""
    assert course_codes("catalog-CMP330") == {"CMP330"}
    assert course_codes("hard-course-exists") == set()


@pytest.mark.parametrize(
    "text",
    ["ISO9001 认证", "GPT4 模型", "Python3 写法", "HTML5 前端", "B2B 平台",
     "v1.2.9 版本", "E-SCHEMA-INVALID 错误码", "uibe-2025-080910T-none 方案键"],
)
def test_non_course_tokens_are_not_matched(text):
    assert course_codes(text) == set()


def test_everything_forged_leaves_nothing():
    result = ground_answer("CS428 很好。\n\nMBA901 也不错。", allowed_codes=set())

    assert result.text == ""
    assert result.dropped_codes == ("CS428", "MBA901")
    assert result.withheld_blocks == 2


def test_empty_text_is_a_no_op():
    result = ground_answer("", allowed_codes={"CMP330"})

    assert result.text == ""
    assert not result.changed


def test_assert_course_grounded_raises_for_zero_tolerance_paths():
    with pytest.raises(errors.AIError) as exc:
        assert_course_grounded("答案引用了 CS428。", allowed_codes={"CMP330"})
    assert exc.value.code == errors.SCHEMA_INVALID
    assert exc.value.detail["codes"] == ["CS428"]

    assert_course_grounded("答案引用 CMP330。", allowed_codes={"CMP330"})

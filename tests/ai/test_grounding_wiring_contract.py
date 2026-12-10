"""D09 决策 1：Native 三层接地闸门的**接线契约**由组员3 负责，接口这边保持稳定。

组员1 只提供可被接线的纯函数与显式语义，不在本分支改 `native_runtime` 的接线。
本文件锁住三件事，防止后续改动把接线前提挪走：

1. `ground_answer` 的三个层级参数名与语义不变；
2. 三个层级各自的判定结果可被断言（接线方据此决定保留/删除/降级）；
3. D07 的单层签名仍可用（兼容既有调用）。
"""

from __future__ import annotations

import inspect

from ai.grounding import course_codes, ground_answer

REQUIRED = ("verified_codes", "reported_codes", "mentionable_codes", "current_curriculum")


def test_ground_answer_signature_is_stable():
    parameters = inspect.signature(ground_answer).parameters
    for name in REQUIRED:
        assert name in parameters, f"接线依赖的参数 {name} 丢失"
    assert all(parameters[name].default is not inspect.Parameter.empty for name in REQUIRED)


def test_verified_layer_can_state_official_facts():
    result = ground_answer("BDT210 是 3 学分。", verified_codes={"BDT210"})
    assert result.text == "BDT210 是 3 学分。"
    assert not result.changed


def test_reported_layer_cannot_be_upgraded_to_official():
    result = ground_answer("BDT210 已核实为 3 学分。", reported_codes={"BDT210"})
    assert "已核实" not in result.text
    assert result.unverified_claims == ("BDT210",)


def test_mentionable_layer_survives_discussion_but_not_official_claims():
    kept = ground_answer("你提到的 BDT210 想换掉？", mentionable_codes={"BDT210"})
    assert kept.text == "你提到的 BDT210 想换掉？"
    dropped = ground_answer("BDT210 是必修课。", mentionable_codes={"BDT210"})
    assert dropped.text == ""
    assert dropped.unverified_claims == ("BDT210",)


def test_missing_layer_means_hallucination():
    result = ground_answer("建议加选 BDT210。", verified_codes={"BDT208"})
    assert result.text == ""
    assert result.dropped_codes == ("BDT210",)


def test_single_layer_signature_still_works():
    assert ground_answer("BDT210 是 3 学分。", allowed_codes={"BDT210"}).text == "BDT210 是 3 学分。"
    assert course_codes("catalog-CMP330 与 CS-428") == {"CMP330", "CS428"}

"""D7 验收（AI 侧）：硬性学分上下限的结构化解析。

D7 的起点是组员4 在集成核验中指出的断点：`constraints.credit_bounds` 在
`ai/intent_schema.py` 里根本没有键，AI 产不出来，后端的 `WRITABLE` 白名单再全也白搭。
本文件只锁 AI 侧这一层，落库与求解归组员3 / 组员4。

覆盖组员3 本轮点名的第 1、2、3 项：

1. 硬性上下限与**固定学分**（min == max）都要能解析成结构化字段；
2. 「尽量修 18」是软目标（`goal.target_credits`），「必须修 18」是硬下限
   （`constraints.credit_bounds`）——这两件事落到不同字段，不能混；
3. 学分约束的局部修改（只改一边）、撤销（remove）与非法区间（澄清而非自动调序）。

判据：AI 侧永远不"修正"用户的数字。下限大于上限时**问清楚**，不替用户把 20/10 改成 10/20。
"""

from __future__ import annotations

import pytest

from ai.adapters.to_v3 import context_to_v3, project_to_v3
from ai.intent_parser import IntentParser, MockTable
from ai.intent_schema import ClarifyReason, ConstraintKey, IntentOperation, Scope
from ai.resolution import CREDIT_BOUND_CEILING, normalize_credit_bounds
from ai.turn_context import TurnContext
from backend.app.contracts.v3 import CurriculumKey

FIN = CurriculumKey(cohort=2024, major_code="DEMO-FIN", program_track="none",
                    curriculum_id="fin-2024", curriculum_version="mock-v1")

BOUNDS_ACTIVE = [{"key": "credit_bounds", "action": "add", "scope": "current_plan",
                  "params": {"min_credits": 16, "max_credits": 20, "hard": True}}]


def make_context(**extra) -> TurnContext:
    base = {"request_id": "req-d7", "student_id": "stu-1", "session_id": "sess-1",
            "curriculum": FIN, "turn_index": 1, "state_version": 1}
    base.update(extra)
    return TurnContext.model_validate(base)


def parse(text: str, intent: dict, **extra):
    """用内存样例表模拟"模型的产出"，再看消解层把它收敛成什么。"""

    entry = {"case_id": "inline", "text": text, "match": [], "intent": intent}
    parser = IntentParser(mode="mock", table=MockTable([entry]))
    return parser.parse(text, make_context(**extra))


def bounds_of(result) -> dict:
    items = [item for item in result.constraints
             if item.key is ConstraintKey.CREDIT_BOUNDS]
    assert len(items) == 1, f"期望恰好一条 credit_bounds，实际 {len(items)}"
    return dict(items[0].params)


# ---------------------------------------------------------------- 1. 软目标 / 硬边界分流


def test_preference_soft_target_is_not_a_hard_bound():
    """「尽量修 18」是软目标：走 goal，不产 credit_bounds。

    反过来（把软目标写成硬边界）会让求解器把"尽量"当成淘汰条件，
    分数明明可行的方案会被 CREDIT_BOUNDS 全部淘汰。
    """

    result = parse("这学期尽量修 18 学分",
                   {"operation": "UPDATE_GOAL", "goal": {"target_credits": 18, "partial": True}})

    assert result.operation is IntentOperation.UPDATE_GOAL
    assert result.goal is not None and result.goal.target_credits == 18
    assert result.constraints == []


def test_mandatory_target_is_a_hard_lower_bound():
    """「必须修 18」是硬下限：走 constraints.credit_bounds，不是 goal。"""

    result = parse(
        "这学期必须修满 18 学分",
        {"operation": "ADD_CONSTRAINT",
         "constraints": [{"key": "credit_bounds", "action": "add", "scope": "current_plan",
                          "params": {"min_credits": 18, "hard": True}}]},
    )

    assert result.operation is IntentOperation.ADD_CONSTRAINT
    assert result.goal is None
    assert result.constraints[0].key is ConstraintKey.CREDIT_BOUNDS
    assert result.constraints[0].scope is Scope.CURRENT_PLAN
    assert bounds_of(result) == {"min_credits": 18, "hard": True, "partial": True}


def test_soft_and_hard_in_same_turn_are_carried_separately():
    """「尽量 18，但不许超过 22」：软目标与硬上限同时存在，各走各的通道。"""

    result = parse(
        "尽量修 18 学分，但最多别超过 22 学分",
        {"operation": "ADD_CONSTRAINT",
         "goal": {"target_credits": 18, "partial": True},
         "constraints": [{"key": "credit_bounds", "action": "add", "scope": "current_plan",
                          "params": {"max_credits": 22, "hard": True}}]},
    )

    assert result.goal is not None and result.goal.target_credits == 18
    assert bounds_of(result)["max_credits"] == 22


# ---------------------------------------------------------------- 2. 固定学分与区间


def test_fixed_credits_become_equal_bounds():
    """「固定 18 学分」= min == max，不新增字段——同义才不会被后端当成两种约束。"""

    result = parse(
        "这学期必须正好 18 学分",
        {"operation": "ADD_CONSTRAINT",
         "constraints": [{"key": "credit_bounds", "action": "add", "scope": "current_plan",
                          "params": {"fixed_credits": 18, "hard": True}}]},
    )

    assert bounds_of(result) == {"min_credits": 18, "max_credits": 18, "hard": True}


def test_closed_interval_keeps_both_ends():
    result = parse(
        "这学期学分控制在 18 到 20 之间",
        {"operation": "ADD_CONSTRAINT",
         "constraints": [{"key": "credit_bounds", "action": "add", "scope": "current_plan",
                          "params": {"min_credits": 18, "max_credits": 20, "hard": True}}]},
    )

    assert bounds_of(result) == {"min_credits": 18, "max_credits": 20, "hard": True}


@pytest.mark.parametrize(
    "params, expected",
    [
        ({"min": 18}, {"min_credits": 18}),
        ({"minimum_credits": 18}, {"min_credits": 18}),
        ({"lower_bound": "18"}, {"min_credits": 18}),
        ({"min_credits": "18 学分"}, {"min_credits": 18}),
        ({"upper": 22.0}, {"max_credits": 22}),
        ({"maximum_credits": "22"}, {"max_credits": 22}),
    ],
)
def test_alias_and_numeric_strings_are_normalized(params, expected):
    """模型的键名与数字写法都不固定；不归一，同一个上下限会变成两条 state。"""

    result = parse(
        "这学期学分有要求",
        {"operation": "ADD_CONSTRAINT",
         "constraints": [{"key": "credit_bounds", "action": "add",
                          "scope": "current_plan", "params": params}]},
    )

    got = bounds_of(result)
    for key, value in expected.items():
        assert got[key] == value


def test_integer_bounds_are_written_as_integers():
    """18.0 与 18 等价，但证据与后端日志里混着两种写法没法比对。"""

    result = parse(
        "学分下限 18 上限 20",
        {"operation": "ADD_CONSTRAINT",
         "constraints": [{"key": "credit_bounds", "action": "add", "scope": "current_plan",
                          "params": {"min_credits": 18.0, "max_credits": 20.0}}]},
    )

    got = bounds_of(result)
    assert (got["min_credits"], got["max_credits"]) == (18, 20)
    assert all(type(got[key]) is int for key in ("min_credits", "max_credits"))


# ---------------------------------------------------------------- 3. 局部修改与撤销


def test_single_sided_update_is_marked_partial():
    """只说了上限就只写上限：补另一边等于替用户改掉它（他看不见当前下限）。"""

    result = parse(
        "把学分上限改成 22",
        {"operation": "ADD_CONSTRAINT",
         "constraints": [{"key": "credit_bounds", "action": "add", "scope": "current_plan",
                          "params": {"max_credits": 22, "hard": True}}]},
        effective_state=BOUNDS_ACTIVE,
    )

    assert bounds_of(result) == {"max_credits": 22, "hard": True, "partial": True}


def test_removal_clears_params():
    """REVOKE 只带 target：v3 的 REMOVE 带 value 会被契约直接拒绝。"""

    result = parse(
        "取消学分限制",
        {"operation": "REMOVE_CONSTRAINT",
         "constraints": [{"key": "credit_bounds", "action": "remove",
                          "scope": "current_plan", "params": {"min_credits": 18}}]},
        effective_state=BOUNDS_ACTIVE,
    )

    assert result.operation is IntentOperation.REMOVE_CONSTRAINT
    assert result.constraints[0].action == "remove"
    assert dict(result.constraints[0].params) == {}


def test_remove_written_as_add_constraint_is_corrected():
    """真实模型常把「取消学分限制」写成 ADD_CONSTRAINT + action=remove。"""

    result = parse(
        "把学分限制去掉",
        {"operation": "ADD_CONSTRAINT",
         "constraints": [{"key": "credit_bounds", "action": "remove",
                          "scope": "current_plan"}]},
        effective_state=BOUNDS_ACTIVE,
    )

    assert result.operation is IntentOperation.REMOVE_CONSTRAINT


def test_revoke_credit_bounds_is_not_a_plan_rollback():
    """「撤销学分限制」含回滚词「撤销」，但它是取消约束，不是回滚方案版本。

    不挡这一下，用户会被问「要撤回到哪一版方案」——完全答非所问。
    """

    result = parse(
        "撤销学分限制",
        {"operation": "ADD_CONSTRAINT",
         "constraints": [{"key": "credit_bounds", "action": "remove",
                          "scope": "current_plan"}]},
        effective_state=BOUNDS_ACTIVE,
    )

    assert result.operation is IntentOperation.REMOVE_CONSTRAINT
    assert result.clarification is None


# ---------------------------------------------------------------- 4. 非法区间：澄清，不自动调序


def test_reversed_bounds_are_clarified_not_swapped():
    result = parse(
        "这学期学分最少 20 最多 10",
        {"operation": "ADD_CONSTRAINT",
         "constraints": [{"key": "credit_bounds", "action": "add", "scope": "current_plan",
                          "params": {"min_credits": 20, "max_credits": 10, "hard": True}}]},
    )

    assert result.clarification is not None
    assert result.clarification.reason is ClarifyReason.INVALID_CREDIT_BOUNDS
    assert result.constraints == []
    assert "下限" in result.clarification.question and "上限" in result.clarification.question


def test_negative_bound_is_clarified():
    result = parse(
        "学分下限 -6",
        {"operation": "ADD_CONSTRAINT",
         "constraints": [{"key": "credit_bounds", "action": "add", "scope": "current_plan",
                          "params": {"min_credits": -6, "hard": True}}]},
    )

    assert result.clarification is not None
    assert result.clarification.reason is ClarifyReason.INVALID_CREDIT_BOUNDS


def test_graduation_total_credits_is_questioned():
    """160 不可能是学期学分；这多半是把毕业总学分当成了学期上下限。"""

    result = parse(
        "这学期必须修 160 学分",
        {"operation": "ADD_CONSTRAINT",
         "constraints": [{"key": "credit_bounds", "action": "add", "scope": "current_plan",
                          "params": {"min_credits": 160, "hard": True}}]},
    )

    assert result.clarification is not None
    assert result.clarification.reason is ClarifyReason.INVALID_CREDIT_BOUNDS
    assert "总学分" in result.clarification.question
    assert CREDIT_BOUND_CEILING < 160


def test_unreadable_value_is_clarified():
    result = parse(
        "学分上下限改成差不多二十",
        {"operation": "ADD_CONSTRAINT",
         "constraints": [{"key": "credit_bounds", "action": "add", "scope": "current_plan",
                          "params": {"min_credits": "二十几吧", "max_credits": 22}}]},
    )

    assert result.clarification is not None
    assert result.clarification.reason is ClarifyReason.INVALID_CREDIT_BOUNDS


# ---------------------------------------------------------------- 5. 归一函数的单元级边界


def test_duplicate_bounds_collapse_into_one_state_key():
    """两条 credit_bounds 落同一个 state 键，不合并就是后写覆盖前写。"""

    items = [
        {"key": "credit_bounds", "action": "add", "params": {"min_credits": 18}},
        {"key": "credit_bounds", "action": "add", "params": {"max_credits": 20}},
    ]
    notes: list[str] = []
    merged, clarify = normalize_credit_bounds(items, "18 到 20 学分", notes, {})

    assert clarify is None
    assert len(merged) == 1
    assert merged[0]["params"]["min_credits"] == 18
    assert merged[0]["params"]["max_credits"] == 20


def test_add_and_remove_in_one_sentence_is_ambiguous():
    items = [
        {"key": "credit_bounds", "action": "add", "params": {"min_credits": 18}},
        {"key": "credit_bounds", "action": "remove"},
    ]
    _, clarify = normalize_credit_bounds(items, "改成 18 又取消", [], {})

    assert clarify is not None
    assert clarify["clarification"]["reason"] == ClarifyReason.CONFLICTING_CONSTRAINT.value


def test_non_bounds_constraints_pass_through_untouched():
    items = [{"key": "avoid_early_class", "action": "add", "params": {}}]
    merged, clarify = normalize_credit_bounds(items, "别排早八", [], {})

    assert clarify is None and merged is items


# ---------------------------------------------------------------- 6. 投影与记忆边界


def test_projection_carries_credit_bounds_without_loss():
    """投影层零改动就该通——key 是 Identifier、params 是 JsonValue，都在既有契约内。"""

    result = parse(
        "这学期必须修满 18 学分",
        {"operation": "ADD_CONSTRAINT",
         "constraints": [{"key": "credit_bounds", "action": "add", "scope": "current_plan",
                          "params": {"min_credits": 18, "hard": True}}]},
    )
    projection = project_to_v3(result, context=context_to_v3(make_context()))
    payload = projection.payload

    assert projection.losses == []
    assert payload["intent_type"] == "PREFERENCE_UPDATE"
    carried = [item for item in payload["constraints"] if item["key"] == "credit_bounds"]
    assert len(carried) == 1
    assert carried[0]["params"]["min_credits"] == 18
    assert carried[0]["params"]["hard"] is True


def test_credit_bounds_does_not_become_a_long_term_memory_proposal():
    """硬边界随方案走，不是跨方案的长期偏好；不产提案就不会被后端写进记忆表。"""

    result = parse(
        "以后每学期都必须修 18 学分",
        {"operation": "ADD_CONSTRAINT",
         "constraints": [{"key": "credit_bounds", "action": "add", "scope": "long_term",
                          "params": {"min_credits": 18, "hard": True}}]},
    )

    assert result.constraints[0].scope is Scope.LONG_TERM
    assert result.requires_confirmation is True
    assert result.memory is None

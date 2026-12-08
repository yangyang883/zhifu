"""D07 回归：记忆目标 ID 防伪 + 两个学分语义缺陷。

对应组员3 本轮定的三条决策：
1. 模型只能引用**后端实际下发且属于本动作合法目标集合**的记忆 ID；
   自造 ID 不得进入业务动作，要澄清（target_confirmation_required）。
2. 多个合法对象而用户没点名 → 澄清，不擅自选取。
3. 学分路线仍是 `goal.credit_range` + `credit_limits.py`，只修两处语义：
   - 局部修改上限（只给一端）必须可解析，不能整条 schema 拒绝；
   - 「撤销学分限制」撤的是条件，不是把课表回滚到上一版。
"""

from __future__ import annotations

from ai.intent_parser import IntentParser, MockTable
from ai.intent_schema import (
    ConstraintKey,
    IntentOperation,
    IntentStatus,
    Scope,
    normalize_model_payload,
)
from ai.prompts.pathpilot_v1_2 import render_turn_context
from ai.resolution import apply, mentions_credit_limit
from ai.turn_context import PendingMemory, TurnContext
from backend.app.contracts.v3 import CurriculumKey

CURRICULUM = CurriculumKey(cohort=2025, major_code="080910T", program_track="none",
                           curriculum_id="uibe-2025-080910T-none", curriculum_version="1")

COURSE_GROUP = PendingMemory(memory_id="9e788a4e-b5ab-5338-880c-34a89c66941c",
                             key="preferred_course_groups", value="通识课程",
                             scope=Scope.LONG_TERM, source="qwen", status="pending")
EARLY_CLASS = PendingMemory(memory_id="7a2b3c4d-2222-4b3c-9d4e-1f2a3b4c5d6e",
                            key="avoid_early_class", value="true",
                            scope=Scope.LONG_TERM, source="qwen", status="pending")
CONFIRMED = PendingMemory(memory_id="5f1c0e9a-1111-4a2b-8c3d-0a1b2c3d4e5f",
                          key="preferred_course_groups", value="通识课程",
                          scope=Scope.LONG_TERM, source="qwen", status="confirmed")
FORGED = "preferred_course_groups_long_term_2025_080910T"


def context(*, pending=None, candidates=(), version=4) -> TurnContext:
    fields = dict(request_id="d07", student_id="workflow-demo", session_id="sess-1",
                  curriculum=CURRICULUM, turn_index=3, state_version=version)
    if pending is not None:
        fields["pending_memory"] = pending
    if candidates:
        fields["pending_memory_candidates"] = list(candidates)
    return TurnContext(**fields)


def intent(**overrides) -> dict:
    payload = dict(request_id="d07", prompt_version="pathpilot-intent-v1.2.9", source="qwen",
                   model="qwen-plus", operation=IntentOperation.CONFIRM_MEMORY.value,
                   status=IntentStatus.OK.value, confidence=0.9, read_only=False,
                   requires_confirmation=True)
    payload.update(overrides)
    return payload


def memory_entry(key="preferred_course_groups", value="通识课程") -> dict:
    return {"key": key, "value": value, "scope": Scope.LONG_TERM.value,
            "confirm_required": True}


# ---------------------------------------------------------------- 一、ID 防伪


def test_forged_memory_id_is_rejected_even_if_model_insists():
    """模型自己拼的 ID（key_scope_cohort_major）不得进入业务动作。"""

    result = apply(intent(memory_id=FORGED, memory=memory_entry()), "确认刚才的长期偏好",
                   context(pending=None, candidates=()))
    assert result.clarified
    assert result.payload["clarification"]["reason"] == "target_confirmation_required"
    assert "memory_id" not in result.payload  # 假 ID 必须被剥掉，不能顺着往下走
    assert any("拒绝非合法目标 ID" in note for note in result.notes)


def test_backend_provided_id_is_accepted_and_entry_taken_from_candidate():
    result = apply(intent(memory_id=COURSE_GROUP.memory_id), "确认刚才的长期偏好",
                   context(pending=COURSE_GROUP, candidates=[COURSE_GROUP]))
    assert not result.clarified
    assert result.payload["memory_id"] == COURSE_GROUP.memory_id
    assert result.payload["memory"]["key"] == COURSE_GROUP.key
    assert result.payload["memory"]["value"] == COURSE_GROUP.value


def test_delete_only_accepts_confirmed_objects():
    """删除只作用于已生效偏好；候选还 pending 时不能拿它当删除目标。"""

    result = apply(intent(operation=IntentOperation.DELETE_MEMORY.value,
                          memory_id=COURSE_GROUP.memory_id),
                   "取消上一条偏好", context(pending=COURSE_GROUP, candidates=[COURSE_GROUP]))
    assert result.clarified
    assert result.payload["clarification"]["reason"] == "target_confirmation_required"
    assert any("status=pending" in note for note in result.notes)


def test_delete_accepts_confirmed_candidate():
    result = apply(intent(operation=IntentOperation.DELETE_MEMORY.value), "删除之前确认的课程偏好",
                   context(candidates=[CONFIRMED]))
    assert not result.clarified
    assert result.payload["memory_id"] == CONFIRMED.memory_id


def test_two_candidates_are_clarified_when_user_did_not_pick():
    result = apply(intent(), "确认刚才的长期偏好",
                   context(candidates=[COURSE_GROUP, EARLY_CLASS]))
    assert result.clarified
    assert result.payload["clarification"]["reason"] == "target_confirmation_required"
    listed = result.payload["clarification"]["question"]
    assert "2 条" in listed and "早八" in listed


def test_model_must_not_pick_among_two_candidates_on_its_own():
    """真实模型会自己挑一条（它给了 key），用户没说哪条——这不是指认，必须澄清。"""

    result = apply(intent(memory=memory_entry(key="preferred_course_groups")),
                   "确认刚才的长期偏好", context(candidates=[COURSE_GROUP, EARLY_CLASS]))
    assert result.clarified
    assert result.payload["clarification"]["reason"] == "target_confirmation_required"


def test_two_candidates_with_explicit_pick_is_resolved():
    """用户点名「早八」——这是用户指认，不是 AI 擅自选取。"""

    result = apply(intent(), "确认那条早八偏好",
                   context(candidates=[COURSE_GROUP, EARLY_CLASS]))
    assert not result.clarified
    assert result.payload["memory_id"] == EARLY_CLASS.memory_id


def test_id_and_key_disagree_is_clarified():
    result = apply(intent(memory_id=EARLY_CLASS.memory_id,
                          memory=memory_entry(key="preferred_course_groups")),
                   "确认那条早八偏好", context(candidates=[EARLY_CLASS]))
    assert result.clarified
    assert result.payload["clarification"]["reason"] == "target_confirmation_required"


def test_no_candidate_at_all_is_missing_field():
    result = apply(intent(), "确认刚才的长期偏好", context(candidates=()))
    assert result.clarified
    assert result.payload["clarification"]["reason"] == "missing_field"


def test_mock_scripted_ids_stay_legal_but_qwen_does_not():
    """mock 表是测试自带脚本，不是模型生成；真实模式必须走白名单。"""

    rows = [{"text": "确认偏好mem-x", "intent": {"operation": "CONFIRM_MEMORY",
                                                 "memory_id": "mem-x",
                                                 "requires_confirmation": True,
                                                 "memory": memory_entry()}}]
    parser = IntentParser(mode="mock", table=MockTable(rows))
    result = parser.parse("确认偏好mem-x", context(candidates=()))
    assert result.memory_id == "mem-x"      # mock：照脚本走，交给后端校验归属

    strict = apply(intent(memory_id="mem-x", memory=memory_entry()), "确认偏好mem-x",
                   context(candidates=()), enforce_legal_ids=True)
    assert strict.clarified                   # qwen：同一句话必须澄清


def test_candidates_are_rendered_into_prompt():
    rendered = render_turn_context(context(candidates=[COURSE_GROUP, EARLY_CLASS]))
    assert COURSE_GROUP.memory_id in rendered and EARLY_CLASS.memory_id in rendered
    assert "可操作记忆候选" in rendered


# ---------------------------------------------------------------- 二、学分区间


def test_local_credit_bound_modification_is_accepted_with_one_null_side():
    """「把上限改成 22 学分」——真实模型吐 `[null, 22]`，以前整条 E-SCHEMA-INVALID。"""

    payload = intent(operation=IntentOperation.UPDATE_GOAL.value,
                     goal={"credit_range": [None, 22], "partial": False})
    notes = normalize_model_payload(payload)
    assert any("credit_range" in note for note in notes)
    result = apply(payload, "把上限改成 22 学分", context())
    assert not result.clarified
    assert result.payload["goal"]["credit_range"] == [None, 22]


def test_credit_range_accepts_dict_and_drops_empty_bounds():
    payload = intent(operation=IntentOperation.UPDATE_GOAL.value,
                     goal={"credit_range": {"min": "18"}})
    normalize_model_payload(payload)
    assert payload["goal"]["credit_range"] == [18, None]

    empty = intent(operation=IntentOperation.UPDATE_GOAL.value,
                   goal={"credit_range": [None, None]})
    normalize_model_payload(empty)
    assert empty["goal"]["credit_range"] is None


def test_soft_target_does_not_inherit_a_credit_range():
    """「把目标学分改成 15」是软目标：就算模型顺手给了区间，也要撤掉。"""

    payload = intent(operation=IntentOperation.UPDATE_GOAL.value,
                     goal={"target_credits": 15, "credit_range": [15, 15], "partial": True})
    result = apply(payload, "把目标学分改成15，其他要求保持不变。", context())
    assert result.payload["goal"]["credit_range"] is None
    assert result.payload["goal"]["target_credits"] == 15
    assert any("软目标" in note for note in result.notes)


def test_hard_credit_statement_keeps_the_range():
    payload = intent(operation=IntentOperation.UPDATE_GOAL.value,
                     goal={"credit_range": [None, 22]})
    result = apply(payload, "这学期最多别超过 22 学分", context())
    assert result.payload["goal"]["credit_range"] == [None, 22]


def test_goal_dialect_fields_are_folded_not_rejected():
    """模型把 min/max 写在 goal 里、partial 写成"是"——都不能让整轮被拒。"""

    payload = intent(operation=IntentOperation.UPDATE_GOAL.value,
                     goal={"min_credits": 6, "max_credits": 8, "partial": "是"})
    notes = normalize_model_payload(payload)
    assert payload["goal"] == {"credit_range": [6, 8], "partial": True}
    assert any("min_credits" in note for note in notes)
    from ai.intent_schema import GoalUpdate
    assert GoalUpdate(**payload["goal"]).credit_range == (6, 8)


def test_credit_goal_validates_one_sided_range():
    from ai.intent_schema import GoalUpdate

    assert GoalUpdate(credit_range=(18, None)).credit_range == (18, None)
    assert GoalUpdate(credit_range=(None, 22)).credit_range == (None, 22)


# ---------------------------------------------------------------- 三、撤销语义


def test_credit_limit_revocation_is_not_plan_rollback():
    """「撤销学分限制」撤的是本轮条件；有上一版方案也不能变成 ROLLBACK_PLAN。"""

    bounded = context(version=4)
    payload = intent(operation=IntentOperation.REMOVE_CONSTRAINT.value,
                     constraints=[{"key": "credit_target", "action": "remove",
                                   "params": {}, "scope": Scope.CURRENT_PLAN.value}])
    result = apply(payload, "撤销学分限制", bounded)
    # 旧实现：命中"撤销"→ ROLLBACK_PLAN → 去要 plan_version。
    assert result.payload["clarification"]["reason"] == "unsupported_operation"
    assert result.payload["clarification"]["missing_fields"] == ["credit_bounds"]
    assert "plan_version" not in result.payload["clarification"]["missing_fields"]
    assert result.payload["operation"] != IntentOperation.ROLLBACK_PLAN.value
    assert mentions_credit_limit("撤销学分限制")


def test_real_plan_rollback_still_rewrites():
    """别的"撤销"语义不能被这条规则误伤。"""

    payload = intent(operation=IntentOperation.ADD_CONSTRAINT.value,
                     constraints=[{"key": ConstraintKey.AVOID_FRIDAY.value,
                                   "action": "add", "params": {}, "scope": Scope.CURRENT_PLAN.value}])
    result = apply(payload, "撤销刚才那个改动，改回去", context(version=4,
                                                             candidates=()))
    assert result.clarified                            # 没有上一版 → 要版本号
    assert result.payload["clarification"]["reason"] == "missing_field"


def test_credit_key_from_model_does_not_block_other_valid_constraints():
    """同一句里既撤学分又撤早八：学分键丢掉，早八照常执行。"""

    payload = intent(operation=IntentOperation.REMOVE_CONSTRAINT.value,
                     constraints=[{"key": "credit_bounds", "action": "remove",
                                   "params": {}, "scope": Scope.CURRENT_PLAN.value},
                                  {"key": ConstraintKey.AVOID_EARLY_CLASS.value,
                                   "action": "remove", "params": {},
                                   "scope": Scope.CURRENT_PLAN.value}])
    result = apply(payload, "取消学分限制，早八也不要了", context())
    assert [item["key"] for item in result.payload["constraints"]] == ["avoid_early_class"]

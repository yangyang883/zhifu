"""D5 验收（AI 侧）：记忆抽取、作用域判定与"只提案"。

判据来自十天清单 D5（组员1 行）与组员3 的 D04 反馈：
1. 「这次 / 这周」不写长期；「以后 / 每次 / 再也 / 别再」一律 long_term + 待确认；
2. 「别再给我排早八」是新增/强化偏好，不是删除；点名已有偏好说「不要了」才是移除；
3. 删除长期偏好走 DELETE_MEMORY，缺 ID 必须澄清，不许拿 key 当身份；
4. 换专业只给身份线索：不产生删除约束，不把旧方案课程转成学业事实；
5. 偏好键规范化：同义表述收敛到同一 key / 同一 content（后端按内容去重的前提）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai.adapters.to_v3 import context_to_v3, project_to_v3
from ai.intent_parser import IntentParser, MockTable
from ai.intent_schema import ConstraintKey, IntentOperation, IntentResult, Scope
from ai.memory_keys import (
    LONG_TERM_KEYS,
    MEMORY_LABELS,
    PORTABLE_CURRICULUM,
    PORTABLE_KEYS,
    canonical_content,
    canonical_memory_key,
    canonical_value,
    dedup_curriculum_component,
    is_forget_request,
    is_portable,
    normalize_text,
    proposal_content,
)
from ai.prompts import PROMPT_VERSION
from ai.turn_context import TurnContext
from backend.app.contracts.v3 import CurriculumKey

FIN = CurriculumKey(cohort=2024, major_code="DEMO-FIN", program_track="none",
                    curriculum_id="fin-2024", curriculum_version="mock-v1")
FIXTURE = Path(__file__).resolve().parents[1] / "ai" / "fixtures" / "d05_memory.json"
ENTRIES = json.loads(FIXTURE.read_text(encoding="utf-8"))["entries"]

EARLY_CLASS_ACTIVE = [{"key": "avoid_early_class", "action": "add", "scope": "current_plan"}]


def make_context(**extra) -> TurnContext:
    base = {"request_id": "req-d5", "student_id": "stu-1", "session_id": "sess-1",
            "curriculum": FIN, "turn_index": 1, "state_version": 1}
    base.update(extra)
    return TurnContext.model_validate(base)


def parse(text: str, **extra):
    return IntentParser(mode="mock").parse(text, make_context(**extra))


# ---------------------------------------------------------------- 1. 样例逐条验收


@pytest.mark.parametrize("entry", ENTRIES, ids=[item["case_id"] for item in ENTRIES])
def test_fixture_entries_match_declared_expectations(entry):
    result = parse(entry["text"], effective_state=EARLY_CLASS_ACTIVE)
    expect = entry["expect"]

    if "scope" in expect:
        assert [item.scope.value for item in result.constraints] == [expect["scope"]], entry["case_id"]
    if "action" in expect:
        assert [item.action for item in result.constraints] == [expect["action"]], entry["case_id"]
    if "requires_confirmation" in expect:
        assert result.requires_confirmation is expect["requires_confirmation"], entry["case_id"]
    if "constraints" in expect:
        assert len(result.constraints) == expect["constraints"], entry["case_id"]
    if "clarify_reason" in expect:
        assert result.clarification is not None, entry["case_id"]
        assert result.clarification.reason.value == expect["clarify_reason"], entry["case_id"]
    if "missing" in expect:
        assert expect["missing"] in result.clarification.missing_fields, entry["case_id"]


# ---------------------------------------------------------------- 2. 作用域与待确认


def test_long_term_constraint_requires_confirmation():
    """「以后」不落长期就是漏了待确认——这条曾经真出过（D4 实测 confirm=False）。"""

    result = parse("以后每次期末周都尽量别给我排早八")
    assert [item.scope for item in result.constraints] == [Scope.LONG_TERM]
    assert result.requires_confirmation is True


def test_current_turn_constraint_does_not_require_confirmation():
    result = parse("这周先别排早八")
    assert [item.scope for item in result.constraints] == [Scope.CURRENT_PLAN]
    assert result.requires_confirmation is False


def test_schema_rejects_long_term_without_confirmation():
    """模型（或旧样例）漏了标志时，schema 必须拒绝，而不是让它悄悄生效。"""

    with pytest.raises(ValueError, match="requires_confirmation"):
        IntentResult(
            request_id="r", prompt_version=PROMPT_VERSION, source="mock",
            operation=IntentOperation.ADD_CONSTRAINT,
            constraints=[{"key": "avoid_early_class", "action": "add", "scope": "long_term"}],
        )


def test_long_term_projection_is_preference_update_without_action():
    result = parse("以后每次期末周都尽量别给我排早八")
    projection = project_to_v3(result, context=context_to_v3(make_context()))
    payload = projection.payload
    assert payload["intent_type"] == "PREFERENCE_UPDATE"
    assert payload["business_action"] is None
    assert payload["requires_confirmation"] is True
    assert payload["needs_clarification"] is False
    assert projection.losses == []


# ---------------------------------------------------------------- 3. 否定与删除方向


def test_dont_again_is_new_preference_not_removal():
    """「别再给我排早八」不是删除：它没有点名要撤销哪条，语义是"以后都别排"。"""

    result = parse("别再给我排早八了", effective_state=EARLY_CLASS_ACTIVE)
    constraining = [item for item in result.constraints if item.key is ConstraintKey.AVOID_EARLY_CLASS]
    assert constraining and constraining[0].action == "add"
    assert constraining[0].scope is Scope.LONG_TERM


def test_named_dismissal_still_removes():
    """点名已有偏好 + 取消语气，仍然走移除，不能被新规则带偏。"""

    result = parse("早八不要了", effective_state=EARLY_CLASS_ACTIVE)
    assert result.operation is IntentOperation.REMOVE_CONSTRAINT
    assert all(item.action == "remove" for item in result.constraints)


def test_forget_routes_to_delete_memory_and_asks_for_id():
    result = parse("忘掉我那条早八偏好")
    assert result.operation is IntentOperation.CLARIFY
    assert result.clarification is not None
    assert result.clarification.reason.value == "missing_field"
    assert "memory_id" in result.clarification.missing_fields


def test_forget_with_real_id_produces_delete_action():
    """有真实 ID 时不澄清：投影出 DELETE_MEMORY 提案，target 就是那条记忆。"""

    result = IntentResult(
        request_id="req-d5", prompt_version=PROMPT_VERSION, source="mock",
        operation=IntentOperation.DELETE_MEMORY, requires_confirmation=True,
        memory_id="mem-avoid-early-001",
        memory={"key": "avoid_early_class", "value": "true", "scope": "long_term",
                "confirm_required": True},
    )
    payload = project_to_v3(result, context=context_to_v3(make_context())).payload
    assert payload["business_action"] == {
        "action": "DELETE_MEMORY", "target_id": "mem-avoid-early-001",
        "target_version": None, "curriculum": None, "requires_confirmation": True,
    }


def test_soft_forget_phrase_is_detected():
    assert is_forget_request("别记着早八那件事了")
    assert is_forget_request("以后不用记着我的偏好")
    assert not is_forget_request("别再给我排早八")


# ---------------------------------------------------------------- 4. 换专业


def test_switch_drops_fact_scoped_constraint():
    """换专业句子里夹带的旧方案课程，不得作为事实约束流下去。"""

    result = parse("换成2025级数据科学，以前修的学分还算吗")
    assert result.operation is IntentOperation.SWITCH_CURRICULUM
    assert result.constraints == []
    assert result.memory is None
    assert result.requires_confirmation is False
    assert all(item.scope is not Scope.FACT for item in result.constraints)


def test_switch_without_target_clarifies():
    result = parse("我转专业了，以前修的课还算吗")
    assert result.operation is IntentOperation.CLARIFY
    assert result.clarification is not None
    assert "identity" in result.clarification.missing_fields


# ---------------------------------------------------------------- 5. 规范化键


@pytest.mark.parametrize("text", [
    "以后别给我排早八", "早八真的不行", "上午第一二节不要", "尽量避开早起",
])
def test_synonyms_map_to_one_canonical_key(text):
    assert canonical_memory_key(text) is ConstraintKey.AVOID_EARLY_CLASS


def test_canonical_content_is_stable_across_phrasings():
    """后端按 content 去重，所以同一偏好必须写出同一段字符串。"""

    a = canonical_content(canonical_memory_key("以后别给我排早八"))
    b = canonical_content(canonical_memory_key("上午第一二节不要"))
    assert a == b == "avoid_early_class=true"


def test_two_preferences_in_one_sentence_are_not_merged():
    """一句话两条偏好时返回 None：一条提案只能承载一件事，交给澄清或拆句。"""

    assert canonical_memory_key("早八和周五都不行") is None


def test_canonical_value_covers_every_mapped_key():
    for key in MEMORY_LABELS:
        if key in (ConstraintKey.MAX_WEEKLY_LOAD,):
            continue  # 数值型没有固定值，由目标字段承载
        assert canonical_value(key) == "true"


def test_normalize_text_ignores_punctuation_and_spacing():
    assert normalize_text(" 以后，都 别排早八！ ") == normalize_text("以后都别排早八")


# ---------------------------------------------------------------- 6. memory 提案（D5 补接）


def test_long_term_preference_produces_memory_proposal():
    """只给 constraints 是不够的：后端建候选、按 "key=value" 去重都要这条提案。"""

    result = parse("以后都尽量别给我排早八")
    assert result.memory is not None
    assert result.memory.key == "avoid_early_class"
    assert result.memory.value == "true"
    assert result.memory.scope is Scope.LONG_TERM
    assert result.memory.confirm_required is True
    assert result.memory.source_text == "以后都尽量别给我排早八"


def test_current_plan_scope_never_becomes_memory():
    """"这周先别排早八"只对当前方案有效，升成长期记忆就是越权。"""

    result = parse("这周先别排早八")
    assert result.memory is None
    assert result.requires_confirmation is False


def test_memory_value_matches_canonical_content():
    """提案里的 key/value 与去重用的 content 必须同出一处，否则后端拼不出唯一键。"""

    result = parse("以后都尽量别给我排早八")
    assert proposal_content(result.memory) == "avoid_early_class=true"
    assert proposal_content(result.memory) == canonical_content(ConstraintKey.AVOID_EARLY_CLASS)



# ---------------------------------------------------------------- 7. 学业事实（D5 补接）


def test_failed_course_with_code_produces_user_declared_candidate():
    """组员3 口径：先定位课程，再生成 FAILED / USER_DECLARED 候选。"""

    result = parse("我 DS201 挂了")
    assert len(result.fact_claims) == 1
    claim = result.fact_claims[0]
    assert claim.course.resolution == "resolved"
    assert claim.course.course_code == "DS201"
    assert claim.status == "FAILED"
    assert claim.source_type == "USER_DECLARED"
    assert claim.scope is Scope.FACT


def test_failed_fact_without_course_clarifies_and_keeps_no_claim():
    """课程不明确就澄清，不许拿猜测的课程名当代码，也不许先造一条候选。"""

    result = parse("我高数挂了")
    assert result.operation is IntentOperation.CLARIFY
    assert result.clarification.reason.value == "ambiguous_course_reference"
    assert result.clarification.missing_fields == ["course_code"]
    assert result.fact_claims == []


def test_fact_claim_is_declared_as_pending_channel_not_silently_dropped():
    """链路未接必须记账：有候选却进不了 v3，就是一条显式 loss，不是静默丢弃。"""

    result = parse("我 DS201 挂了")
    projection = project_to_v3(result)
    assert "FACT_CHANNEL_PENDING" in projection.losses
    assert "fact_claims" not in projection.payload["entities"]


def test_fact_question_is_not_treated_as_statement():
    """"以前修的还算吗"是在问规则，不是自报事实——不能被记成一条 FAILED/PASSED。"""

    result = parse("换成2025级数据科学，以前修的学分还算吗")
    assert result.fact_claims == []


# ---------------------------------------------------------------- 8. 换专业后偏好是否继续生效


def test_every_long_term_key_is_curriculum_portable():
    """裁定：作息类偏好与培养方案没有因果关系，换专业后必须继续生效。

    这条断言是「换专业不删除」的可执行形式：只保留记录但查不到，等于变相删除。
    """

    assert set(PORTABLE_KEYS) == set(LONG_TERM_KEYS)
    for key in LONG_TERM_KEYS:
        assert is_portable(key), key


def test_portable_preference_dedups_across_curricula():
    """同一偏好在新旧方案下必须落到同一个去重键，否则换专业就"忘了"。"""

    for key in PORTABLE_KEYS:
        before = dedup_curriculum_component(key, "fin-2024")
        after = dedup_curriculum_component(key, "ds-2025")
        assert before == after == PORTABLE_CURRICULUM, key


def test_unknown_key_is_not_promoted_to_global_scope():
    """词表外的键按方案绑定处理；没有方案键时宁可不给分量，也不许放大成全局。"""

    assert is_portable("include_course") is False
    assert dedup_curriculum_component("include_course", "fin-2024") == "fin-2024"
    assert dedup_curriculum_component("include_course", None) is None


def test_early_class_preference_survives_a_curriculum_switch():
    """端到端：先声明偏好，再换专业，偏好仍可被同一去重键召回。"""

    before = parse("以后都尽量别给我排早八")
    assert before.memory is not None
    switched = parse("换成2025级数据科学")
    assert switched.operation is IntentOperation.SWITCH_CURRICULUM

    key = before.memory.key
    assert dedup_curriculum_component(key, "fin-2024") == dedup_curriculum_component(key, "ds-2025")
    assert proposal_content(before.memory) == canonical_content(canonical_memory_key("以后别排早八"))

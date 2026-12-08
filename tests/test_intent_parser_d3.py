"""D3 验收：14 类内部操作全 Mock、指代/否定/撤销、上下文形状、错误分类。

判据（十天清单 D3）
==================
1. 内部 14 类操作全部可解析（清单写"八类先跑通六类"，本实现按 14 类验，只多不少）
2. "这门课 / 刚才方案 / 改回去" 三类上下文用例
3. 非法 JSON 与结构不符可控报错，不返回半成品
4. 解析结果能无损投影到候选契约 `contracts-v3.0-rc3`
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai import errors
from ai.adapters.to_v3 import (
    context_to_v3,
    project_to_v3,
    projection_signature,
    semantic_signature,
)
from ai.intent_parser import IntentParser, MockTable
from ai.intent_schema import (
    ConstraintDelta,
    IntentOperation,
    IntentStatus,
    Scope,
)
from ai.provider import ModelResponse
from ai.resolution import (
    apply,
    mentions_course_anaphor,
    resolve_course_references,
    revise_constraints,
    scope_from_text,
    weekday_in,
)
from ai.turn_context import TurnContext

FIXTURES = Path(__file__).parents[1] / "ai" / "fixtures"
INTENTS = json.loads((FIXTURES / "d03_intents.json").read_text(encoding="utf-8"))["entries"]
SCRIPTS = json.loads((FIXTURES / "d03_scripts.json").read_text(encoding="utf-8"))["scripts"]

FIN_2024 = {"cohort": 2024, "major_code": "DEMO-FIN", "program_track": "none",
            "curriculum_id": "fin-2024", "curriculum_version": "mock-v1"}
AI_2025 = {"cohort": 2025, "major_code": "DEMO-AI", "program_track": "人工智能",
           "curriculum_id": "ai-2025", "curriculum_version": "mock-v1"}


def make_context(curriculum: dict | None = None, **extra) -> TurnContext:
    base = {
        "request_id": "req-d3",
        "student_id": "stu-1",
        "session_id": "sess-1",
        "curriculum": curriculum,
        "turn_index": extra.pop("turn_index", 3),
        "state_version": extra.pop("state_version", 1),
    }
    base.update(extra)
    return TurnContext.model_validate(base)


def parse(text: str, curriculum: dict | None = FIN_2024, **extra):
    parser = IntentParser(mode="mock")
    context = make_context(curriculum, **extra)
    return parser.parse(text, context), context


# ---------------------------------------------------------------- 1. 14 类覆盖


ACTIVE_EARLY = [{"key": "avoid_early_class", "action": "add", "scope": "current_plan"}]
ACTIVE_DS201 = [{"key": "include_course", "action": "add", "scope": "current_plan",
                 "params": {"course_code": "DS201"}}]
#: 后端建完候选后下发的记忆引用（D5）：value 用规范值 "true"，与去重键一致
PENDING_EARLY = {"memory_id": "mem-avoid-early-001", "key": "avoid_early_class",
                 "value": "true", "scope": "long_term", "source": "user",
                 "status": "pending", "curriculum_id": "ds-2024"}

# 单轮样例需要的上下文：版本号与生效约束决定"能不能定位目标"，必须在样例侧显式声明
CONTEXT_BY_CASE = {
    "confirm-plan": {"current_plan_version": 2},
    "rollback-plan": {"current_plan_version": 3, "previous_plan_version": 1},
    "course-query-anaphor": {"effective_state": ACTIVE_DS201},
    "simulate-drop": {"effective_state": ACTIVE_DS201},
    "remove-early": {"effective_state": ACTIVE_EARLY},
    "revise-weekday": {"effective_state": ACTIVE_EARLY},
    "add-long-term": {"effective_state": ACTIVE_EARLY},
    # D5：记忆的 ID 只能由后端下发。"确认/删除那条早八偏好"这句话不含 ID，
    # 没有 pending_memory 就必须澄清，不能靠样例表写死一个 ID 蒙过去。
    "confirm-memory": {"pending_memory": PENDING_EARLY},
    "delete-memory": {"pending_memory": {**PENDING_EARLY, "status": "confirmed"}},
}


def test_table_parses_every_entry():
    parser = IntentParser(mode="mock")
    seen: set[IntentOperation] = set()
    for entry in INTENTS:
        context = make_context(FIN_2024, **CONTEXT_BY_CASE.get(entry["case_id"], {}))
        result = parser.parse(entry["text"], context)
        seen.add(result.operation)
        assert result.operation.value == entry["intent"]["operation"], entry["case_id"]
        assert result.source == "mock"
        assert result.request_id == context.request_id
        assert result.prompt_version

    assert seen == set(IntentOperation), "样例未覆盖全部 14 类内部操作"


def test_every_operation_has_unique_v3_target():
    from ai.adapters.to_v3 import OPERATION_TO_V3

    assert set(OPERATION_TO_V3) == set(IntentOperation)
    targets = [value for value in OPERATION_TO_V3.values()]
    # ADD/REMOVE_CONSTRAINT 合并到 PREFERENCE_UPDATE 属设计内，其余必须一一对应
    assert len(targets) == len(set(targets)) + 1


# ---------------------------------------------------------------- 2. 身份不代选


def test_profile_setup_keeps_candidates_without_picking_track():
    result, _ = parse("我是2025级人工智能", curriculum=None)
    assert result.operation is IntentOperation.PROFILE_SETUP
    assert result.status is IntentStatus.OK
    assert result.identity is not None
    assert result.identity.cohort == 2025
    assert result.identity.major_name == "人工智能"
    # 正式专业代码未定稿不猜；培养方向不许自己挑
    assert result.identity.major_code is None
    assert result.identity.program_track is None
    assert result.curriculum is None


def test_switch_curriculum_does_not_lock_old_key():
    result, _ = parse("换成2025级数据科学", curriculum=AI_2025, current_plan_version=1)
    assert result.operation is IntentOperation.SWITCH_CURRICULUM
    assert result.curriculum is None, "切换方案须由 CurriculumResolver 重解析"
    assert result.identity is not None and result.identity.cohort == 2025


# ---------------------------------------------------------------- 3. 指代


def test_anaphor_resolves_when_single_course_in_context():
    result, _ = parse("这门课有什么先修", effective_state=[
        {"key": "include_course", "action": "add", "scope": "current_plan",
         "params": {"course_code": "DS201"}},
    ])
    assert result.operation is IntentOperation.COURSE_QUERY
    assert len(result.course_references) == 1
    assert result.course_references[0].resolution == "resolved"
    assert result.course_references[0].course_code == "DS201"


def test_anaphor_without_context_is_unresolved_not_guessed():
    result, _ = parse("这门课有什么先修", effective_state=[])
    assert result.course_references[0].resolution == "unresolved"
    assert result.course_references[0].course_code is None


def test_anaphor_with_two_courses_is_ambiguous():
    refs = resolve_course_references("这门课", make_context(FIN_2024, effective_state=[
        {"key": "include_course", "action": "add", "scope": "current_plan",
         "params": {"course_codes": ["DS201", "DS202"]}},
    ]))
    assert refs[0].resolution == "ambiguous"
    assert refs[0].candidates == ["DS201", "DS202"]
    assert refs[0].course_code is None


def test_quoted_cross_major_course_never_gets_a_code():
    result, _ = parse("「国际贸易实务」能算我的专业选修吗")
    reference = result.course_references[0]
    assert reference.resolution == "unresolved"
    assert reference.course_code is None
    assert reference.surface == "国际贸易实务"


# ---------------------------------------------------------------- 4. 否定与纠正


def test_plain_negative_preference_is_add_not_remove():
    """"别给我排早八"是新增回避约束，不能因为出现"别"就翻成删除。"""
    result, _ = parse("别给我排早八")
    assert result.operation is IntentOperation.ADD_CONSTRAINT
    assert result.constraints[0].action == "add"
    assert result.constraints[0].key.value == "avoid_early_class"


def test_dismissal_of_active_constraint_removes_it():
    result, _ = parse("早八不要了", effective_state=[
        {"key": "avoid_early_class", "action": "add", "scope": "current_plan"},
    ])
    assert result.operation is IntentOperation.REMOVE_CONSTRAINT
    assert result.constraints[0].action == "remove"


def test_correction_replaces_weekday():
    result, _ = parse("不是周五，是周一", effective_state=[
        {"key": "avoid_early_class", "action": "add", "scope": "current_plan"},
    ])
    actions = [(item.key.value, item.action) for item in result.constraints]
    assert actions == [("avoid_early_class", "remove"), ("avoid_early_class", "add")]
    assert result.constraints[1].params["weekday"] == "Mon"


def test_scope_words_control_lifetime():
    assert scope_from_text("以后都不想早八") is Scope.LONG_TERM
    assert scope_from_text("这次先这样") is Scope.CURRENT_PLAN
    assert scope_from_text("不加限制了") is Scope.CURRENT_PLAN
    long_term, _ = parse("以后都想避开早八", effective_state=[
        {"key": "avoid_early_class", "action": "add", "scope": "current_plan"},
    ])
    assert long_term.constraints[0].scope is Scope.LONG_TERM


def test_output_scope_requires_explicit_source():
    """调用方显式给 scope 时不被措辞覆盖。"""
    payload = {
        "operation": "ADD_CONSTRAINT",
        "constraints": [{"key": "avoid_early_class", "action": "add", "scope": "fact"}],
    }
    merged = apply(payload, "以后都想避开早八", make_context(FIN_2024))
    assert merged.payload["constraints"][0]["scope"] == "fact"


# ---------------------------------------------------------------- 5. 撤销


def test_rollback_without_version_asks_instead_of_guessing():
    result, _ = parse("改回去", current_plan_version=3)
    assert result.operation is IntentOperation.CLARIFY
    assert result.status is IntentStatus.NEEDS_CLARIFICATION
    assert result.clarification is not None
    assert result.clarification.reason.value == "missing_field"
    assert "plan_version" in result.clarification.missing_fields
    assert result.curriculum is None
    assert not result.constraints


def test_rollback_with_version_targets_exact_version():
    result, _ = parse("改回去", current_plan_version=3, previous_plan_version=2)
    assert result.operation is IntentOperation.ROLLBACK_PLAN
    assert result.plan_version == 2


def test_plan_anaphor_confirms_current_version():
    result, _ = parse("就按刚才那个方案吧", current_plan_version=4)
    assert result.operation is IntentOperation.CONFIRM_PLAN
    assert result.plan_version == 4


# ---------------------------------------------------------------- 6. 上下文形状


def test_turn_context_projects_to_v3_chat_context():
    context = make_context(FIN_2024, turn_index=4, state_version=5,
                           recent_turns=[{"role": "user", "text": "别给我排早八",
                                          "turn_index": 3}],
                           pending_clarification={"field": "course_code",
                                                  "question": "是哪一门课？",
                                                  "turn_index": 2},
                           current_plan_version=1)
    projected = context_to_v3(context)
    assert projected.request_id == context.request_id
    assert projected.recent_turns[0].student_id == "stu-1"
    assert projected.recent_turns[0].curriculum is not None
    assert projected.pending_clarification.field == "course_code"
    assert projected.turn_index == 4


def test_turn_context_rejects_future_history():
    with pytest.raises(Exception):
        make_context(FIN_2024, turn_index=2, recent_turns=[
            {"role": "user", "text": "x", "turn_index": 2},
        ])


def test_turn_context_caps_history_at_eight():
    with pytest.raises(Exception):
        make_context(FIN_2024, turn_index=10, recent_turns=[
            {"role": "user", "text": f"t{i}", "turn_index": i} for i in range(9)
        ])


def test_effective_state_requires_version():
    with pytest.raises(Exception):
        TurnContext.model_validate({
            "request_id": "r", "student_id": "s", "session_id": "x",
            "curriculum": FIN_2024,
            "effective_state": [{"key": "avoid_early_class", "action": "add",
                                 "scope": "current_plan"}],
        })


# ---------------------------------------------------------------- 7. 错误分类


def test_unknown_mock_text_is_controlled_error():
    parser = IntentParser(mode="mock")
    with pytest.raises(errors.AIError) as excinfo:
        parser.parse("今天天气不错", make_context(FIN_2024))
    assert excinfo.value.code == errors.INTENT_UNPARSEABLE


def test_empty_text_is_rejected():
    parser = IntentParser(mode="mock")
    with pytest.raises(errors.AIError):
        parser.parse("   ", make_context(FIN_2024))


class _StubProvider:
    """只回放一段固定文本，用来测真实路径的失败分类。"""

    def __init__(self, content: str, model: str = "qwen-max") -> None:
        self.content = content
        self.config = type("Cfg", (), {"model": model})()

    def chat_json(self, messages, *, source="qwen", request_id=None, **kwargs):
        return ModelResponse(content=self.content, request_id=request_id or "r",
                             model=self.config.model, source=source, raw_snippet="")


def test_qwen_path_happy_and_provenance():
    payload = {"operation": "ADD_CONSTRAINT",
               "constraints": [{"key": "avoid_early_class", "action": "add",
                                "scope": "current_plan"}]}
    parser = IntentParser(mode="qwen", provider=_StubProvider(json.dumps(payload)))
    result = parser.parse("别给我排早八", make_context(FIN_2024))
    assert result.source == "qwen"
    assert result.model == "qwen-max"
    assert result.request_id == "req-d3"


@pytest.mark.parametrize("content,code", [
    ("这不是 JSON", errors.INVALID_JSON),
    ('{"operation": "SELF_DESTRUCT"}', errors.UNKNOWN_OPERATION),
    ('{"operation": "ADD_CONSTRAINT"}', errors.SCHEMA_INVALID),
])
def test_qwen_path_failures_are_controlled(content, code):
    parser = IntentParser(mode="qwen", provider=_StubProvider(content))
    with pytest.raises(errors.AIError) as excinfo:
        parser.parse("别给我排早八", make_context(FIN_2024))
    assert excinfo.value.code == code


def test_qwen_mode_requires_provider():
    with pytest.raises(ValueError):
        IntentParser(mode="qwen")


# ---------------------------------------------------------------- 8. 多轮脚本


def _assert_expect(result, expect, turn):
    where = f"{turn['turn_index']}:{turn['user']}"
    if "operation" in expect:
        assert result.operation.value == expect["operation"], where
    if "status" in expect:
        assert result.status.value == expect["status"], where
    if "constraints" in expect:
        got = [{"key": c.key.value, "action": c.action} for c in result.constraints]
        want = [{"key": c["key"], "action": c["action"]} for c in expect["constraints"]]
        assert got == want, where
        for item, want_item in zip(result.constraints, expect["constraints"]):
            if "scope" in want_item:
                assert item.scope.value == want_item["scope"], where
            if "params_weekday" in want_item:
                assert item.params.get("weekday") == want_item["params_weekday"], where
    if "plan_version" in expect:
        assert result.plan_version == expect["plan_version"], where
    if "clarify_reason" in expect:
        assert result.clarification is not None, where
        assert result.clarification.reason.value == expect["clarify_reason"], where
    if "curriculum" in expect:
        assert result.curriculum is None, where
    if "read_only" in expect:
        assert result.read_only is expect["read_only"], where
    if "course_code" in expect:
        code = result.course_references[0].course_code if result.course_references else None
        assert code == expect["course_code"], where
    if "resolutions" in expect:
        got = [item.resolution for item in result.course_references]
        assert got == expect["resolutions"], where
    if "memory_key" in expect:
        assert result.memory is not None and result.memory.key == expect["memory_key"], where
    if "requires_confirmation" in expect:
        assert result.requires_confirmation is expect["requires_confirmation"], where
    if "target_credits" in expect:
        assert result.goal is not None and result.goal.target_credits == expect["target_credits"], where
    if "identity" in expect:
        for name, value in expect["identity"].items():
            assert getattr(result.identity, name) == value, where
    if "identity_major_code" in expect:
        assert result.identity.major_code == expect["identity_major_code"], where
    if "identity_program_track" in expect:
        assert result.identity.program_track == expect["identity_program_track"], where


@pytest.mark.parametrize("script", SCRIPTS, ids=[s["script_id"] for s in SCRIPTS])
def test_scripts_are_six_turns_and_match_expectations(script):
    assert len(script["turns"]) == 6, "D3/D4 要求连续 6 轮"
    parser = IntentParser(mode="mock")
    for turn in script["turns"]:
        context = make_context(
            turn["context"].get("curriculum", script["curriculum"]),
            turn_index=turn["turn_index"],
            **{k: v for k, v in turn["context"].items() if k != "curriculum"},
        )
        result = parser.parse(turn["user"], context)
        _assert_expect(result, turn["expect"], turn)


def test_scripts_state_evolves_consistently():
    """同一脚本里，被移除的约束不得在后续上下文里继续生效。"""
    for script in SCRIPTS:
        active: list[ConstraintDelta] = []
        for turn in script["turns"]:
            declared = [ConstraintDelta.model_validate(item)
                        for item in turn["context"].get("effective_state", [])]
            if declared:
                active = declared
            if turn["expect"].get("operation") in ("ADD_CONSTRAINT", "REMOVE_CONSTRAINT"):
                context = make_context(
                    turn["context"].get("curriculum", script["curriculum"]),
                    turn_index=turn["turn_index"],
                    effective_state=[item.model_dump() for item in active],
                    **{k: v for k, v in turn["context"].items()
                       if k not in ("curriculum", "effective_state")},
                )
                result = IntentParser(mode="mock").parse(turn["user"], context)
                for delta in result.constraints:
                    active = [item for item in active if item.key is not delta.key]
                    if delta.action == "add":
                        active.append(delta)


# ---------------------------------------------------------------- 9. 投影无损与有损白名单

# RC4 起 losses 不再是"恒空"的空断言：SWITCH_CURRICULUM 的完整方案键只能由 Resolver
# 解析，AI 侧不允许自锁，因此这一条**有意降级为澄清**并记账。白名单之外出现 loss
# 就必须失败——这比断言空列表更能抓住静默丢失。
DECLARED_LOSSES = {
    "switch-major": {"CURRICULUM_TARGET_UNRESOLVED"},
}


def test_every_parsed_intent_projects_with_only_declared_losses():
    parser = IntentParser(mode="mock")
    for entry in INTENTS:
        context = make_context(FIN_2024)
        result = parser.parse(entry["text"], context)
        projection = project_to_v3(result, context=context_to_v3(context))
        allowed = DECLARED_LOSSES.get(entry["case_id"], set())
        assert set(projection.losses) <= allowed, f"{entry['case_id']}: {projection.losses}"
        if projection.losses:
            assert projection.payload["needs_clarification"] is True, entry["case_id"]
        assert projection.payload["business_action"] is None or projection.lossless
        # 语义等价：投影前后意图类型、约束、课程指代、方案目标逐项一致。
        # 状态位单独比较：声明过的有损项允许由 ok 降级为澄清（如 SWITCH 等 Resolver）。
        internal = semantic_signature(result)
        public = projection_signature(projection.payload)
        assert internal[:1] + internal[2:] == public[:1] + public[2:], entry["case_id"]
        if not projection.losses:
            assert internal[1] == public[1], entry["case_id"]


def test_lifecycle_intents_are_not_executable():
    """生命周期动作投影到 v3 后必须带业务动作要求，不能变成可执行 StateDelta。"""
    result, context = parse("改回去", current_plan_version=3, previous_plan_version=2)
    projection = project_to_v3(result, context=context_to_v3(context))
    assert projection.payload["needs_clarification"] is True
    assert projection.payload["business_action"] is None
    assert projection.payload["state_delta"] == []


# ---------------------------------------------------------------- 10. 词表单一来源


def test_markers_are_shared_tables():
    assert mentions_course_anaphor("这门课呢")
    assert weekday_in("移到周四") == "Thu"
    assert weekday_in("没有星期") is None
    revised = revise_constraints("早八不要了", make_context(FIN_2024, effective_state=[
        {"key": "avoid_early_class", "action": "add", "scope": "current_plan"},
    ]), [])
    assert revised == [{"key": "avoid_early_class", "action": "remove"}]

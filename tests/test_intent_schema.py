"""D1 意图契约验收测试（组员1）。

对应十天清单 D1「当天验收判据」：
1. 6 个 Mock 样例（3 正常 + 3 冲突）均可 `model_validate`；
2. 不使用真实密钥；
3. 输入"2025级人工智能"保留身份候选但不自行挑培养方向。

另含负向用例（契约必须拒绝的写法）与 v3 投影损失登记，作为契约异议的可执行证据。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from ai.adapters.to_v3 import OPERATION_TO_V3, project_to_v3
from ai.intent_schema import (
    INTENT_SCHEMA_VERSION,
    PROMPT_VERSION,
    Clarification,
    ConstraintDelta,
    IntentOperation,
    IntentResult,
    IntentStatus,
    MemoryProposal,
    ProgramIdentity,
    Scope,
)

REPO = Path(__file__).resolve().parents[1]
MOCK_FILE = REPO / "ai" / "mock_intents.json"
SWITCH_FILE = REPO / "ai" / "fixtures" / "cohort-switch.json"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


MOCK = _load(MOCK_FILE)
SWITCH = _load(SWITCH_FILE)
ALL_CASES = [*MOCK["cases"], *SWITCH["cases"]]


# ---------------------------------------------------------------- 基本结构

def test_schema_and_prompt_version_are_declared():
    assert MOCK["schema_version"] == INTENT_SCHEMA_VERSION == "intent-v1"
    assert MOCK["prompt_version"] == PROMPT_VERSION
    assert SWITCH["prompt_version"] == PROMPT_VERSION


def test_mock_dataset_has_three_normal_and_three_conflict():
    kinds = [case["kind"] for case in MOCK["cases"]]
    assert kinds.count("normal") == 3
    assert kinds.count("conflict") == 3
    assert len(MOCK["cases"]) == 6


# ---------------------------------------------------------------- 六个样例必须通过

@pytest.mark.parametrize("case", MOCK["cases"], ids=[c["case_id"] for c in MOCK["cases"]])
def test_six_mock_intents_validate(case):
    """D1 判据 1：3 正常 + 3 冲突样例均可 model_validate。"""
    result = IntentResult.model_validate(case["expected"])
    assert result.schema_version == INTENT_SCHEMA_VERSION
    assert result.request_id
    assert result.prompt_version == PROMPT_VERSION


@pytest.mark.parametrize("case", SWITCH["cases"], ids=[c["case_id"] for c in SWITCH["cases"]])
def test_cohort_switch_fixtures_validate(case):
    """双届切换 fixture 同样必须全部合法。"""
    IntentResult.model_validate(case["expected"])


# ---------------------------------------------------------------- D1 判据 2：不使用真实密钥

def test_mock_data_uses_no_real_credentials():
    """D1 判据 2：Mock 数据里不得出现任何真实凭据痕迹。"""
    for path in (MOCK_FILE, SWITCH_FILE):
        text = path.read_text(encoding="utf-8")
        for marker in ("sk-", "Bearer ", "api_key", "QWEN_API_KEY"):
            assert marker not in text, f"{path.name} 不应包含 {marker}"


@pytest.mark.parametrize("case", MOCK["cases"], ids=[c["case_id"] for c in MOCK["cases"]])
def test_mock_cases_are_marked_mock(case):
    result = IntentResult.model_validate(case["expected"])
    assert result.source == "mock"
    assert result.model is None


# ---------------------------------------------------------------- D1 判据 3：双届身份不自行选方向

def test_2025_ai_keeps_identity_without_picking_track():
    """D1 判据 3：输入"2025级人工智能"只保留身份，不挑培养方向。"""
    case = next(c for c in SWITCH["cases"] if c["case_id"] == "switch-01-cohort-and-major-name-only")
    result = IntentResult.model_validate(case["expected"])

    assert result.operation is IntentOperation.SWITCH_CURRICULUM
    assert result.identity is not None
    assert result.identity.cohort == 2025
    assert result.identity.major_name == "人工智能"
    # 正式专业代码未定稿 → 不许猜
    assert result.identity.major_code is None
    # 方向未确认 → 不许自己选
    assert result.identity.program_track is None
    # 不许锁定方案键
    assert result.curriculum is None
    assert result.status is IntentStatus.NEEDS_CLARIFICATION
    assert result.clarification is not None
    assert "program_track" in result.clarification.missing_fields


def test_same_major_across_cohorts_keeps_candidates_and_asks():
    """两届同名专业时必须保留候选并追问，不得默认取任一届。"""
    case = next(c for c in SWITCH["cases"] if c["case_id"] == "switch-02-two-cohorts-same-major")
    result = IntentResult.model_validate(case["expected"])

    assert len(result.identity_candidates) == 2
    assert {c.cohort for c in result.identity_candidates} == {2024, 2025}
    assert result.curriculum is None
    assert result.status is IntentStatus.NEEDS_CLARIFICATION


def test_cross_cohort_request_is_rejected():
    """跨届混用是错误态，不是澄清态。"""
    case = next(c for c in MOCK["cases"] if c["case_id"] == "conflict-03-cross-cohort")
    result = IntentResult.model_validate(case["expected"])

    assert result.status is IntentStatus.ERROR
    assert result.error_code == "E-CROSS-CURRICULUM"
    assert result.constraints == []
    assert result.clarification is None


# ---------------------------------------------------------------- 作用域与只读

def test_normal_create_plan_keeps_constraints_in_current_plan():
    case = next(c for c in MOCK["cases"] if c["case_id"] == "normal-01-create-plan")
    result = IntentResult.model_validate(case["expected"])

    assert result.operation is IntentOperation.CREATE_PLAN
    assert {c.key.value for c in result.constraints} == {"target_credits", "avoid_early_class"}
    assert all(c.scope is Scope.CURRENT_PLAN for c in result.constraints)
    assert result.memory is None  # 本轮条件不得升级为长期记忆


def test_simulation_is_read_only():
    case = next(c for c in MOCK["cases"] if c["case_id"] == "normal-03-simulate")
    result = IntentResult.model_validate(case["expected"])

    assert result.read_only is True
    assert result.memory is None
    assert result.course_references[0].resolution == "resolved"


# ---------------------------------------------------------------- 负向用例

def _base(**overrides) -> dict:
    payload = {
        "request_id": "neg-001",
        "prompt_version": PROMPT_VERSION,
        "source": "mock",
        "operation": "CREATE_PLAN",
        "status": "ok",
    }
    payload.update(overrides)
    return payload


@pytest.mark.parametrize(
    "overrides,reason",
    [
        ({"unknown_field": 1}, "未知字段一律拒绝"),
        ({"source": "qwen"}, "真实调用必须记录 model"),
        ({"operation": "CLARIFY", "status": "ok"}, "CLARIFY 必须配合澄清态"),
        (
            {"operation": "CLARIFY", "status": "needs_clarification"},
            "澄清态必须给出 clarification",
        ),
        (
            {
                "operation": "SWITCH_CURRICULUM",
                "identity": {"cohort": 2025},
                "curriculum": {
                    "cohort": 2025,
                    "major_code": "DEMO-DS",
                    "program_track": "standard",
                    "curriculum_id": "demo-ds-2025",
                    "curriculum_version": "mock-v1",
                },
            },
            "切换方案不得直接锁旧键",
        ),
        (
            {"operation": "UPDATE_GOAL"},
            "UPDATE_GOAL 必须给出 goal",
        ),
        (
            {"operation": "CONFIRM_MEMORY"},
            "确认记忆必须给出 memory",
        ),
        (
            {
                "operation": "SIMULATE_CHANGE",
                "course_references": [{"surface": "X", "resolution": "resolved"}],
            },
            "模拟必须 read_only",
        ),
        (
            {"status": "error"},
            "错误态必须给 error_code",
        ),
        (
            {"status": "needs_clarification", "clarification": {"reason": "missing_field", "question": "?"},
             "constraints": [{"key": "avoid_friday", "action": "add"}]},
            "非 ok 状态不得携带约束",
        ),
    ],
)
def test_invalid_intents_are_rejected(overrides, reason):
    with pytest.raises(ValidationError):
        IntentResult(**_base(**overrides))


def test_identity_and_curriculum_must_agree():
    with pytest.raises(ValidationError):
        IntentResult(
            **_base(
                identity={"cohort": 2024, "major_code": "DEMO-CS", "major_name": "数据科学"},
                curriculum={
                    "cohort": 2025,
                    "major_code": "DEMO-DS",
                    "program_track": "standard",
                    "curriculum_id": "demo-ds-2025",
                    "curriculum_version": "mock-v1",
                },
            )
        )


def test_memory_proposal_must_be_long_term_and_confirmed():
    with pytest.raises(ValidationError):
        IntentResult(
            **_base(
                operation="ADD_CONSTRAINT",
                constraints=[{"key": "avoid_friday", "action": "add"}],
                memory={"key": "avoid_friday", "value": "以后周五不留课", "scope": "current_plan"},
                requires_confirmation=True,
            )
        )


# ---------------------------------------------------------------- v3 投影与契约异议

def test_projection_preserves_structured_intent():
    """RC preserves structured constraints and request provenance."""
    case = next(c for c in MOCK["cases"] if c["case_id"] == "normal-01-create-plan")
    result = IntentResult.model_validate(case["expected"])

    projection = project_to_v3(result)
    assert projection.lossless
    assert projection.payload["request_id"] == result.request_id
    assert projection.payload["confidence"] == result.confidence
    assert [item["scope"] for item in projection.payload["constraints"]] == [
        item.scope.value for item in result.constraints
    ]
    assert projection.payload["constraints"][0]["params"] == result.constraints[0].params
    assert not projection.payload["state_delta"]


def test_lifecycle_operations_are_named_and_unresolved_target_cannot_execute():
    assert set(OPERATION_TO_V3) == set(IntentOperation)

    result = IntentResult(
        request_id="neg-proj-001",
        prompt_version=PROMPT_VERSION,
        source="mock",
        operation="CONFIRM_MEMORY",
        memory={"key": "avoid_early", "value": "以后尽量避开早八"},
        requires_confirmation=True,
    )
    projection = project_to_v3(result)
    assert projection.payload["intent_type"] == "CONFIRM_MEMORY"
    assert projection.payload["needs_clarification"]
    assert projection.payload["business_action"] is None
    assert not projection.payload["state_delta"]

import json
from pathlib import Path
from typing import get_args

import pytest
from pydantic import ValidationError

from ai.adapters.to_v3 import OPERATION_TO_V3, assert_v3_compatible, project_to_v3
from ai.intent_schema import IntentResult as NativeIntent
from backend.app.chat_context import ChatContextBuilder
from backend.app.contracts import v3
from backend.app.db.connection import ConflictError, ScopeError, connect
from backend.app.db.migration_runner import migrate
from backend.app.db.repository import PlanRepository
from backend.app.db.seed_demo import DEMO_KEYS, seed_demo
from backend.app.db.transactions import transaction

KEY = DEMO_KEYS[0]


@pytest.fixture
def store():
    with connect(":memory:") as db:
        migrate(db, demo=True)
        seed_demo(db)
        yield db


def context(db):
    return ChatContextBuilder(db).build(
        request_id="rc4", trusted_student_id="sim-a", session_id="sim-s1",
    )


def test_unbound_student_history_requires_matching_session_and_identity(store):
    turn = dict(student_id="sim-b", session_id="sim-s2", turn_index=0, role="user", text="你好")
    args = dict(request_id="rc4", session_id="sim-s2", recent_turns=[turn], turn_index=1)
    builder = ChatContextBuilder(store)
    assert builder.build(trusted_student_id="sim-b", **args).recent_turns[0].curriculum is None
    with pytest.raises(ScopeError):
        builder.build(trusted_student_id="sim-a", **args)
    with pytest.raises(ValidationError):
        v3.ChatContext(**args)
    with pytest.raises(ValidationError):
        builder.build(trusted_student_id="sim-b", **{**args, "recent_turns": [{**turn, "curriculum": KEY}]})


def test_plan_references_and_read_only_validation(store):
    assert context(store).current_plan is None
    with transaction(store):
        for version, status in ((2, "superseded"), (9, "confirmed")):
            plan = v3.PlanVersion(plan_id="real", version=version, status=status,
                                  student_id="sim-a", curriculum=KEY, created_at="2026-01-01T00:00:00Z")
            PlanRepository(store).add("sim-a", "sim-s1", plan, simulated=False)

    current = context(store)
    assert (current.state_version, current.current_plan.version, current.previous_plan.version) == (0, 9, 2)
    for invalid in (
        current.current_plan.model_copy(update={"student_id": "sim-b"}),
        current.current_plan.model_copy(update={"curriculum": DEMO_KEYS[-1]}),
        current.current_plan.model_copy(update={"status": "simulation"}),
    ):
        with pytest.raises(ValidationError):
            v3.ChatContext.model_validate({**current.model_dump(), "current_plan": invalid.model_dump()})

    native = NativeIntent(request_id="rc4", prompt_version="rc4", source="mock",
                          operation="ROLLBACK_PLAN", plan_version=2)
    public = v3.IntentResult.model_validate(assert_v3_compatible(native, context=current).payload)
    action = public.business_action
    assert action == v3.BusinessAction(action="ROLLBACK_PLAN", target_id="real", target_version=2, curriculum=KEY)
    validate = ChatContextBuilder(store).validate_plan_proposal
    owner = dict(trusted_student_id="sim-a", session_id="sim-s1", expected_state_version=0)
    before = store.total_changes
    with transaction(store):
        assert validate(action, **owner) == current.previous_plan
        with pytest.raises(ConflictError):
            validate(action, **{**owner, "expected_state_version": 9})
        for change in ({"target_version": 1}, {"curriculum": DEMO_KEYS[-1]}, {"target_id": "sim-plan"}):
            with pytest.raises(ScopeError):
                validate(action.model_copy(update=change), **owner)
    assert store.total_changes == before
    assert project_to_v3(native).losses == ["PLAN_TARGET_UNRESOLVED"]
    with pytest.raises(ValidationError):
        NativeIntent.model_validate(native.model_dump(exclude={"plan_version"}))
    with pytest.raises(ValidationError):
        v3.BusinessAction(action="EXECUTE", target_id="real")


def test_projection_diagnostics_and_semantics():
    native = NativeIntent(
        request_id="rc4", prompt_version="rc4", source="mock", operation="ADD_CONSTRAINT",
        constraints=[dict(key="avoid_friday", action="add", scope="current_plan",
                          params={"day": 5}, source_text="周五不要排课")],
    )
    public = v3.IntentResult.model_validate(assert_v3_compatible(native).payload)
    assert public.intent_type == OPERATION_TO_V3[native.operation]
    assert public.constraints[0].model_dump(exclude_none=True) == native.constraints[0].model_dump(
        mode="json", exclude_none=True,
    )
    raw = native.model_dump()
    del raw["constraints"][0]["scope"]
    projected = project_to_v3(NativeIntent.model_validate(raw))
    assert projected.losses == ["SCOPE_REQUIRED"]
    assert projected.payload["clarification_info"]["reason"] == "SCOPE_REQUIRED"
    with pytest.raises(ValidationError):
        NativeIntent.model_validate({**raw, "unknown_field": True})


def test_documented_enums_match_contract():
    root = Path(__file__).resolve().parents[1]
    doc = (root / "docs/contracts-v3.md").read_text(encoding="utf-8")
    for enum in (v3.Source, v3.CoverageStatus, v3.IntentResult.model_fields["intent_type"].annotation):
        assert all(f"`{value}`" in doc for value in get_args(enum))

    examples = json.loads((root / "artifacts/contracts-v3-rc4/examples.json").read_text(encoding="utf-8"))
    v3.IntentResult.model_validate(examples["intent"])
    v3.BusinessAction.model_validate(examples["business_action"])

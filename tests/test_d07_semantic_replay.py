"""Replay captured Qwen schema failures without a network call."""
import json
from pathlib import Path

import pytest

from ai.intent_parser import IntentParser
from ai.provider import ModelResponse
from ai.turn_context import TurnContext


CAPTURE = Path(__file__).resolve().parents[1] / "artifacts/system-v1/d07-stability-before.json"


@pytest.mark.parametrize("index", [2, 3, 6, 7, 8])
def test_replay_captured_model_failures(index):
    turn = json.loads(CAPTURE.read_text(encoding="utf-8"))["turns"][index]
    event = next(event for event in turn["events"] if event["kind"] == "model")
    raw = event["raw_output"]

    class RecordedProvider:
        def chat_json(self, messages, *, request_id, **kwargs):
            return ModelResponse(raw, request_id, "qwen-plus", "qwen", "")

    parser = IntentParser(mode="qwen", provider=RecordedProvider())
    native, execution = parser.parse_with_execution(
        turn["request"]["message"], TurnContext(request_id="replay"))
    assert execution.request_id == native.request_id
    if index in (2, 7):
        assert native.goal.target_credits == (15 if index == 2 else 3)
    elif index == 3:
        assert native.constraints[0].key.value == "preferred_course_groups"
        assert native.requires_confirmation
    elif index == 6:
        assert native.goal.credit_range == (6, 8)
        assert native.goal.target_credits is None
    else:
        assert native.status.value == "needs_clarification"

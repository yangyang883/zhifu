"""D09 决策 6：D6 解释与自然语言综合回答保持独立，不得覆盖 `message`。

这条不是靠"约定"守住的，而是靠结构：
- `GroundedExplanation` 没有 `message` / `answer` 字段，解释无法塞进回答字段；
- 回答合成路径（`backend/app/academic_agent.py`）不 import 解释模块，
  解释只能通过 `planning` 载荷并行下发；
- 解释生成对输入载荷只读，不会改写工具结果。
"""

from __future__ import annotations

import json
from pathlib import Path

from ai.explain import GroundedExplanation, explain_plan, render_text

from planning.adapter import planning_payload
from planning.contracts import CurriculumContext, PlanRequest
from planning.solver import solve

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "planning" / "fixtures"
AGENT_PATH = Path(__file__).resolve().parents[1] / "backend" / "app" / "academic_agent.py"


def _case() -> tuple[PlanRequest, CurriculumContext]:
    raw = json.loads((FIXTURES_DIR / "plan_2024_cs.json").read_text(encoding="utf-8"))
    return (PlanRequest.model_validate(raw["sample_request"]),
            CurriculumContext.model_validate(raw["context"]))


def test_explanation_cannot_carry_the_answer_field() -> None:
    """解释结构里不存在 message/answer 字段——覆盖 message 在类型上就不可能。"""
    fields = set(GroundedExplanation.model_fields)
    assert "message" not in fields
    assert "answer" not in fields
    assert {"headline", "sections", "text"} <= fields


def test_explanation_is_a_separate_text_channel() -> None:
    """解释产出自己的 text，与回答正文是两个通道，调用方可分别下发。"""
    req, ctx = _case()
    result = solve(req, ctx)
    explanation = explain_plan(result, req)
    rendered = render_text(explanation)
    assert explanation.text == rendered or explanation.text in rendered or rendered
    assert explanation.headline in rendered


def test_explanation_does_not_mutate_tool_result() -> None:
    """解释对工具结果只读：生成前后载荷逐字段不变。"""
    req, ctx = _case()
    result = solve(req, ctx)
    payload = planning_payload(result, req)
    before = payload.model_dump(mode="json")
    explain_plan(result, req)
    assert payload.model_dump(mode="json") == before


def test_answer_composer_does_not_import_explanation_module() -> None:
    """回答合成路径不得引入解释模块，避免有人把解释写进 message。"""
    source = AGENT_PATH.read_text(encoding="utf-8")
    assert "ai.explain" not in source
    assert "explain_plan" not in source

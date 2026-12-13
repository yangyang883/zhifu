"""组员1 · 十天清单 D8：多届回归集驱动。

数据在 `tests/ai/regressions_multi_cohort.json`，本文件只负责把它跑起来。
两条判据直接对应清单：
- **无法核实不造答**：目录缺字段或本轮没读学籍时，事实核验不删也不确认；
- **Qwen 不得绕过业务约束**：正文工具请求只在"整体是一次调用、已注册、参数过同一套
  schema"时还原；业务动作（`propose_action`）与未注册工具一律报错。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai import errors
from ai.agent_protocol import parse_agent_message, tool_validators
from ai.factcheck import CourseFact, TurnFacts, revise

CASES = json.loads((Path(__file__).resolve().parents[1] / "ai" / "regressions_multi_cohort.json")
                   .read_text(encoding="utf-8"))["cases"]

#: 取自开发目录真实字段（initialize_dev 导入）：BDT208 2 学分 / BDT210 3 学分。
#: 回归只验证"核验逻辑"，不复制任何他届的课程组规则。
BASE_COURSES = {
    "BDT208": CourseFact("BDT208", "深度学习理论与实践", 2.0, "专业课程"),
    "BDT209": CourseFact("BDT209", "数据结构与算法分析", 4.0, "专业课程"),
    "BDT210": CourseFact("BDT210", "机器学习", 3.0, "专业课程"),
}

TOOLS = [{"type": "function", "function": {
    "name": "recommend_courses", "description": "recommend",
    "parameters": {
        "type": "object",
        "properties": {"goal": {"type": "string"},
                       "queries": {"type": "array", "items": {"type": "string"}}},
        "required": ["goal", "queries"],
        "additionalProperties": False,
    },
}}]


def build_facts(case: dict) -> TurnFacts:
    courses = dict(BASE_COURSES)
    for code, spec in (case.get("courses_override") or {}).items():
        courses[code] = CourseFact(code, spec["name"], spec["credits"], spec["category"])
    extra = case.get("facts") or {}
    return TurnFacts(
        courses=courses,
        passed=frozenset(extra.get("passed", [])),
        declared=frozenset(extra.get("declared", [])),
        in_progress=frozenset(extra.get("in_progress", [])),
        simulated=frozenset(extra.get("simulated", [])),
        records_read=bool(extra.get("records_read", False)),
        records_complete=bool(extra.get("records_complete", False)),
    )


def run_factcheck(case: dict) -> None:
    report = revise(case["input"], build_facts(case))
    expect = case["expect"]
    if expect.get("text_empty") is True:
        assert report.text == "", f"{case['id']}: 期望整句删除，实际 {report.text!r}"
    elif expect.get("text_empty") is False:
        assert report.text != "", f"{case['id']}: 期望保留，实际被删除"
    kinds = sorted(item.kind for item in report.violations)
    assert kinds == sorted(expect.get("kinds", [])), f"{case['id']}: 违规类别 {kinds}"
    if "p0" in expect:
        assert bool(report.p0) is expect["p0"], f"{case['id']}: P0 标记不符"


def run_protocol(case: dict) -> None:
    expect = case["expect"]
    message = {"role": "assistant", "content": case["input"]}
    if "raises" in expect:
        with pytest.raises(errors.AIError) as caught:
            parse_agent_message(message, "stop", tool_validators(TOOLS), frozenset())
        assert caught.value.code == expect["raises"], f"{case['id']}: {caught.value.code}"
        return
    content, calls = parse_agent_message(message, "stop", tool_validators(TOOLS), frozenset())
    if expect.get("content_null"):
        assert content is None, f"{case['id']}: 正文调用不能被当成回答"
    assert len(calls) == expect.get("calls", 1), f"{case['id']}: 调用数 {len(calls)}"
    assert calls[0].name == expect["tool"], f"{case['id']}: 工具 {calls[0].name}"


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_multi_cohort_regression(case: dict) -> None:
    if case["driver"] == "factcheck":
        run_factcheck(case)
    elif case["driver"] == "protocol":
        run_protocol(case)
    else:  # pragma: no cover - 数据写错时立即暴露
        raise AssertionError(f"未知 driver: {case['driver']}")


def test_regression_set_covers_both_cohorts_and_majors() -> None:
    cohorts = {case["cohort"] for case in CASES}
    majors = {case["major_code"] for case in CASES}
    assert cohorts == {2024, 2025}, f"必须同时覆盖两届，实际 {cohorts}"
    assert len(majors) >= 4, f"专业覆盖不足：{majors}"
    assert {case["area"] for case in CASES} >= {"credit", "name", "category", "status",
                                                "simulated", "protocol"}

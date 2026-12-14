"""Bounded model decisions, scoped evidence and sentence-level review."""
import json
from time import monotonic
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from backend.app.academic_agent import AcademicAgent
from backend.app.answer_coverage import supplement_answer
from backend.app.native_runtime import EvidenceNeed, evidence_decision
from backend.app.native_facts import NativeFacts


class Provider:
    def __init__(self, response):
        self.response = json.dumps(response)

    def chat_json(self, messages, **kwargs):
        self.data = json.loads(messages[1]["content"])
        return SimpleNamespace(content=self.response)


def test_evidence_question_does_not_prime_a_catalog_search():
    provider = Provider({"requires_workspace": False})
    history = [{"role": "user", "text": "我更愿意试着自己做东西。"}]
    decision, _ = evidence_decision(provider, "这说明什么？", history, "test", monotonic()+30)
    assert not decision.requires_workspace
    assert provider.data == {"history": history, "question": "这说明什么？"}
    assert decision.first_read("question", history) is None
    assert evidence_decision(Provider({"requires_workspace": "false"}), "x", [], "r", monotonic()+30) == (None, None)


def test_first_read_has_no_write_or_unscoped_course_authority():
    with pytest.raises(ValidationError):
        EvidenceNeed(requires_workspace=True, first_tool="propose_action")
    with pytest.raises(ValidationError):
        EvidenceNeed(requires_workspace=True, first_tool="credit_audit", student_id="other")
    need = EvidenceNeed(requires_workspace=True, first_tool="course_details", queries=["ABC123"])
    assert need.first_read("why", []) is None
    assert need.first_read("why", [{"role":"assistant","text":"ABC123"}]).arguments == {"codes":["ABC123"]}
    need = EvidenceNeed(requires_workspace=True, first_tool="plan_semester", plan={"required_courses":["X1"]})
    assert need.first_read("请按兴趣规划", []) is None


def test_review_keeps_analysis_next_to_an_unsupported_assertion():
    provider = Provider({"keep":[0,2]})
    context = SimpleNamespace(request_id="r", effective_state=[])
    text = "喜欢画图可以尝试信息设计。学校保证开课。你可以比较两份设计。"
    result = AcademicAgent(None,provider,None).review(text, [], "我能怎么试？", context, monotonic()+20,
        self_report={"interest":"喜欢画图"}, history=[])
    assert result == "喜欢画图可以尝试信息设计。你可以比较两份设计。"
    assert provider.data["self_report"]["interest"] == "喜欢画图"
    clean, blocked, _ = NativeFacts([], None).ground("可以从原型开始。CS428 有 8 学分。再收集同伴反馈。","",[],None)
    assert blocked and "CS428" not in clean and "原型" in clean and "反馈" in clean


def test_results_not_discussed_do_not_become_suggestions():
    row = {"tool":"search_courses","status":"ok","evidence_ids":["r:1"],
           "data":{"matches":[{"code":"C700","name":"图形学","credits":2,"reference":"r:1"}]}}
    assert supplement_answer([row],"你可以试试访谈。",set()) == ([],set())
    notes, refs = supplement_answer([row],"图形学值得了解。",set())
    assert refs == {"r:1"} and "C700" in notes[0]


def test_json_tool_envelope_cannot_change_scope_or_override_queries():
    query = {"requires_workspace":True, "first_tool":{"name":"course_details","parameters":{"queries":["A101"]}}}
    assert EvidenceNeed.model_validate(query).queries == ["A101"]
    with pytest.raises(ValidationError):
        EvidenceNeed.model_validate({**query,"queries":["A102"]})
    query["first_tool"]["parameters"]["curriculum_id"] = "foreign"
    with pytest.raises(ValidationError):
        EvidenceNeed.model_validate(query)


def test_catalog_cannot_establish_syllabus_or_current_semester():
    facts = NativeFacts([], None)
    facts.courses.append({"code":"C700","name":"图形学","reference":"r:1","credits":2,
                          "evidence":{"verification":"verified"}})
    clean, count, _ = facts.ground(
        "这门课教你编写着色器。建议自己试试渲染一个三角形。下学期即第1学期。", "", [], None)
    assert count == 2
    assert clean == "建议自己试试渲染一个三角形。"


def test_quoted_concept_in_example_is_not_a_section_in_a_students_notes():
    facts = NativeFacts([], None)
    text = "可以做个“信息整理”项目：比如帮人汇总课堂笔记。"
    assert facts.ground(text, "项目怎么选？", [], None) == (text, 0, False)
    assert not facts.ground("复习课堂笔记：重读「未知标题」。", "", [], None)[0]
    idea = "试一试整理课程资料的工具，看看用户会不会说“好用”。"
    assert facts.ground(idea, "", [], None) == (idea, 0, False)
    example = "试着「做个工具」——比如整理课堂笔记。"
    assert facts.ground(example, "", [], None) == (example, 0, False)


def test_planning_cannot_silently_require_courses_from_a_recommendation():
    from backend.app.native_runtime import grounded_plan_parameters
    courses = {"C101":{"name":"语言学"}, "X201":{"name":"视觉传达"}}
    proposed = {"target_credits":17, "min_credits":15, "required_courses":["C101","X201"]}
    assert grounded_plan_parameters(proposed, "结合前面的推荐拟一份方案", courses) == {"required_courses":[]}
    assert grounded_plan_parameters(proposed, "下学期17学分，要有语言学", courses) == {
        "target_credits":17, "required_courses":["C101"]}


def test_historical_text_cannot_establish_personal_eligibility():
    from backend.app.native_runtime import policy_explanation
    rows = [{"status":"历史原件，现行性待核验"}]
    assert policy_explanation("原文分五项。学校现行的办法对你有效。后续修订待核验。", rows) == "原文分五项。后续修订待核验。"


def test_solver_request_cannot_end_with_only_a_prerequisite_check():
    decisions = iter([{"requires_workspace": True, "needs_semester_plan": True},
                      {"requires_workspace": True, "first_tool": "credit_audit"}])
    provider = SimpleNamespace(chat_json=lambda *a, **kw: SimpleNamespace(content=json.dumps(next(decisions))))
    need, _ = evidence_decision(provider, "请算一套能修的课", [], "r", monotonic()+30)
    assert need.first_read("请算一套能修的课", []).name == "plan_semester"
    decisions = iter([{"requires_workspace": True, "needs_semester_plan": True},
                      {"requires_workspace": True, "first_tool": "recommend_courses", "queries": ["设计"]}])
    need, _ = evidence_decision(provider, "想听选课意见", [], "r", monotonic()+30)
    assert need.first_read("想听选课意见", []).name == "recommend_courses"


def test_automatic_load_hint_requires_long_term_scope():
    from backend.app.academic_memory import asserted
    assert not asserted("credits","14学分","下个学期想修14学分")
    assert not asserted("credits","14学分","想修14学分")
    assert asserted("credits","14学分","以后每学期希望修14学分，帮我出个方案")


def test_consultation_only_recovers_prior_scoped_catalog_references():
    from backend.app.native_runtime import prior_course_references
    catalog = {"A101":{"name":"工程制图"}, "B102":{"name":"材料学"}}
    history = [{"role":"assistant", "text":"工程制图（A101）、材料学（B102）、外专业（F900）"}]
    assert prior_course_references(history, catalog, "可以练习表达") == []
    assert prior_course_references(history, catalog, "外专业（F900）") == []
    assert prior_course_references(history, catalog, "工程制图适合练习空间想象") == ["A101","B102"]

"""Regression coverage for the final stability closure issues."""
import json
from time import monotonic
from types import SimpleNamespace

from backend.app.academic_memory import asserted
from backend.app.native_runtime import (
    decode_dependency, evidenced_scope, evidence_decision, explicit_preference_save,
    policy_explanation, policy_question, policy_queries,
)


def provider(payload):
    return SimpleNamespace(chat_json=lambda *a, **kw: SimpleNamespace(
        content=json.dumps(payload, ensure_ascii=False)))


def test_invalid_target_scope_is_grounded_in_message_evidence():
    actual, _ = decode_dependency(json.dumps({
        "deliverable": "semester", "target_scope": "long_term",
        "action_quote": "安排修读组合", "plan": {}}), {}, message="下学期帮我安排修读组合。")
    assert actual.target_scope == "actual"
    hypothetical, _ = decode_dependency(json.dumps({
        "deliverable": "selection", "recommendation": "new", "target_scope": "bogus"}),
        {}, message="如果换成人工智能方向，请按这个假设重新推荐课程。")
    assert hypothetical.target_scope == "hypothetical"
    assert evidenced_scope("临时按这个条件分析一下") == "temporary"
    assert evidenced_scope("结合培养方案推荐课程") == "actual"


def test_ungrounded_temporary_scope_does_not_isolate_normal_recommendation():
    trace = {}
    need, _ = evidence_decision(
        provider({"operation": "recommend_courses", "target_scope": "temporary", "count": 4}),
        "结合本专业培养方案推荐4门值得学的课。", [], "r", monotonic()+30, trace=trace)
    assert need.first_tool == "recommend_courses"
    assert trace["targetScope"] == "actual"
    assert "正常" not in trace.get("decisionBasis", "")


def test_explicit_long_term_save_routes_to_proposal_not_preference_recall():
    message = "以后我选课都优先选专业课程，请帮我记住这个长期偏好。"
    assert explicit_preference_save(message)
    assert not explicit_preference_save("请按我保存的长期偏好重新推荐课程。")
    assert not explicit_preference_save("不用记住我的偏好。")
    trace = {}
    need, _ = evidence_decision(provider({"deliverable": "confirmed_preferences"}),
                                message, [], "r", monotonic()+30, trace=trace)
    assert need.deliverable == "advice" and not need.requires_workspace and not need.first_tool
    assert trace["decisionBasis"] == "明确请求保存长期偏好"


def test_no_change_preference_remark_is_not_a_new_credit_preference():
    message = "取消刚才的学分上限，长期偏好不变，再算一版方案。"
    assert not asserted("credits", "长期偏好不变", message)
    assert asserted("credits", "14学分", "以后每学期希望修14学分，帮我出个方案")
    trace = {}
    need, _ = evidence_decision(
        provider({"deliverable": "semester", "action_quote": "长期偏好不变", "plan": {}}),
        message, [], "r", monotonic()+30,
        profile={"credits": "15学分", "session_limits": {"max_credits": 12}}, trace=trace)
    assert need.deliverable == "semester" and need.first_tool == "plan_semester"
    assert need.first_read(message, []).name == "plan_semester"
    assert trace["deliverable"] == "semester"


def test_policy_and_followup_force_official_policy_retrieval():
    first = "对外经济贸易大学学士学位授予办法对学位授予条件有什么规定？"
    followup = "那这份文件是哪一年发布的？现在对2024级学生适用吗？"
    assert policy_question(first) and policy_question(followup)
    assert not policy_question("我想保研，方向偏数据库。")
    history = [{"role": "user", "text": first},
               {"role": "assistant", "text": "我查到了《对外经济贸易大学学士学位授予办法》。"}]
    queries = policy_queries(followup, history)
    assert any("学士学位授予办法" in q for q in queries)
    trace = {}
    need, _ = evidence_decision(provider({"deliverable": "advice"}), followup, history,
                                "r", monotonic()+30, trace=trace)
    assert need.deliverable == "catalog" and need.first_tool == "search_policies"
    assert need.first_read(followup, history).name == "search_policies"
    assert trace["decisionBasis"] == "政策问题先检索官方政策"


def test_policy_answer_cannot_add_unsupported_numbers_rules_or_present_validity():
    rows = [{"title": "学士学位授予办法", "status": "历史原件，现行性待核验",
             "excerpt": "第三条 平均学分绩点不低于2.0。",
             "reference": "request:1"}]
    text = ("第三条要求平均学分绩点不低于2.0。"
            "还要求通过学位论文答辩与思想品德考核。"
            "GPA最低要求为3.5。"
            "该办法适用于2024级学生。"
            "后续修订待核验。")
    kept = policy_explanation(text, rows)
    assert "平均学分绩点不低于2.0" in kept
    assert "学位论文答辩" not in kept
    assert "3.5" not in kept
    assert "适用于2024级" not in kept
    assert "后续修订待核验" in kept

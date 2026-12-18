"""FINAL-07C: official facts are bound to the receipt type that can prove them.

Offline, deterministic positive/negative cases for the evidence-domain gate and
the compound-turn unknown notes. No model calls, no persisted student state.
"""
import json
from time import monotonic

import pytest

from backend.app.business_http import TARGET_KEY
from backend.app.native_facts import NativeFacts
from backend.app.native_runtime import policy_explanation
from backend.app import official_evidence as oe

KEY = TARGET_KEY.model_dump()
PDF = {"verification": "verified", "file": "official.pdf", "page": 4}


def result(tool, data, status="ok"):
    return {"status": status, "tool": tool, "curriculum": KEY,
            "data": data, "evidence_ids": []}


def course(code, name, credits, ref="turn:1", **extra):
    return {"code": code, "name": name, "credits": credits, "category": "专业课程",
            "evidence": PDF, "reference": ref, **extra}


def rule(description, ref="turn:3", **extra):
    return {"description": description, "evidence": PDF, "reference": ref, **extra}


def relation(code, required, ref="turn:4"):
    return {"course_code": code, "required_courses": required,
            "evidence_state": "VERIFIED", "evidence": PDF, "reference": ref,
            "prereq_status": "HAS_PREREQ" if required else "EXPLICIT_NONE"}


CATALOG = result("search_courses", {"matches": [course("CMP252", "数据库系统", 3)],
                                    "coverage": "COMPLETE"})
DETAILS = result("course_details", {"courses": [course("CMP252", "数据库系统", 3)],
                                    "known_relations": [relation("CMP252", ["CMP330"])]})
RULES = result("search_rules", {"matches": [rule("通识课程学分要求 14 学分", rule_topic="通识课程",
                                                 rule_credits=14)]})
POLICY_TEXT = result("search_policies", {"matches": [{"title": "本科生学籍管理办法",
                                                      "excerpt": "第三条 学生须修满规定学分方可毕业。",
                                                      "status": "网页发布版本"}]})
POLICY_INDEX = result("search_policies", {"matches": [{"title": "本科生学籍管理办法",
                                                       "status": "索引"}]})


# --- evidence domains are strictly typed ---------------------------------


def test_no_receipt_lights_no_domain():
    assert oe.evidenced_domains([]) == set()
    assert oe.evidenced_domains([result("search_courses", {"matches": []})]) == set()


@pytest.mark.parametrize("receipt,expected", [
    (CATALOG, {oe.COURSE}),
    (DETAILS, {oe.COURSE, oe.PREREQUISITE}),
    (RULES, {oe.RULE}),
    (POLICY_TEXT, {oe.POLICY}),
    (POLICY_INDEX, set()),
    (result("search_courses", {"matches": [course("CMP252", "数据库系统", 3,
                                                  match_kind="ANALYTICAL_CAPABILITY")]}), set()),
    (result("course_details", {"courses": [course("CMP252", "数据库系统", 3)],
                               "known_relations": [{"course_code": "CMP252",
                                                    "evidence_state": "UNVERIFIED"}]}), {oe.COURSE}),
])
def test_receipt_only_lights_its_own_domain(receipt, expected):
    assert oe.evidenced_domains([receipt]) == expected


def test_syllabus_has_no_official_source_in_this_product():
    assert oe.SYLLABUS not in oe.evidenced_domains([CATALOG, DETAILS, RULES, POLICY_TEXT])


@pytest.mark.parametrize("status", ["failed", "unavailable", "duplicate", "invalid"])
def test_failed_or_unavailable_receipt_proves_nothing(status):
    assert oe.evidenced_domains([result("search_rules", RULES["data"], status)]) == set()


# --- no receipt: definite in-school claims are blocked --------------------

@pytest.mark.parametrize("sentence", [
    "官方目录里查不到它的先修课；既没有强制前置课，也没有建议前置课。",
    "先修课在官方目录中查不到，即无硬性前置要求。",
    "也就是说，这门课不设先修，属于零基础课程。",
    "我们这届通识 14 学分、通修 70 学分、毕业最低 171 学分。",
    "专业必修课通常占总学分 1/3 以上，且不可用其他课程替代。",
    "毕业论文通常单独计 2–4 学分，必须通过才准予答辩。",
    "英语需通过校内分级考试和期末考。",
    "这门课会教你用 Python 做数据清洗。",
    "课程重点讲分布式事务与索引优化。",
    "该课是本专业入门基础课，覆盖数据库系统、数据处理与分析等核心主题。",
])
def test_unproved_official_assertion_is_blocked(sentence):
    assert oe.unproved_domain(sentence, set()) is not None


@pytest.mark.parametrize("sentence", [
    "当前资料无法确认先修要求，不能据此断定没有先修要求。",
    "官方目录里查不到它的先修课。",
    "《数据库系统》在当前方案里没有列出可核实的先修关系，只表示未核实。",
    "课程能力标签属于分析性关联，不代表官方教学大纲。",
    "建议你先把核心课程排好，再补实践环节。",
    "可以先自行选一个学过的概念做练习。",
    "具体学分值、认定方式需查规则原文，以学校最新公布为准。",
    "这只是假设，不改变你的真实目标。",
])
def test_honest_unknown_and_general_advice_are_kept(sentence):
    assert oe.unproved_domain(sentence, set()) is None


def test_matching_receipt_allows_the_fact_it_proves():
    evidenced = oe.evidenced_domains([DETAILS, RULES, POLICY_TEXT])
    assert oe.unproved_domain("《数据库系统》（CMP252）3 学分 [[turn:1]]。", evidenced) is None
    assert oe.unproved_domain("通识课程学分要求 14 学分 [[turn:3]]。", evidenced) is None


def test_course_receipt_cannot_prove_another_domain():
    evidenced = oe.evidenced_domains([CATALOG])
    assert oe.unproved_domain("毕业最低总学分 171 学分。", evidenced) == oe.RULE
    assert oe.unproved_domain("先修要求不存在，即无硬性前置要求。", evidenced) is not None
    assert oe.unproved_domain("政策规定须通过校内分级考试。", evidenced) == oe.POLICY
    assert oe.unproved_domain("这门课主要讲数据库索引。", evidenced) == oe.SYLLABUS


def test_policy_index_is_not_a_current_rule_receipt():
    evidenced = oe.evidenced_domains([POLICY_INDEX])
    assert oe.POLICY not in evidenced
    assert oe.unproved_domain("该办法现行有效，适用于 2024 级本科生。", evidenced) == oe.POLICY
    # The existing clause-level reviewer also refuses a historical/indexed edition.
    assert not policy_explanation("学校现行的办法对你有效。",
                                  [{"status": "历史原件", "excerpt": "学校现行的办法对你有效。"}])


# --- ground() keeps the answered parts, drops only unproved claims ---------

def test_ground_drops_unproved_claims_and_keeps_advice():
    facts = NativeFacts([], KEY)
    text = ("这门课在官方目录里查不到先修条款；既没有强制前置课，也没有建议前置课。\n"
            "能力标签只是分析性关联，不能当作官方教学大纲。\n"
            "建议你先把核心课程排好，再补实践环节。")
    clean, withheld, caveat = facts.ground(text, "它的先修课在官方目录里查得到吗？", [],
                                          KEY["curriculum_id"])
    assert "没有强制前置课" not in clean
    assert "分析性关联" in clean and "建议你先" in clean
    assert withheld >= 1 and caveat


def test_ground_keeps_verified_course_fact_with_receipt():
    facts = NativeFacts([CATALOG], KEY)
    text = "《数据库系统》（CMP252）3 学分 [[turn:1]]。\n我们这届毕业最低 171 学分。"
    clean, withheld, _ = facts.ground(text, "CMP252 多少学分？毕业最低总学分是多少？", [],
                                      KEY["curriculum_id"])
    assert "CMP252）3 学分" in clean
    assert "毕业最低 171 学分" not in clean
    assert withheld >= 1


def test_course_category_does_not_turn_a_course_row_into_an_unproved_rule():
    facts = NativeFacts([CATALOG], KEY)
    text = "《数据库系统》（CMP252）是 3 学分的专业课程 [[turn:1]]。\n专业必修课通常占总学分 1/3 以上。"
    clean, withheld, _ = facts.ground(text, "CMP252 多少学分、属于哪类？另外给一句选课建议。", [],
                                      KEY["curriculum_id"])
    assert "CMP252）是 3 学分的专业课程" in clean
    assert "占总学分 1/3" not in clean
    assert withheld >= 1


# --- compound turns: per-subquestion unknown notes -------------------------

def test_asked_domains_follow_the_inquiry_not_the_scope():
    assert oe.asked_domains("这学期想尽量凑到 18 学分，按正式培养方案给我排一组课程组合。") == set()
    assert oe.RULE in oe.asked_domains("毕业要求里我最该盯紧哪几类学分？规则状态分开说。")
    assert oe.PREREQUISITE in oe.asked_domains("它的先修课在官方目录里查得到吗？")


def test_compound_turn_names_only_unverified_subquestions():
    message = "毕业条件、通识通修与专业要求分别是什么？顺便查一下《数据库系统》有没有列出先修课。"
    notes = oe.unverified_notes(message, [RULES])
    assert any("先修关系回执" in note for note in notes)
    assert not any("政策原文回执" in note for note in notes)
    # The answered rule sub-question is not reported as unknown.
    assert not any("通识、通修、专业与毕业" in note for note in notes)


def test_answered_domains_produce_no_unknown_note():
    message = "我们这届通识、通修、专业三类分别要修够多少学分，毕业最低总学分是多少？"
    assert oe.unverified_notes(message, [RULES]) == []


def test_general_advice_never_requires_official_evidence():
    message = "我该按什么顺序学这几门课？给一句学习建议。"
    assert oe.unverified_notes(message, []) == []


def test_unknown_note_states_the_real_boundary():
    notes = oe.unverified_notes("《数据库系统》有没有列出先修课？", [])
    assert any("不能解释为没有先修要求" in note for note in notes)
    notes = oe.unverified_notes("学校关于转专业的办法里资格条件是怎么规定的？", [POLICY_INDEX])
    assert any("历史版本不作为现行规则" in note for note in notes)


def test_detail_receipt_without_relation_is_named_precisely():
    detail = result("course_details", {"courses": [course("CMP252", "数据库系统", 3)],
                                       "known_relations": []})
    notes = oe.unverified_notes("《数据库系统》有没有列出先修课？", [detail])
    assert any("官方课程详情中没有列出可核实的先修关系" in note for note in notes)
    assert not any("没有取得官方先修关系回执" in note for note in notes)


# --- retrieval binding: the first receipt matches the asked fact domain ----

class _DecisionProvider:
    """Deterministic stand-in for the two decision calls."""
    def __init__(self, dependency, tool_choice):
        self.dependency, self.tool_choice = dependency, tool_choice
        self.stages = []

    @property
    def config(self):
        return type("Config", (), {"model": "offline"})()

    def chat_json(self, messages, **kwargs):
        self.stages.append(kwargs.get("stage"))
        payload = self.dependency if kwargs.get("stage") == "task_decision" else self.tool_choice
        return type("Reply", (), {"content": json.dumps(payload, ensure_ascii=False),
                                  "usage": None, "latency_ms": 0})()


def test_rule_question_starts_from_rules_not_courses():
    import json
    from time import monotonic
    from backend.app.native_runtime import evidence_decision
    provider = _DecisionProvider({"operation": "public_facts"},
                                 {"requires_workspace": True, "first_tool": "search_courses"})
    need, _ = evidence_decision(provider, "毕业要求里我最该盯紧哪几类学分？规则状态分开说。",
                                [], "offline", monotonic() + 100)
    assert need.first_tool == "search_rules"
    call = need.first_read("毕业要求里我最该盯紧哪几类学分？规则状态分开说。", [])
    assert call.name == "search_rules" and call.arguments["queries"]


def test_recommendation_turn_is_not_rewritten_to_a_rule_lookup():
    import json
    from time import monotonic
    from backend.app.native_runtime import evidence_decision
    provider = _DecisionProvider({"deliverable": "recommend_courses", "count": 2},
                                 {"requires_workspace": True, "first_tool": "recommend_courses"})
    need, _ = evidence_decision(provider, "按培养方案给我推荐几门对口的课？", [], "offline", monotonic() + 100)
    assert need.first_tool == "recommend_courses"

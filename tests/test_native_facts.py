from types import SimpleNamespace

from ai.agent_protocol import ToolCall
from ai.intent_schema import Scope
from ai.resolution import scope_from_text
from backend.app.business_http import TARGET_KEY
from backend.app.credit_limits import credit_limit_intent
from backend.app.native_facts import NativeFacts
from backend.app.native_runtime import ToolExecutor


KEY = TARGET_KEY.model_dump()
PDF = {"verification": "verified", "file": "official.pdf", "page": 4}


def result(name, data, key=KEY):
    return {"status": "ok", "tool": name, "curriculum": key, "data": data}


def test_native_checks_reference_subject_and_value_separately():
    catalog = [
        {"code": "CMP330", "name": "程序设计基础", "credits": 4, "category": "专业课程",
         "evidence": PDF, "reference": "turn:1"},
        {"code": "CMP252", "name": "数据库系统", "credits": 3, "category": "专业课程",
         "evidence": PDF, "reference": "turn:2"},
    ]
    rule = {"description": "毕业最低总学分 142", "evidence": PDF, "reference": "turn:3"}
    relation = {"course_code": "CMP252", "course_name": "数据库系统", "required_courses": ["CMP330"],
                "evidence_state": "VERIFIED", "evidence": PDF, "reference": "turn:4",
                "prereq_status": "HAS_PREREQ"}
    facts = NativeFacts([result("course_details", {"courses": catalog, "known_relations": [relation]}),
                         result("search_rules", {"matches": [rule]})], KEY)
    assert facts.supports("《程序设计基础》（CMP330）4 学分 [[turn:1]]")
    assert not facts.supports("CMP330 3 学分 [[turn:1]]")
    assert not facts.supports("CMP330 4 学分 [[turn:2]]")
    assert not facts.supports("《数据库系统》（CMP330）4 学分 [[turn:1]]")
    assert not facts.supports("CMP330 是必修课 [[turn:1]]")
    assert not facts.supports("CMP330 本学期开课 [[turn:1]]")
    assert facts.supports("毕业最低要求 142 学分 [[turn:3]]")
    assert not facts.supports("毕业最低要求 142 学分 [[turn:1]]")
    assert not facts.supports("毕业最低要求 143 学分 [[turn:3]]")
    assert facts.supports("CMP252 的先修是 CMP330 [[turn:4]]")
    assert not facts.supports("CMP330 的先修是 CMP252 [[turn:4]]")
    assert not facts.supports("CMP252 的先修是 CMP330 [[turn:2]]")
    foreign = NativeFacts([result("course_details", {"courses": catalog, "known_relations": [relation]},
                                  KEY | {"curriculum_version": "8"})], KEY)
    assert "CMP330" not in foreign.ground(
        "CMP330 是本方案开设的 4 学分课程。", "CMP330 是多少学分？", [], KEY["curriculum_id"],
    )[0]


def test_native_record_provenance_and_simulated_calculations_do_not_promote_official_facts():
    records = [
        {"course_code": "CMP252", "completion_status": "PASSED", "source_type": "VERIFIED", "confirmed": True},
        {"course_code": "CMP330", "completion_status": "PASSED", "source_type": "USER_DECLARED", "confirmed": False},
        {"course_code": "BDT209", "completion_status": "PASSED", "source_type": "SIMULATED", "confirmed": True},
    ]
    calc = {"is_simulated": True, "plan_candidates": [
        {"label": "PLAN-A", "total_credits": 4, "courses": [{"code": "BDT209"}]},
    ]}
    facts = NativeFacts([result("student_records", {"records": records}),
                         result("simulate_plan", calc)], KEY)
    assert facts.supports("核验记录显示你已通过 CMP252")
    assert facts.supports("按你的自报，CMP330 已通过")
    assert not facts.supports("学校学籍确认你已完成 CMP330")
    assert not facts.supports("据此可确认你已经修完 BDT209")
    assert facts.supports("在模拟学籍中，BDT209 标为已通过")
    assert facts.supports("模拟候选 PLAN-A 合计 4 学分")
    assert not facts.supports("模拟候选 PLAN-A 合计 8 学分")
    assert not facts.supports("模拟候选 PLAN-A 合计 4 学分 [[turn:1]]")
    pure_audit = NativeFacts([result("credit_audit", {"rule_issues": [{"message": "已获 4 学分"}]})], KEY)
    assert pure_audit.supports("审核中已获得 4 学分")
    assert not pure_audit.supports("审核中已获得 14 学分")
    assert "已完成" not in pure_audit.ground(
        "因此你已完成《程序设计基础》。",
        "我已经修完程序设计基础吗？", [], KEY["curriculum_id"],
    )[0]
    assert facts.ground("无法核实 CS428 的学分，暂时没有官方来源。", "帮我看看 CS428",
                        [], KEY["curriculum_id"])[0].endswith("没有官方来源。")


def test_native_treats_semester_scope_and_soft_credit_range_as_advice():
    assert scope_from_text("这学期的早八尽量不排") == Scope.CURRENT_PLAN
    assert scope_from_text("请按我已确认的长期偏好规划") == Scope.CURRENT_PLAN
    assert scope_from_text("请帮我记住，之后选课都优先专业课") == Scope.LONG_TERM

    tools = SimpleNamespace(key=TARGET_KEY)
    call = ToolCall("test", "propose_action", {"kind": "MEMORY_CANDIDATE"})
    assert ToolExecutor(tools, "我下学期想避开早八").run(call).status == "invalid"
    assert ToolExecutor(tools, "请帮我记住，之后选课都优先专业课").run(call).status == "ok"
    deletion = ToolCall("remove", "propose_action", {"kind": "DELETE_MEMORY", "candidate_id": "model-guessed"})
    outcome = ToolExecutor(tools, "请删除这条记忆").run(deletion)
    assert outcome.status == "ok" and outcome.data["candidate_id"] is None

    plan = ToolCall("plan", "plan_semester", {"min_credits": 12, "max_credits": 16})
    assert ToolExecutor(tools, "希望尽量修12到16学分").arguments(plan) == {
        "min_credits": None, "max_credits": None, "target_credits": 14,
    }
    assert ToolExecutor(tools, "修12到15学分").arguments(plan) == {"min_credits": 12, "max_credits": 15}
    state = SimpleNamespace(effective_state=[SimpleNamespace(
        key="constraints.credit_bounds", params={"value": {"min_credits": 12, "max_credits": 16}},
    )], request_id="rc", state_version=0)
    assert credit_limit_intent("撤销学分上限", state, "mock").state_delta[0].value == {"min_credits": 12}
    assert credit_limit_intent("尽量修 12 至 16 学分", state, "mock", credit_range=(12, 16)) is None

from types import SimpleNamespace

import pytest

from backend.app.agent_tools import AcademicTools, Courses, Search
from backend.app.business_http import TARGET_KEY, initialize_dev
from backend.app.contracts.v3 import IntentResult
from backend.app.db.connection import connect
from backend.app.intent_gateway import credit_preference_intent
from backend.app.native_facts import NativeFacts
from backend.app.official_references import policy_rows, seed_official_references


def test_round2_catalogs_and_policy_scope(tmp_path):
    path = tmp_path / "catalog.sqlite"
    initialize_dev(path, phase2=True)
    context = SimpleNamespace(curriculum=TARGET_KEY)
    with connect(path) as db:
        seed_official_references(db)
        assert db.execute("SELECT count(*), count(DISTINCT url) FROM official_reference_sources").fetchone()[:] == (18, 18)
        tools = AcademicTools(db, context, {}, None, None)
        courses = tools.course_details(Courses(codes=["GED200", "CMP330"]))["courses"]
        assert [(row["code"], row["credits"]) for row in courses] == [("GED200", 1.0), ("CMP330", 4.0)]
        assert courses[0]["category"] == "通识课程"
        assert courses[0]["evidence"]["page"] == 3
        assert "GED200" not in tools.courses  # lookup does not expand the Planner input
        result = tools.search_rules(Search(queries=["专业必修", "通识课程", "通修课程"]))
        by_topic = {row["rule_topic"]: row for row in result["matches"] if "rule_topic" in row}
        assert by_topic["专业必修"]["rule_credits"] == 45
        assert by_topic["通识课程"]["rule_credits"] == 14
        assert by_topic["通修课程"]["rule_credits"] == 70
        assert any("02_通识通修" in row["evidence"]["file"] for row in result["matches"])
        facts = NativeFacts([{"status": "ok", "tool": "search_rules",
                              "curriculum": TARGET_KEY, "data": result}], TARGET_KEY)
        assert facts.supports("专业必修需要45学分")
        assert not facts.supports("专业必修需要58学分")
        assert not facts.supports("通修课程需要14学分")
        rules = tools.search_policies(Search(queries=["2025年9号", "2025年14号"]))
        assert len(rules["matches"]) == 1
        assert "附件正文未收录" in rules["matches"][0]["excerpt"]
        assert tools.search_policies(Search(queries=["学士学位授予办法"]))["matches"]
        assert not tools.search_policies(Search(queries=["通识通修"]))["matches"]
        assert not any("首轮" in row["title"] for row in policy_rows(db, 2024))
        assert any("人工智能素养与实践" in row["title"] for row in policy_rows(db, 2025))


def test_candidate_with_unknown_checks_cannot_be_called_compliant():
    result = {"status": "ok", "tool": "plan_semester", "curriculum": TARGET_KEY,
              "data": {"is_simulated": False, "plan_candidates": [{"valid": True, "unknown_count": 3}]}}
    facts = NativeFacts([result], TARGET_KEY)
    assert not facts.supports("重新运行规划工具，生成两套合规候选方案")
    assert facts.supports("候选中的先修和开课信息仍待核实")


@pytest.mark.parametrize("text", [
    "本学期希望修15学分，请记住",
    "每学期必须修至少16学分",
    "以后希望修12到16学分",
    "如果可以，以后希望修15学分",
    "请按我已经确认的学分偏好规划下学期",
])
def test_durable_soft_credit_scope_excludes_plan_constraints(text):
    context = SimpleNamespace(request_id="request")
    provenance = IntentResult(source="qwen", model="fixture", request_id="request",
                              prompt_version="native-runtime-v1", intent_type="COURSE_QUERY", read_only=True)
    assert credit_preference_intent(text, context, provenance) is None

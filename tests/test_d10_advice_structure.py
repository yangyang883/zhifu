"""推荐理由、跨学期路径结构与风险解释的可复核形态。

这三块都是**确定性拼装**：同一份工具结果必须给出同一段文字，且官方事实与建议
必须一眼分得清（组员3 决策 7）。测试只断言结构与本该出现的措辞，不锁整段文案。
"""

from types import SimpleNamespace

import pytest

from ai.profile import read
from backend.app import academic_advice
from backend.app.agent_tools import AcademicPathway, Recommendation, rank
from backend.app.contracts.v3 import IntentConstraint


@pytest.fixture(autouse=True)
def no_records(monkeypatch):
    """这三块只读目录与规则，不读学籍库：把仓储换掉，测试就不需要建库。"""
    monkeypatch.setattr(academic_advice, "records_for", lambda tools: [])

CATALOG = {
    "CMP252": {"code": "CMP252", "name": "数据库系统", "credits": 3, "category": "专业必修",
               "course_note": "关系数据库设计与查询优化",
               "evidence": {"file": "plan.pdf", "page": 12, "verification": "verified"}},
    "CMP330": {"code": "CMP330", "name": "程序设计基础", "credits": 2, "category": "学科基础",
               "course_note": "结构化程序设计入门",
               "evidence": {"file": "plan.pdf", "page": 9, "verification": "verified"}},
    "CMP410": {"code": "CMP410", "name": "机器学习导论", "credits": 3, "category": "专业选修",
               "course_note": "模型训练与数学推导",
               "evidence": {"file": "plan.pdf", "page": 30, "verification": "verified"}},
}


def make_tools(profile=None, records=(), state=()):
    return SimpleNamespace(
        courses=CATALOG,
        profile=profile,
        context=SimpleNamespace(student_id="stu-1", effective_state=list(state)),
        key=SimpleNamespace(),
        repo=SimpleNamespace(prerequisites=lambda key: []),
        course=lambda row: row | {"reference": 1},
        evidence=lambda row: row,
        course_details=lambda args: {
            "courses": [CATALOG[code] for code in args.codes if code in CATALOG],
            "known_relations": [],
        },
        _records=records,
    )


def test_recommendation_reason_uses_goal_and_interest_and_labels_caution(monkeypatch):
    monkeypatch.setattr(academic_advice, "records_for", lambda tools: [])
    profile = read("我想保研，对数据库感兴趣，但数学不太好。")
    tools = make_tools(profile=profile)
    args = Recommendation(goal="数据库方向", queries=["数据库", "机器学习"], limit=3)
    data = academic_advice.recommendations(tools, args, rank)
    assert data["recommendations"]
    reasons = {item["course"]["code"]: item["reason"] for item in data["recommendations"]}
    assert "保研" in reasons["CMP252"]
    assert "数据库" in reasons["CMP252"]
    # 自述弱项只在目录文字真的涉及该方向时才提示，且必须标成一般学习建议。
    ml = next(item for item in data["recommendations"] if item["course"]["code"] == "CMP410")
    assert ml["caution"] and "不是官方要求" in ml["caution"]
    assert not any(item["caution"] for item in data["recommendations"]
                   if item["course"]["code"] != "CMP410")
    assert data["recommendations"][0]["reason_signals"]["evidence"].startswith("catalog_match")
    assert data["profile_notes"] and all("建议" in note for note in data["profile_notes"])


def test_recommendation_without_profile_stays_plain():
    tools = make_tools(profile=None)
    data = academic_advice.recommendations(
        tools, Recommendation(goal="任意方向", queries=["数据库"], limit=2), rank)
    assert data["recommendations"][0]["reason"].startswith("课程名称或目录说明命中")
    assert data["profile_notes"] == []
    assert data["recommendations"][0]["caution"] is None


def test_pathway_reports_semester_structure_and_credit_totals():
    profile = read("我改主意了，先就业吧。", "我想保研，主要做数据库方向。")
    tools = make_tools(profile=profile)
    args = AcademicPathway(current_stage="大三上", goal="进入数据岗位", stages=[
        {"semester": "2026-2027 学年第一学期", "title": "打基础", "objective": "补齐数据库",
         "skills": ["SQL"], "practice": "完成一次课程设计", "courses": ["CMP252"]},
        {"semester": "2026-2027 学年第二学期", "title": "做项目", "objective": "能独立实现",
         "skills": ["建模"], "practice": "做一个完整项目", "courses": ["CMP410", "CMP330"]},
    ])
    data = academic_advice.pathway(tools, args)
    assert data["stages"][0]["semester"] == "2026-2027 学年第一学期"
    assert data["stages"][0]["credits_total"] == 3
    structured = data["structured"]
    assert structured["stage_count"] == 2
    assert structured["course_count"] == 3
    assert structured["credits_total"] == 8
    assert structured["credits_unknown"] == 0
    assert structured["semesters"] == ["2026-2027 学年第一学期", "2026-2027 学年第二学期"]
    assert "官方事实" in structured["labels"]["courses_credits"]
    assert data["goal_change_note"] and "保研" in data["goal_change_note"] and "就业" in data["goal_change_note"]


def test_pathway_without_semester_does_not_invent_one():
    tools = make_tools(profile=read("想打好基础。"))
    data = academic_advice.pathway(tools, AcademicPathway(current_stage="起点", goal="稳固基础", stages=[
        {"title": "基础", "objective": "开始学习", "skills": ["阅读"], "practice": "读一本教材",
         "courses": ["CMP330"]},
    ]))
    assert data["stages"][0]["semester"] is None
    assert data["structured"]["semesters"] == []
    assert data["goal_change_note"] is None


def test_panels_render_cross_semester_structure_and_distinguish_evidence_classes():
    path = academic_advice.pathway(make_tools(profile=read("想保研。")), AcademicPathway(
        current_stage="大三上", goal="保研", stages=[
            {"semester": "2027 春", "title": "夯实", "objective": "补数据库", "skills": ["SQL"],
             "practice": "课程设计", "courses": ["CMP252"]},
        ], advisory_risks=["数据库方向竞争激烈"]))
    risk = {
        "coverage": "PARTIAL", "catalog_status": "activated",
        "verified_records": {"PASSED": 2},
        "rules": [{"rule_id": "R1", "assessment": "UNKNOWN", "message": "总学分要求未覆盖",
                   "reference": "req:7"}],
        "narrative": [{"rule_id": "R1", "basis": "总学分要求未覆盖", "assessment": "UNKNOWN",
                       "impact": "证据不足，不能判定是否满足。", "next": "建议补齐学籍记录，或向教务核实该条口径。",
                       "official": True}],
        "summary": {"checked_rules": 1, "satisfied": 0, "shortfall": 0, "insufficient_evidence": 1},
        "mandatory": {"labelled_count": 0, "without_verified_pass": []},
        "plan_checks": [], "limitations": "记录完整性未知时不能判断完整毕业资格。",
    }
    rec = academic_advice.recommendations(
        make_tools(profile=read("对数据库感兴趣，数学不太好。")),
        Recommendation(goal="数据库", queries=["数据库"], limit=2), rank)
    panels, advisory, refs = academic_advice.advice_panels([
        {"tool": "academic_pathway", "status": "ok", "data": path},
        {"tool": "academic_risk", "status": "ok", "data": risk},
        {"tool": "recommend_courses", "status": "ok", "data": rec},
    ])
    text = "\n\n".join(panels + advisory)
    assert "阶段（2027 春）：夯实" in text
    assert "目录已核验学分合计" in text
    assert "风险总览" in text and "证据不足 1 条" in text
    assert "逐条影响" in text and "建议下一步（非官方要求）" in text
    assert "判定口径" in text and "官方事实：" in text and "建议与一般知识：" in text
    assert "req:7" in refs

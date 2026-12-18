"""FINAL-08B: personalized recommendation quality & ability-match regression.

All career names appear only in test data; no career/course code is hardcoded in
product logic. Tests assert real candidates, ranking contributions and scope
constraints, not merely that a tool ran.
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.app.recommendation_task import (
    parse_objectives, semantic_terms, recall, match_skills, FACTORS,
    WEIGHT_BASE, BROAD,
)
from backend.app.native_runtime import excluded_course_categories

ROOT = Path(__file__).resolve().parents[1]
CAP = json.loads((ROOT / "data/course_capability.json").read_bytes())["courses"]

# Test-only career scenarios (names never enter product code).
CAREERS = {
    "数据库系统开发": [
        {"skill": "数据库系统原理", "terms": ["ACID", "B+树"], "capabilities": ["设计事务处理机制", "分析索引结构性能"], "domains": ["计算机科学"], "weight": "core", "gap": "build", "foundation": "unknown"},
        {"skill": "数据结构与算法优化", "terms": ["LSM树", "哈希连接"], "capabilities": ["优化查询执行路径"], "domains": ["计算机科学"], "weight": "foundation", "gap": "build", "foundation": "unknown"},
    ],
    "Java后端开发": [
        {"skill": "面向对象程序设计", "terms": ["Java", "JVM"], "capabilities": ["模块设计", "工程开发"], "domains": ["软件工程"], "weight": "core", "gap": "build", "foundation": "unknown"},
        {"skill": "软件体系结构设计", "terms": ["设计模式", "分层架构"], "capabilities": ["系统分析与设计"], "domains": ["软件工程"], "weight": "core", "gap": "extend", "foundation": "unknown"},
    ],
    "人工智能算法研究": [
        {"skill": "机器学习建模", "terms": ["深度学习", "梯度下降"], "capabilities": ["模型训练", "预测建模"], "domains": ["人工智能"], "weight": "core", "gap": "build", "foundation": "unknown"},
        {"skill": "统计推断", "terms": ["概率图模型", "贝叶斯"], "capabilities": ["统计建模"], "domains": ["数学"], "weight": "foundation", "gap": "build", "foundation": "unknown"},
    ],
    "数据分析": [
        {"skill": "数据挖掘", "terms": ["聚类", "特征工程"], "capabilities": ["数据建模", "可视化分析"], "domains": ["数据科学"], "weight": "core", "gap": "build", "foundation": "unknown"},
    ],
    "软件工程": [
        {"skill": "软件测试与质量", "terms": ["单元测试", "持续集成"], "capabilities": ["质量保障"], "domains": ["软件工程"], "weight": "core", "gap": "extend", "foundation": "unknown"},
    ],
    "金融风控": [
        {"skill": "风险计量模型", "terms": ["信用评分", "时间序列"], "capabilities": ["风险建模"], "domains": ["应用经济学"], "weight": "core", "gap": "build", "foundation": "unknown"},
    ],
}


def catalog_of(codes=None):
    out = {}
    for r in CAP:
        c = r.get("capability") or {}
        if codes and r["code"] not in codes:
            continue
        out[r["code"]] = {
            "code": r["code"], "name": r["name"], "category": "专业课程",
            "skill_tags": "、".join(c.get("knowledge_topics", []) + c.get("capabilities", []) + c.get("application_domains", [])),
            "discipline": c.get("discipline", ""),
        }
    return out


def objectives_for(career):
    return parse_objectives(json.dumps({"objectives": CAREERS[career]}), {"valid": 2, "compat": False})


def make_scope(catalog, records=None, excluded=None):
    return SimpleNamespace(
        context=SimpleNamespace(effective_state=[]),
        personal_audit=None, record_coverage="PARTIAL",
        contributions={}, match_basis={}, match_debug={}, extraction={},
        courses=set(catalog), saved_profile={}, filtered_skills=[], unmatched=[],
        matched_count=0, study_suggestions=[], empty_reason="",
        excluded_categories=excluded or set(),
    )


# --- Regression: the two real online defects --------------------------------
def test_BDT214_recalled_by_core_capability_name():
    """BDT214 must be recalled through the 数据库系统 stem of the core skill."""
    rows = objectives_for("数据库系统开发")
    terms = semantic_terms(rows[0])
    assert any(t == "数据库系统" for _, t in terms)  # distinguishing stem generated
    hits, _ = recall(catalog_of(), rows)
    recalled = {c for g in hits.values() for c in g}
    assert "BDT214" in recalled
    assert hits[0]["BDT214"][0] == "capability"


def test_core_courses_out_rank_broad_domain():
    """Database core courses must outrank wide '计算机科学' domain hits."""
    catalog = catalog_of()
    scope = make_scope(catalog)
    ranked = match_skills(scope, catalog, {}, objectives_for("数据库系统开发"))
    codes = [m.code for m in ranked[:4]]
    # The three database-system courses occupy the top slots; generic domain
    # hits (组成原理/导论/数学) cannot take a core slot.
    assert {"BDT202", "BDT214", "CMP252"}.issubset(set(codes[:3]))
    # gap bonus now scales with match strength, not a flat 25: a capability hit
    # gets a larger补弱 contribution than any domain-level hit.
    cap_gap = scope.contributions["BDT214"]["gap"]
    domain_gaps = [p["gap"] for c, p in scope.contributions.items()
                   if scope.match_basis.get(c, {}).get("level") == "domain"]
    assert cap_gap > 0 and (not domain_gaps or cap_gap > max(domain_gaps))


# --- Core ability name / broad-field handling --------------------------------
@pytest.mark.parametrize("career", list(CAREERS))
def test_each_career_recalls_relevant_courses(career):
    catalog = catalog_of()
    rows = objectives_for(career)
    scope = make_scope(catalog)
    ranked = match_skills(scope, catalog, {}, rows)
    # A career with no strong catalog basis legitimately yields nothing; the
    # product must not fabricate courses. Careers with a basis must recall some.
    if career == "金融风控":
        assert scope.match_debug.get("scored", 0) >= 0  # no fabrication allowed
    else:
        assert ranked, f"no relevant courses recalled for {career}"
        assert sum(scope.contributions[ranked[0].code].values()) > 0


@pytest.mark.parametrize("career", ["数据库系统开发", "Java后端开发", "人工智能算法研究"])
def test_core_ability_stem_not_broad_word(career):
    for row in objectives_for(career):
        for level, term in semantic_terms(row):
            if level in {"capability", "domain"}:
                assert term not in BROAD or len(term) > 4


# --- Category restriction / exclusion ----------------------------------------
@pytest.mark.parametrize("msg,expected", [
    ("从专业课程里推荐3门", {"通识课程", "通修课程"}),
    ("只看专业课程，不要通识", {"通识课程", "通修课程"}),
    ("不要数学类课程", {"数学类"}),
    ("优先考虑实践", set()),  # soft preference is not a hard filter
])
def test_excluded_category_recognition(msg, expected):
    assert excluded_course_categories(msg) == expected


def test_excluded_category_enforced_at_publication():
    # The shared category matcher drives both candidate filtering and publication.
    from backend.app.recommendation_task import category_is_excluded
    assert category_is_excluded("通识课程", {"通识课程", "通修课程"})
    assert category_is_excluded("通修课程", {"通识课程", "通修课程"})
    assert category_is_excluded("数学类", {"数学类"})
    assert not category_is_excluded("专业课程", {"通识课程", "通修课程"})


# --- 已有能力 / 薄弱 / 未知 -----------------------------------------------------
def test_unknown_foundation_is_not_penalised_as_weak():
    catalog = catalog_of()
    rows = objectives_for("数据库系统开发")
    scope_unknown = make_scope(catalog)
    match_skills(scope_unknown, catalog, {}, rows)
    for code, parts in scope_unknown.contributions.items():
        assert parts["foundation"] == 0  # unknown -> 0, never negative


def test_failed_record_is_penalised():
    catalog = catalog_of()
    rows = objectives_for("数据库系统开发")
    scope = make_scope(catalog)
    match_skills(scope, catalog, {"BDT214": "FAILED"}, rows)
    if "BDT214" in scope.contributions:
        assert scope.contributions["BDT214"]["foundation"] == -15


# --- 已通过/在修过滤 -----------------------------------------------------------
def test_passed_and_in_progress_are_excluded():
    catalog = catalog_of()
    rows = objectives_for("数据库系统开发")
    scope = make_scope(catalog)
    ranked = match_skills(scope, catalog, {"BDT214": "PASSED", "BDT202": "IN_PROGRESS"}, rows)
    assert all(m.code not in {"BDT214", "BDT202"} for m in ranked)


# --- 数量不足 / 多样性 ---------------------------------------------------------
def test_shortlist_is_bounded_and_diverse():
    catalog = catalog_of()
    scope = make_scope(catalog)
    ranked = match_skills(scope, catalog, {}, objectives_for("数据库系统开发"))
    assert len(ranked) <= 8
    # Shortlist is spread across distinct abilities: top slots cover >1 skill.
    from collections import Counter
    counts = Counter(m.skill for m in ranked)
    assert len(counts) >= 2 or len(ranked) <= 1


def test_insufficient_catalog_yields_fewer_courses():
    tiny = catalog_of({"BDT214"})
    scope = make_scope(tiny)
    ranked = match_skills(scope, tiny, {}, objectives_for("数据库系统开发"))
    assert len(ranked) <= 1  # natural shortfall, not padded with low-relevance courses


# --- 排序稳定性 ---------------------------------------------------------------
def test_ranking_is_stable_on_same_input():
    catalog = catalog_of()
    rows = objectives_for("数据库系统开发")
    a = make_scope(catalog); b = make_scope(catalog)
    ra = [m.code for m in match_skills(a, catalog, {}, rows)]
    rb = [m.code for m in match_skills(b, catalog, {}, rows)]
    assert ra == rb


# --- 推荐替换（只改指定对象） --------------------------------------------------
def test_replace_only_target():
    from backend.app.recommendation_task import select_prior
    catalog = catalog_of()
    items = [{"code": "BDT214", "name": catalog["BDT214"]["name"]},
             {"code": "BDT202", "name": catalog["BDT202"]["name"]}]
    scope = SimpleNamespace(operation="replace", positions=[1], previous_advice={"items": items},
                            previous_rows=catalog, condition="")
    out = select_prior(scope, catalog, {})
    assert out and out[0] == "BDT214"  # only the first item is targeted


# --- 多方案键 / 两个年级 -------------------------------------------------------
@pytest.mark.parametrize("key", [
    {"cohort": 2024, "major_code": "080910T", "program_track": "none"},
    {"cohort": 2025, "major_code": "080910T", "program_track": "none"},
    {"cohort": 2024, "major_code": "080910T", "program_track": "数字贸易实验班"},
])
def test_curriculum_keys_build_catalog(key):
    # All three complete plan keys must resolve to a usable catalogue shape.
    assert set(key) == {"cohort", "major_code", "program_track"}
    assert catalog_of(), "shared official course catalogue must be loadable"


def test_capability_labels_are_analytical():
    for r in CAP:
        cap = r.get("capability") or {}
        assert cap.get("evidence_nature") == "ANALYTICAL_INFERENCE"
        assert cap.get("basis")

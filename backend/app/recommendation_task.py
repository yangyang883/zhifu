"""Bounded, session-scoped decisions. Skills are inferred before exposing the catalog."""
from __future__ import annotations

import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from .academic_advice import AdviceText
from .catalog_activation import approved_catalog, catalog_binding_status
from .db.importer import _canonical
from .db.repository import CurriculumRepository


class Objective(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    skill: AdviceText
    terms: list[AdviceText] = Field(min_length=1, max_length=5)
    weight: Literal["core", "support"]
    gap: Literal["build", "extend", "explore"]
    foundation: Literal["ready", "prepare", "unknown"]
    practice: AdviceText


class Objectives(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    objectives: list[Objective] = Field(max_length=10)


OBJECTIVE_PROMPT = """先独立分析学生目标所需的能力，不选课。以本次明确目标、有效自述为准，
不从专业名称或历史助手建议推断职业目标。给出按重要性排列的能力，每项提供2至5个能直接描述
该能力的具体学科术语或同义词，宜短，兼顾中文、英文。禁止以宽泛的项目、实践、技术、系统等作为匹配词。
没有记录不能断言基础差，通过一门课不等于熟练。弱项用build，已有基础的拓展用extend，未说明用explore。
foundation指自述基础适配ready、需准备prepare或未知unknown。practice只写一句可自选的课外练习，
不写课程名称、编号、教学内容、数学门槛或学校事实。仅返回JSON
{"objectives":[{"skill":"能力","terms":["相关术语"],"weight":"core或support","gap":"build或extend或explore","foundation":"ready或prepare或unknown","practice":"练习"}]}。
最多十项。没有明确目标时依照本次兴趣或要求，缺乏依据则返回空数组。"""


def norm(text):
    return re.sub(r"\s+", "", text or "").casefold()


def coverage(scope, catalog):
    key = scope.key
    binding = CurriculumRepository(scope.db).find(key)
    active = catalog_binding_status(scope.db, key, binding["id"]) if binding else None
    indexed = _canonical(key.model_dump(mode="json")) in approved_catalog()
    if active is False:
        status = "目录绑定校验异常，暂不发布推荐。"
    elif not scope.staged:
        status = "已有核验来源索引，未读取到导入目录。" if indexed else "缺少可核实的适用目录。"
    elif not catalog:
        status = "已导入目录，但缺少可核实的课程页码。"
    elif active is not True:
        status = "使用已导入的有来源目录，激活状态未核实，建议仅供参考。"
    else:
        status = "按当前绑定专业的有来源课程匹配。"
    return {"status": status, "active": active, "indexed": indexed,
            "cohort_electives":len(catalog.keys() - scope.courses.keys()),
            "imported": len(scope.courses), "verified": len(catalog),
            "coverage": scope.staged.get("coverage", "PENDING")}


def match_skills(scope, catalog, records, objectives):
    """A category, group or mandatory rule alone never creates a career match."""
    from .agent_tools import SkillMatch

    unmatched, scored, filtered = [], {}, []
    prefs = {group for p in scope.context.effective_state if p.scope == "long_term"
             and p.key == "preferred_course_groups" for group in p.params.get("value") or []}
    mandatory = [r.rule_id for r in scope.personal_audit.rule_issues if r.status == "FAIL"] if scope.personal_audit else []
    scope.contributions, scope.match_basis = {}, {}
    for order, obj in enumerate(objectives):
        if re.search(r"[A-Za-z]{2,}\d{3}|先修|学分|必修|授课|本校|开课|教学|考试|课程|学过|不需要|无需|门槛|保证", obj.skill + obj.practice):
            continue
        terms = {norm(t) for t in obj.terms if 2 <= len(norm(t)) <= 32}
        terms -= {"实践","理论","项目","系统","应用","技术","设计","方法","导论","基础","创新","开发","素养","研究","工程","专业"}
        found = eligible = False
        for code, row in catalog.items():
            fields = [("课名", row["name"])]
            for key in ("course_note", "description", "learning_objectives", "skill_tags"):
                raw = row.get(key)
                if isinstance(raw, list):
                    raw = " ".join(t for t in raw if isinstance(t, str))
                if isinstance(raw, str) and raw:
                    fields.append(("目录说明", raw))
            hits = [(source,t) for source,value in fields for t in sorted(terms,key=lambda t:(-len(t),t))
                    if (re.search(r"(?<![a-z0-9])"+re.escape(t)+r"(?![a-z0-9])", value.casefold())
                        if t.isascii() else t in norm(value))]
            if not hits:
                continue
            found = True
            if records.get(code) in {"PASSED","IN_PROGRESS"}:
                continue
            eligible = True
            source, term = hits[0]
            category = row.get("category") or ""
            relevance = (30 if obj.weight == "core" else 16) - min(order, 6)
            parts = {"semantic_rank": relevance, "gap":{"build":25,"extend":18,"explore":8}[obj.gap],
                     "requirement":20 if any(r.startswith("cat-"+category+"-") for r in mandatory) else 0,
                     "foundation":-15 if records.get(code)=="FAILED" else {"ready":15,"prepare":-5,"unknown":0}[obj.foundation],
                     "preference":10 if category and (category in prefs or category == scope.saved_profile.get("category")) else 0}
            if code in scored and scope.contributions[code]["semantic_rank"] >= relevance:
                continue
            scope.contributions[code] = parts
            scope.match_basis[code] = {"source":source, "term":term, "weight":obj.weight}
            scored[code] = SkillMatch(code=code, skill=obj.skill, practice=obj.practice,
                                      gap=obj.gap, foundation=obj.foundation)
        if not found:
            unmatched.append(obj.skill)
        elif not eligible:
            filtered.append(obj.skill)
    scope.filtered_skills = filtered
    scope.unmatched = unmatched
    scope.matched_count = len(scored)
    return sorted(scored.values(),key=lambda x:(-sum(scope.contributions[x.code].values()),
                                                 -scope.contributions[x.code]["semantic_rank"],x.code))[:8]


def validate_publication(scope, data, args):
    """Check the actual tool receipt before it reaches either the model or the UI."""
    from .academic_advice import recommendation_catalog

    rows = data.get("recommendations") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) > args.limit:
        return "invalid_result"
    if not rows:
        return "empty"
    if not scope.key or scope.key != scope.context.curriculum or data.get("coverage_info", {}).get("active") is False:
        return "scope_mismatch"
    catalog = recommendation_catalog(scope)
    matched = set(getattr(scope, "replay_codes", [m.code for m in args.skill_matches]))
    seen = set()
    for index, item in enumerate(rows, 1):
        if not isinstance(item, dict) or item.get("priority") != index:
            return "invalid_order"
        course = item.get("course")
        if not isinstance(course, dict) or not isinstance(course.get("code"), str):
            return "invalid_course"
        code = course["code"]
        if code in seen or code not in matched or code not in catalog:
            return "unmatched_course"
        seen.add(code)
        source = catalog[code]
        evidence = source["evidence"]
        if (any(course.get(k) != source.get(k) for k in ("name", "credits", "category", "evidence"))
                or not course.get("reference")
                or scope.references.get((evidence["file"], evidence["page"])) != course["reference"]):
            return "unverified_course"
    return "valid"


def select_prior(scope, catalog, records):
    items = scope.previous_advice["items"]
    op = scope.operation
    codes = [r["code"] for r in items if catalog.get(r["code"],{}).get("name")==r["name"]
             and records.get(r["code"]) not in {"PASSED","IN_PROGRESS"}]
    selected = list(dict.fromkeys(items[i-1]["code"] for i in scope.positions if 1 <= i <= len(items)))
    if op == "lower":
        selected = []
    elif scope.positions and not selected:
        return []
    if op in {"exclude", "demote"} and not selected:
        return []
    if op == "exclude":
        return [c for c in codes if c not in selected]
    if op == "demote":
        return sorted(codes,key=lambda c:c in selected)
    if op == "sequence":
        if selected:
            return [c for c in selected if c in codes]+[c for c in codes if c not in selected]
        return sorted(codes,key=lambda c:{"ready":0,"unknown":1,"prepare":2}.get(scope.previous_rows[c].get("foundation"),1))
    if selected:
        codes = [c for c in codes if c in selected]
    if op == "lower":
        if not codes or any("semantic_rank" not in scope.contributions[c] for c in codes):
            return []
        top = max(scope.contributions[c]["semantic_rank"] for c in codes)
        return sorted((c for c in codes if scope.contributions[c]["semantic_rank"] < top),
                      key=lambda c:scope.contributions[c]["semantic_rank"])
    return codes

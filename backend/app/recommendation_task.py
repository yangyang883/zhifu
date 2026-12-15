"""Bounded, session-scoped decisions. Skills are inferred before exposing the catalog."""
from __future__ import annotations

import re
import unicodedata
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from .academic_advice import AdviceText
from .catalog_activation import approved_catalog, catalog_binding_status
from .db.importer import _canonical
from .db.repository import CurriculumRepository


class Objective(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    skill: AdviceText
    # terms remains compatible with the original extraction schema.
    terms: list[AdviceText] = Field(default_factory=list, max_length=5)
    capabilities: list[AdviceText] = Field(default_factory=list, max_length=4)
    domains: list[AdviceText] = Field(default_factory=list, max_length=3)
    synonyms: list[AdviceText] = Field(default_factory=list, max_length=4)
    mastery: Literal["unknown","beginner","working","proficient"] = "unknown"
    severity: Literal["unknown","small","medium","large"] = "unknown"
    weight: Literal["core", "support"]
    gap: Literal["build", "extend", "explore"]
    foundation: Literal["ready", "prepare", "unknown"]
    practice: AdviceText


class Objectives(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    objectives: list[Objective] = Field(max_length=10)


OBJECTIVE_PROMPT = """先独立分析学生目标所需的能力，不选课。以本次明确目标、有效自述为准，
不从专业名称或历史助手建议推断职业目标。给出按重要性排列的能力，每项提供2至5个能直接描述
该能力的具体技能短词 terms。synonyms 放同层同义或近义表达。capabilities 放去掉具体工具和品牌后可迁移的通用专业能力，
domains 放支撑这些能力的细分学科名词。后两层分别提供1至3个中文短词，尽量使用本科目录常见的独立学科词根，
不要把多个概念连写，不使用专业名称笼统代替能力。仅在用户自述支持时判断掌握状态mastery和缺口程度severity，否则unknown。禁止以宽泛的项目、实践、技术、系统等作为匹配词。
没有记录不能断言基础差，通过一门课不等于熟练。弱项用build，已有基础的拓展用extend，未说明用explore。
foundation指自述基础适配ready、需准备prepare或未知unknown。practice只写一句可自选的课外练习，
不写课程名称、编号、教学内容、数学门槛或学校事实。仅返回JSON
{"objectives":[{"skill":"原始能力描述","terms":["具体技能"],"capabilities":["通用能力"],"domains":["学科领域"],"synonyms":["同义术语"],"mastery":"unknown或beginner或working或proficient","severity":"unknown或small或medium或large","weight":"core或support","gap":"build或extend或explore","foundation":"ready或prepare或unknown","practice":"练习"}]}。
优先给出最重要的4至6项，最多十项。没有明确目标时依照本次兴趣或要求，缺乏依据则返回空数组。"""


def norm(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or "")).casefold()


MAX_RECOMMENDATIONS = 8


def requested_count(message):
    """Read explicit course units only. Ambiguous counts stay with the model."""
    text = unicodedata.normalize("NFKC", message)
    digits = "零一二三四五六七八九"
    counts = set()
    for match in re.finditer(r"(?<![\d.第])(\d{1,4}|[一二两三四五六七八九十]{1,3})\s*(?:门|科)(?!槛)", text):
        if re.search(r"(?:已修|修过|学过|正在学|通过|在修|上过|排除|去掉|剔除|原来|之前|这|那|第)[了的\s]*$", text[:match.start()]):
            continue
        token = match[1].replace("两", "二")
        if token.isdecimal():
            n = int(token)
        elif token in digits:
            n = digits.index(token)
        elif re.fullmatch("[一二三四五六七八九]?十[一二三四五六七八九]?", token):
            a, b = token.split("十")
            n = 10 * (digits.index(a) if a else 1) + (digits.index(b) if b else 0)
        else:
            continue
        if n:
            counts.add(n)
    return next(iter(counts)) if len(counts) == 1 else None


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
            "cohort_shared":len(catalog.keys() - scope.courses.keys()),
            "imported": len(scope.courses), "verified": len(catalog),
            "coverage": scope.staged.get("coverage", "PENDING")}


# One specific, bounded term is necessary. Neither group names nor the student's
# major are course evidence. Each course contributes once to the scoring pool.
FACTORS = {"direct": 1, "synonym": .9, "capability": .8, "domain": .6}
BROAD = set("实践 理论 项目 系统 应用 技术 设计 方法 导论 基础 创新 开发 素养 研究 工程 专业 计算机 信息 管理 数据 分析 语言 工具 能力 基本 综合 原理 技能 应用实践 项目实践 专业基础 通用 协作 科学 实验 编程基础".split())
FIELDS = {"name":"课名", "course_note":"目录备注", "description":"课程描述",
          "learning_objectives":"教学目标", "skill_tags":"技能标签", "syllabus":"大纲",
          "discipline":"课程学科"}


def semantic_terms(obj):
    strongest = {}
    for level, values in (("direct",obj.terms), ("synonym",obj.synonyms),
                          ("capability",obj.capabilities), ("domain",obj.domains)):
        for value in values:
            for part in re.split(r"[,，、；;或与及/（）()]", value):
                term = norm(part)
                if not 2 <= len(term) <= 32 or term in BROAD or term.isdecimal():
                    continue
                if not re.search(r"[a-z\u4e00-\u9fff]", term):
                    continue
                if term not in strongest or FACTORS[level] > FACTORS[strongest[term]]:
                    strongest[term] = level
                # Only remove generic activity suffixes, never arbitrary character n-grams.
                root = re.sub(r"(?:开发能力|应用能力|设计能力|开发实践|设计实践|编程实践|基础知识|基本原理|基础|实践|能力|应用|设计|开发)$", "", term)
                if root != term and len(root) >= 3 and root not in BROAD:
                    strongest.setdefault(root, "domain" if level == "domain" else "capability")
    return [(level, term) for term, level in strongest.items()]


def course_fields(row):
    for key in FIELDS:
        value = row.get(key)
        for part in value if isinstance(value, list) else [value]:
            if isinstance(part, str) and part.strip():
                yield key, unicodedata.normalize("NFKC", part).casefold()


def recall(catalog, objectives):
    fields = {c:list(course_fields(row)) for c,row in catalog.items()}
    hits, usable = {}, {}
    for order, obj in enumerate(objectives):
        unsafe = r"[A-Za-z]{2,}\d{3}|先修|学分|必修|授课|本校|开课|教学|考试|课程|学过|不需要|无需|门槛|保证|选修|推荐|《|》|这门课|校内"
        if re.search(unsafe, obj.skill):
            continue
        if re.search(unsafe, obj.practice):
            # A rejected exercise must not discard an otherwise useful skill.
            obj = obj.model_copy(update={"practice": "先找一道相关的入门练习，检查自己能否独立完成"})
        terms = sorted(semantic_terms(obj), key=lambda x:(-FACTORS[x[0]], -len(x[1]), x[1]))
        if not terms:
            continue
        usable[order] = obj
        for code, values in fields.items():
            best = None
            for level, term in terms:
                for key, value in values:
                    if term.isascii():
                        if not re.search(r"(?<![a-z0-9])" + r"\s*".join(map(re.escape,term)) + r"(?![a-z0-9])", value):
                            continue
                    elif term not in norm(value):
                        continue
                    kind = "domain" if key == "discipline" else level
                    if best is None or FACTORS[kind] > FACTORS[best[0]]:
                        best = kind, term, key
            if best:
                hits.setdefault(order, {})[code] = best
    return hits, usable


def match_skills(scope, catalog, records, objectives):
    """A category, group or mandatory rule alone never creates a career match."""
    from .agent_tools import SkillMatch

    unmatched, scored, filtered = [], {}, []
    prefs = {group for p in scope.context.effective_state if p.scope == "long_term"
             and p.key == "preferred_course_groups" for group in p.params.get("value") or []}
    mandatory = [r.rule_id for r in scope.personal_audit.rule_issues if r.status == "FAIL"] if scope.personal_audit else []
    scope.contributions, scope.match_basis = {}, {}
    hits, usable = recall(catalog, objectives)
    recalled = {code for group in hits.values() for code in group}
    scope.match_debug = getattr(scope,"match_debug",{})
    scope.match_debug.update(
        objectives=[obj.model_dump(exclude={"practice"}) for obj in usable.values()],
        searched=len(catalog), recalled=len(recalled), rejectedObjectives=len(objectives)-len(usable),
        layers={kind:len({c for group in hits.values() for c,(level,_,_) in group.items() if level == kind})
                for kind in FACTORS},
        noLink=len(catalog)-len(recalled),
        excludedPassed=sum(records.get(c)=="PASSED" for c in recalled),
        excludedCurrent=sum(records.get(c)=="IN_PROGRESS" for c in recalled))
    for order, obj in usable.items():
        found = eligible = False
        for code, (level, term, key) in hits.get(order, {}).items():
            row = catalog[code]
            found = True
            if records.get(code) in {"PASSED","IN_PROGRESS"}:
                continue
            eligible = True
            category = row.get("category") or ""
            relevance = round(((30 if obj.weight == "core" else 16) - min(order, 6)) * FACTORS[level], 1)
            parts = {"semantic_rank": relevance, "gap":{"build":25,"extend":18,"explore":8}[obj.gap],
                     "requirement":20 if any(r.startswith("cat-"+category+"-") for r in mandatory) else 0,
                     "foundation":-15 if records.get(code)=="FAILED" else {"ready":15,"prepare":-5,"unknown":0}[obj.foundation],
                     "preference":10 if category and (category in prefs or category == scope.saved_profile.get("category")) else 0}
            if code in scored and scope.contributions[code]["semantic_rank"] >= relevance:
                continue
            scope.contributions[code] = parts
            scope.match_basis[code] = {"source":FIELDS[key], "term":term, "weight":obj.weight,
                "level":level, "field":key, "inference":"advisory", "factor":FACTORS[level],
                "applicability":"cohort_pending" if code not in scope.courses else "program"}
            scored[code] = SkillMatch(code=code, skill=obj.skill, practice=obj.practice,
                                      gap=obj.gap, foundation=obj.foundation)
        if not found:
            unmatched.append(obj.skill)
        elif not eligible:
            filtered.append(obj.skill)
    scope.filtered_skills = filtered
    scope.unmatched = unmatched
    scope.matched_count = len(scored)
    scope.match_debug.update(scored=len(scored), unmatched=unmatched,
        unmatchedDomains=sorted({domain for obj in usable.values() for domain in obj.domains}
                                - {domain for i,obj in usable.items() if i in hits for domain in obj.domains}),
        outsideShortlist=max(0,len(scored)-MAX_RECOMMENDATIONS))
    scope.study_suggestions = [obj.practice for obj in usable.values() if obj.skill in unmatched][:2]
    if not scored:
        scope.empty_reason = ("insufficient_semantics" if not usable else
                              "record_filter" if recalled else "no_relevant_course")
    return sorted(scored.values(),key=lambda x:(-sum(scope.contributions[x.code].values()),
                                                 -scope.contributions[x.code]["semantic_rank"],x.code))[:MAX_RECOMMENDATIONS]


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

"""Bounded, session-scoped decisions. Skills are inferred before exposing the catalog."""
from __future__ import annotations

import re
import json
import unicodedata
from collections import Counter
from datetime import date
from typing import Literal, get_args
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
    classified: bool = False
    reported: bool = False
    weight: Literal["core", "foundation", "support", "advanced"]
    gap: Literal["build", "extend", "explore"]
    foundation: Literal["ready", "prepare", "unknown"]
    practice: AdviceText


class Objectives(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    objectives: list[Objective] = Field(max_length=10)


SKILL_FORMAT = """每项skill用通用能力短名，必须分解为有区分度的多项能力，不能把整个职业压成一个宽泛词。
weight区分四档：core核心能力、foundation基础能力、support辅助能力、advanced进阶能力；同一目标下不要全部标core。
terms放具体技能、框架、工具、协议或缩写；capabilities写能完成的专业任务；domains写支撑它的本科知识领域，
均用中文短词，三者为数组各1至2词。不要把工具名或缩写复写到高层。优先用真实目录里的学科词，
但不可为命中课程强行建立关联。只写能力要求，不写课程清单。"""

OBJECTIVE_PROMPT = SKILL_FORMAT + """只提取能力，不选课。将目标动态分解成3至6项有实际区分度的能力，core与foundation、support、advanced分开，依据不足可少列。隔离分析只用本次设定目标。
先从question中分离个人发展意愿、已知基础和请求，goal为空也要读取同句中的发展意愿。只要有方向即可分析所需能力，未知基础不妨碍分析。
从当前或user_statements最近明确的本人目标逐字摘取goal_quote，放在objectives同级。仅探讨、否定或假设时不记为真实目标。
明确的已有技能、学习困难分别列出，附用户原文quote及掌握程度，入门技能不能代表整个领域。未提及的能力用unknown及explore。
当前提问优先，其次有效会话目标、记忆和档案。历史假设、比较对象、专业名不能当作目标。
仅输出JSON，可选synonyms为近义词数组。不要用课程代码或泛词。
gap为build补弱、extend拓展或explore未知。foundation为ready、prepare或unknown；用户明确说过的基础，或recorded_courses中对应领域已通过且带有自报高分/低分的课程记录可作为参考（高分倾向ready、低分或未通过倾向prepare），未提及一律unknown，不得把模型推测当作用户已具备。
可选mastery为beginner/working/proficient/unknown，severity为small/medium/large/unknown，仅依本人自述。
practice可省略或写极短的个人练习，不断言课堂内容。不能从没有修读记录推断基础。仅在没有任何方向、兴趣或能力依据时返回空数组。
格式 {"objectives":[{"skill":"能力名","terms":["技能短词"],"capabilities":["通用能力"],"domains":["学科名"],"weight":"core","gap":"explore","foundation":"unknown"}]}"""


def normalize_item(row, info):
    """Merge older and layered spellings without replacing nonempty arrays."""
    aliases = {"skill":("name","ability"), "terms":("skills","specific_skills","keywords"),
               "capabilities":("general_capabilities","general_abilities","general_skills","capability"),
               "domains":("domain","knowledge_domains","academic_domains","disciplines"),
               "synonyms":("aliases","related_terms"), "weight":("importance",),
               "mastery":("proficiency",), "severity":("gap_severity",)}
    result = dict(row)
    for key, alternatives in aliases.items():
        values = [row[a] for a in alternatives if row.get(a)]
        if not values:
            continue
        info["compat"] = True
        if key in {"skill","weight","mastery","severity"}:
            result[key] = row.get(key) or values[0]
        else:
            merged = []
            for group in [row.get(key), *values]:
                for v in group if isinstance(group,list) else [group]:
                    if isinstance(v,str) and v.strip() and v not in merged:
                        merged.append(v)
            result[key] = merged
    return result


def normalize_layers(obj):
    """Misplaced technologies remain searchable, never counted as academic domains."""
    direct = list(obj.terms)
    for field in ("domains","capabilities"):
        clean = []
        for text in getattr(obj,field):
            word = norm(text)
            if word in BROAD or len(word) < 2:
                continue
            if (not re.search(r"[\u4e00-\u9fff]{2}",word) or
                    (field == "domains" and (re.search("[a-z]",word) or word.endswith(("工具","框架","协议","命令"))))):
                if text not in direct and len(direct)<5:
                    direct.append(text)
            elif text not in clean:
                clean.append(text)
        setattr(obj,field,clean)
    obj.terms = direct
    return obj


def reusable_skills(rows, goal, profile):
    core = [o for o in rows if o.weight == "core"]
    if not goal or not core or not all(o.classified and semantic_terms(o) for o in core):
        return False
    if not all(o.domains or o.capabilities for o in core):
        return False
    if profile.get("strengths") and not any(o.reported and o.mastery != "unknown" for o in rows):
        return False
    if profile.get("difficulties") and not any(o.reported and o.gap == "build" for o in rows):
        return False
    return True


def parse_objectives(content, info, statements=None):
    """Validate independent items. Optional enrichment cannot invalidate core terms."""
    def fail(stage, code):
        info.update(stage=stage, error=code)
        return []

    if not isinstance(content, str) or not content.strip():
        return fail("format", "empty_response")
    text = content.strip()
    if text.startswith("```") and text.endswith("```"):
        text = re.sub(r"^[`]{3}(?:json)?\s*", "", text[:-3], flags=re.I)
        info["compat"] = True
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as exc:
        info["json"] = "invalid"
        return fail("json", type(exc).__name__)
    info["json"] = "ok"
    if isinstance(data, list):
        rows = data
        info["compat"] = True
    elif isinstance(data, dict):
        if statements and isinstance(data.get("goal_quote"),str) and len(data["goal_quote"]) <= 120:
            info["_goal_quote"] = data["goal_quote"]
        rows = data.get("objectives")
        if rows is None and isinstance(data.get("abilities"),list):
            rows = data["abilities"]
            info["compat"] = True
    else:
        return fail("format", "unexpected_root")
    if not isinstance(rows, list):
        info["schema"] = "invalid"
        return fail("schema", "objectives_not_array")
    info.update(raw=len(rows), schema="ok")
    if not rows:
        return fail("empty", "empty_objectives")

    defaults = {"weight":"support", "gap":"explore", "foundation":"unknown",
                "mastery":"unknown", "severity":"unknown", "practice":"暂未提供独立练习"}
    valid = []
    info["before"] = sum(isinstance(r,dict) and any(isinstance(r.get(k),list) and
        any(isinstance(t,str) and t.strip() for t in r[k]) for k in ("capabilities","domains","synonyms"))
        for r in rows[:10])
    for row in rows[:10]:
        if isinstance(row,dict):
            row = normalize_item(row, info)
        if not isinstance(row, dict) or not isinstance(row.get("skill"), str):
            continue
        quote = row.get("quote")
        reported = bool(isinstance(quote, str) and len(quote.strip()) >= 2
                        and any(quote in s for s in statements or () if isinstance(s,str)))
        item = {"skill":row["skill"], "classified":row.get("weight") in ("core","foundation","support","advanced"),
                "reported":reported}
        for key, cap in (("terms",5),("capabilities",4),("domains",3),("synonyms",4)):
            values = row.get(key, [])
            if isinstance(values, str):
                values = [values]
                info["compat"] = True
            clean = [v.strip() for v in values if isinstance(v,str) and 0 < len(v.strip()) <= 160
                     and not re.search(r"[\r\n\[\]<>]",v)] if isinstance(values,list) else []
            item[key] = clean[:cap]
            if item[key] != values:
                info["compat"] = True
        for key, default in defaults.items():
            value = row.get(key)
            if (not isinstance(value,str) or not value.strip() or len(value)>160 or re.search(r"[\r\n\[\]<>]",value)
                    or (key != "practice" and value not in get_args(Objective.model_fields[key].annotation))):
                if key in row or key in {"weight","gap","foundation"}:
                    info["compat"] = True
                value = default
            # Only user-status claims need a verbatim quote. `gap` is a property
            # of the decomposed objective (build/extend/explore), not a claim that
            # the student already has a skill; gating it here flattened every
            # objective to `explore` and erased both score and reason differences.
            if statements is not None and not reported and key in {"mastery","severity","foundation"}:
                value = default
            item[key] = value
        try:
            obj = normalize_layers(Objective.model_validate(item))
        except ValueError:
            continue
        if obj.domains != item["domains"] or obj.capabilities != item["capabilities"]:
            info["compat"] = True
        info["valid"] += 1
        if not (obj.terms or obj.synonyms or obj.domains or obj.capabilities) and len(norm(obj.skill)) <= 12:
            # A short, explicitly supplied skill can itself be a direct term.
            obj = obj.model_copy(update={"terms":[obj.skill]})
            info["compat"] = True
        if semantic_terms(obj):
            valid.append(obj)
    if info["valid"] != len(rows):
        info.update(schema="partial" if info["valid"] else "invalid", compat=True)
    if not info["valid"]:
        return fail("schema","no_valid_items")
    if not valid:
        return fail("normalize","no_specific_terms")
    layered = sum(bool(o.capabilities or o.domains or o.synonyms) for o in valid)
    info.update(normalized=len(valid), layered=layered, compat=info["compat"] or layered<len(valid)
                or len(valid)!=len(rows), stage="ready")
    return valid


def restore_layers(rows, previous):
    # Match by identity, never by the order in which the model listed skills.
    old = {norm(r.skill):r for r in previous}
    for obj in rows:
        other = old.get(norm(obj.skill))
        if other:
            for key in ("capabilities","domains","synonyms"):
                if not getattr(obj,key):
                    setattr(obj,key,list(getattr(other,key)))
    return rows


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
FACTORS = {"direct": 1, "synonym": .9, "capability": .8, "domain": .5}
WEIGHT_BASE = {"core": 30, "foundation": 22, "support": 16, "advanced": 12}
WEIGHT_LABEL = {"core": "核心", "foundation": "基础", "support": "辅助", "advanced": "进阶"}
RELATION_LABEL = {"direct": "直接相关", "supporting": "基础支持", "indirect": "间接相关", "explore": "探索拓展"}
BROAD = set("实践 理论 项目 系统 应用 技术 设计 方法 导论 基础 创新 开发 素养 研究 工程 专业 计算机 信息 管理 数据 分析 语言 工具 能力 基本 综合 原理 技能 应用实践 项目实践 专业基础 通用 协作 科学 实验 编程基础".split())
FIELDS = {"name":"课名", "course_note":"目录备注", "description":"课程描述",
          "learning_objectives":"教学目标", "skill_tags":"技能标签", "syllabus":"大纲",
          "discipline":"课程学科"}
# Both fields come from the analytical capability labels (with_capability), not
# from the official catalog. A hit in either one is an inference, so it must not
# rank or be described like a direct hit on an official course name/note.
ANALYTICAL_FIELDS = {"discipline", "skill_tags"}


def add_catalog_domains(rows, proposed, titles):
    """Keep the skill identity, weight and reported background; add only traceable indirect terms."""
    candidates = {norm(r.skill):r.domains for r in proposed}
    vocabulary = [norm(t) for t in titles]
    added = 0
    for row in rows:
        existing = {norm(d) for d in row.domains}
        for term in candidates.get(norm(row.skill), []):
            token = norm(term)
            if (len(row.domains)>=3 or token in existing or token in BROAD
                    or not re.fullmatch(r"[\u4e00-\u9fff]{3,14}",token)
                    or not any(token in title for title in vocabulary)):
                continue
            row.domains.append(term)
            existing.add(token)
            added += 1
    return added


def semantic_terms(obj):
    strongest = {}
    for level, values in (("direct",obj.terms), ("synonym",obj.synonyms),
                          ("capability",[*obj.capabilities, obj.skill]), ("domain",obj.domains)):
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
                # Keep a discipline-defining stem (e.g. 数据库系统原理 -> 数据库系统)
                # so a core capability name can match a course whose name shares that
                # concept but appends a qualifier (数据库系统与前沿技术). The stem
                # must stay specific: broad discipline words are filtered below.
                root = re.sub(r"(?:开发能力|应用能力|设计能力|开发实践|设计实践|编程实践|基础知识|基本原理|操作|管理能力|基础|实践|能力|应用|设计|开发|原理|机制|内核|方法|技术|理论|导论|概论)$", "", term)
                if root != term and len(root) >= 3 and root not in BROAD:
                    strongest.setdefault(root, "domain" if level == "domain" else "capability")
                # Mixed terms such as "Java 8+", "JVM原理" or "Web后端架构" carry
                # their searchable technology token separately from the version or
                # Chinese suffix. Match that token in course names without guessing.
                for raw in re.findall(r"[a-z][a-z0-9+#.]*", term):
                    core = re.sub(r"v?\d+(?:\.\d+)?\+?$", "", raw).strip("+.")
                    if 2 <= len(core) <= 24 and not core.isdecimal() and core not in BROAD:
                        strongest.setdefault(core, level)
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
                    kind = "domain" if key in ANALYTICAL_FIELDS else level
                    if best is None or FACTORS[kind] > FACTORS[best[0]]:
                        best = kind, term, key
            if best:
                hits.setdefault(order, {})[code] = best
    return hits, usable


def match_skills(scope, catalog, records, objectives, *, retrieval=None):
    """A category, group or mandatory rule alone never creates a career match."""
    from .agent_tools import SkillMatch

    unmatched, scored, filtered = [], {}, []
    prefs = {group for p in scope.context.effective_state if p.scope == "long_term"
             and p.key == "preferred_course_groups" for group in p.params.get("value") or []}
    audit = scope.personal_audit
    if audit is None and getattr(scope, "record_coverage", None) != "MISSING" and hasattr(scope, "run_audit"):
        audit = scope.run_audit()
    mandatory = [
        r.rule_id for r in getattr(audit, "rule_issues", ())
        if (r.status == "FAIL" or r.unknown_reason == "INCOMPLETE_RECORDS")
    ] if (audit and getattr(scope, "record_coverage", None) != "MISSING") else []
    scope.contributions, scope.match_basis = {}, {}
    hits, usable = retrieval if retrieval is not None else recall(catalog, objectives)
    if hasattr(scope, "extraction"):
        scope.extraction["entered"] = len(usable)
        if not usable:
            scope.extraction.update(stage="normalize", error="no_usable_terms")
            scope.match_error = "能力分析中没有可安全用于匹配的术语，尚未完成课程检索。"
    recalled = {code for group in hits.values() for code in group}
    scope.match_debug = getattr(scope,"match_debug",{})
    scope.match_debug.update(
        objectives=[obj.model_dump(exclude={"practice"}) for obj in usable.values()],
        searched=len(catalog) if usable else 0, recalled=len(recalled), rejectedObjectives=len(objectives)-len(usable),
        layers={kind:len({c for group in hits.values() for c,(level,_,_) in group.items() if level == kind})
                for kind in FACTORS},
        noLink=len(catalog)-len(recalled) if usable else 0,
        excludedPassed=sum(records.get(c)=="PASSED" for c in recalled),
        excludedCurrent=sum(records.get(c)=="IN_PROGRESS" for c in recalled))
    module_index = getattr(scope, "credit_modules", None)
    for order, obj in usable.items():
        found = eligible = False
        for code, (level, term, key) in hits.get(order, {}).items():
            row = catalog[code]
            found = True
            if records.get(code) in {"PASSED","IN_PROGRESS"}:
                continue
            eligible = True
            category = row.get("category") or ""
            relation = ("direct" if level in {"direct", "synonym"} else
                        "supporting" if level == "capability" else "indirect")
            if obj.gap == "explore" or obj.weight == "advanced":
                relation = "explore" if relation != "direct" else "direct"
            factor = FACTORS[level] * (0.5 if key in ANALYTICAL_FIELDS else 1)
            relevance = round((WEIGHT_BASE.get(obj.weight, 16) - min(order, 6)) * factor, 1)
            # A补弱/拓展 contribution must follow how strongly this course is tied
            # to the ability. A wide discipline-domain hit (e.g. 计算机科学) is not
            # evidence that the course builds the core ability, so it must not take
            # the same补弱 bonus as a direct/近义/核心能力 hit. This keeps a broad
            # field from outranking a genuinely relevant core course.
            gap_scale = {"direct":1.0, "synonym":1.0, "capability":0.8, "domain":0.3}[level]
            # A broad category deficit cannot establish a gap in a completed elective.
            if module_index is None:
                has_gap = any(r == "cat-"+category or r.startswith("cat-"+category+"-") for r in mandatory)
            else:
                module = module_index.get(code)
                has_gap = bool(module and (module["remaining"] or 0) > module["in_progress"])
            parts = {"semantic_rank": relevance,
                     "gap":round({"build":25,"extend":18,"explore":8}[obj.gap] * gap_scale, 1),
                     "requirement":20 if has_gap else 0,
                     "foundation":-15 if records.get(code)=="FAILED" else {"ready":15,"prepare":-5,"unknown":0}[obj.foundation],
                     "preference":10 if category and (category in prefs or category == scope.saved_profile.get("category")) else 0}
            if code in scored and scope.contributions[code]["semantic_rank"] >= relevance:
                continue
            scope.contributions[code] = parts
            scope.match_basis[code] = {"source":FIELDS[key], "term":term, "weight":obj.weight,
                "level":level, "field":key, "inference":"advisory", "factor":factor,
                "relation":relation, "relation_label":RELATION_LABEL[relation],
                "applicability":"cohort_pending" if code not in scope.courses else "program"}
            scored[code] = SkillMatch(code=code, skill=obj.skill, practice=obj.practice,
                                      gap=obj.gap, foundation=obj.foundation, relation=relation)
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
    scope.study_suggestions = [obj.practice for obj in usable.values() if obj.skill in unmatched and obj.practice != "暂未提供独立练习"][:2]
    if not scored:
        scope.empty_reason = ("insufficient_semantics" if not usable else
                              "record_filter" if recalled else "no_relevant_course")
    ordered = sorted(scored.values(),key=lambda x:(-sum(scope.contributions[x.code].values()),
                                                    -scope.contributions[x.code]["semantic_rank"],x.code))
    # Spread the bounded shortlist across distinct abilities before filling
    # duplicates from one ability, otherwise one keyword can occupy every slot.
    picked, overflow, per_skill = [], [], Counter()
    for match in ordered:
        skill = match.skill or ""
        if per_skill[skill] < 2:
            picked.append(match)
            per_skill[skill] += 1
        else:
            overflow.append(match)
    # Only use overflow to maintain a minimally useful shortlist; do not let a
    # single over-matched ability crowd out distinct abilities in the top slots.
    if len(picked) < 4:
        picked.extend(overflow[:4 - len(picked)])
    return sorted(picked, key=lambda x:(-sum(scope.contributions[x.code].values()),
                                        -scope.contributions[x.code]["semantic_rank"], x.code))[:MAX_RECOMMENDATIONS]


def estimated_next_term(cohort, today):
    """Assume autumn entry with two regular semesters per year."""
    term = 2 * (today.year - cohort) + (2 if today.month >= 9 else 1 if today.month >= 3 else 0)
    return term if 1 <= term <= 8 else None


_TITLE_THEMES = {
    "表达与写作": ("表达", "演讲", "写作", "口才", "辩论"),
    "文学与戏剧": ("文学", "小说", "诗歌", "戏剧", "戏曲", "剧本"),
    "文化与历史": ("历史", "传统文化", "文化", "文明", "宗教"),
    "影像与电影": ("电影", "影像", "摄影", "影视"),
    "视觉艺术": ("书法", "油画", "美术", "绘画", "艺术设计"),
    "音乐": ("音乐", "乐理", "筝乐", "视唱", "民歌", "声乐"),
    "编程": ("编程", "程序设计", "软件开发", "程序开发"),
    "数据分析": ("数据分析", "可视化", "统计分析", "数据挖掘"),
    "经济与金融": ("经济", "金融", "财务", "会计"),
    "国际事务": ("国际关系", "外交", "国际组织", "国际政治"),
}


def elective_interests(catalog, records, modules):
    """Only passed electives are evidence. Never infer dislikes or persist preferences."""
    interests = {}
    for code, status in records.items():
        row = catalog.get(code)
        if status != "PASSED" or not row:
            continue
        module = modules.get(code, {}).get("name", "")
        if "必修" in module or row.get("attribute") == "必修":
            continue
        if row.get("attribute") != "选修" and "选修" not in module:
            continue
        for theme, terms in _TITLE_THEMES.items():
            if any(term in row["name"] for term in terms):
                interests.setdefault(theme, []).append(row["name"])
    return interests


def interest_match(title, interests):
    best = (0, "")
    for theme, titles in interests.items():
        hits = [term for term in _TITLE_THEMES[theme] if term in title]
        if not hits:
            continue
        direct = [name for name in titles if any(term in name for term in hits)]
        evidence = sorted(direct or titles)[:2]
        score = (3 if direct else 0) + min(len(titles), 3)
        if score > best[0]:
            examples = "、".join(f"《{n}》" for n in evidence)
            best = score, f"你选修过{examples}，可能对{theme}感兴趣。这门课的课名也涉及“{hits[0]}”。"
    return best


def graduation_fallback_matches(scope, catalog, records, *, next_term=None, history_catalog=None):
    """Rank gaps by module, then choose courses using the student's elective history."""
    from .agent_tools import SkillMatch

    modules = scope.credit_modules
    interests = elective_interests(history_catalog or catalog, records, modules)
    prefs = {
        group for p in scope.context.effective_state
        if p.scope == "long_term" and p.key == "preferred_course_groups"
        for group in (p.params.get("value") or [])
    }

    scope.contributions, scope.match_basis = {}, {}
    candidates = []
    for code, row in catalog.items():
        if records.get(code) in {"PASSED", "IN_PROGRESS"}:
            continue
        category = row.get("category") or "专业课程"
        in_program = code in scope.courses
        is_failed = records.get(code) == "FAILED"
        is_mandatory = (row.get("attribute") == "必修") or ("必修" in category) or ("必修" in (row.get("group") or ""))
        module = modules.get(code)
        if not module or not module["remaining"] or not row.get("credits"):
            continue
        name = module["name"]
        unstarted = module["earned"] == 0 and module["in_progress"] == 0
        is_mandatory = is_mandatory or "必修" in name
        if not is_mandatory and module["in_progress"] >= module["remaining"]:
            continue
        term = row.get("suggested_term")
        term_val = term if isinstance(term, int) and term > 0 else 99
        affinity, explanation = interest_match(row.get("name", ""), interests) if not is_mandatory else (0, "")
        score_parts = {
            "semantic_rank": 22.0 if in_program else 14.0,
            "gap": 24.0,
            "requirement": 22.0 if is_mandatory else (10.0 if in_program else 4.0),
            "foundation": 18.0 if is_failed else max(0.0, 10.0 - min(term_val, 10)),
            "preference": affinity + (10.0 if category in prefs or category == scope.saved_profile.get("category") else 0.0),
        }
        scope.contributions[code] = score_parts
        skill_label = name
        reason = f"{name}已通过 {module['earned']:g} / {module['required']:g} 学分"
        if module["in_progress"]:
            reason += f"，另有 {module['in_progress']:g} 学分在修"
        reason += f"。按已通过记录还差 {module['remaining']:g} 学分。"
        if is_failed:
            reason += "有未通过记录，优先核对重修安排。"
        elif is_mandatory:
            reason += "这门课列为必修，建议先核对是否已修。"
        else:
            reason += "这门课可作为补足该项的候选，计入方式需核实。"
        if explanation:
            reason += explanation
        if next_term and term_val == next_term:
            reason += f"按秋季入学、正常进度估算，下学期为第 {next_term} 学期，与目录建议一致。"
        elif next_term and term_val < next_term and not is_failed:
            reason += f"目录建议第 {term_val} 学期修读。先核对记录，已修过就补录，无需重复选课。"
        elif term_val != 99:
            reason += f"培养方案建议第 {term_val} 学期修读，实际开课以教务通知为准。"
        scope.match_basis[code] = {
            "source": "培养方案与学分自查",
            "term": name, "credit_reason": reason, "unstarted": unstarted,
            "weight": "core" if is_mandatory or is_failed else "foundation",
            "level": "direct",
            "field": "category",
            "inference": "advisory",
            "factor": 1.0,
            "relation": "direct",
            "relation_label": "培养方案毕业进度",
            "applicability": "program" if in_program else "cohort_pending",
        }
        priority = (is_failed, not unstarted, term_val != next_term,
                    -score_parts["preference"], not is_mandatory, not in_program, term_val, code)
        candidates.append((priority, SkillMatch(
            code=code,
            skill=skill_label,
            practice="结合本专业培养方案、先修要求与当期教务课表核对最终选课",
            gap="build",
            foundation="prepare" if is_failed else "unknown",
            relation="direct",
        )))

    # Give each outstanding module one place before adding a second option.
    candidates.sort(key=lambda item: item[0])
    counts, rounds = Counter(), []
    for _, match in candidates:
        module = modules[match.code]
        key = (module["category"], module["name"])
        rounds.append(((records.get(match.code) == "FAILED", counts[key]), match))
        counts[key] += 1
    selected, allocated = [], Counter()
    for _, match in sorted(rounds, key=lambda item: item[0]):
        module = modules[match.code]
        key = (module["category"], module["name"])
        if (allocated[key] >= module["remaining"] - module["in_progress"]
                and ("选修" in module["name"] or catalog[match.code].get("attribute") == "选修")):
            continue
        selected.append(match)
        allocated[key] += catalog[match.code]["credits"]
        if len(selected) == MAX_RECOMMENDATIONS:
            break
    scope.matched_count = len(candidates)
    scope.filtered_skills = []
    scope.unmatched = []
    scope.match_debug = getattr(scope, "match_debug", {})
    scope.match_debug.update(
        strategy="优先覆盖尚未开始的模块，结合建议学期、必修要求和已修选修课的主题排序",
        searched=len(catalog),
        recalled=len(candidates),
        scored=len(candidates),
        outsideShortlist=max(0, len(candidates) - MAX_RECOMMENDATIONS),
    )
    return selected


def category_is_excluded(category, excluded):
    """Whether a course category matches any explicit exclusion term."""
    for term in excluded or ():
        stem = term.rstrip("类课程课")
        if stem and (stem in (category or "") or (category or "") in stem):
            return True
    return False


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
        # Publication-time category boundary must agree with the candidate filter.
        if category_is_excluded(course.get("category"), getattr(scope, "excluded_categories", None)):
            return "category_excluded"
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
    if op == "replace":
        scope.replace_codes = set(selected).intersection(codes)
        return codes if scope.replace_codes else []
    # One shared pedagogical order, used by an explicit sequence request and by
    # a combined "order + keep N" request so the order intent is not dropped.
    def term(code):
        value = catalog[code].get("suggested_term")
        return value if type(value) is int and value > 0 else 99
    condition = getattr(scope, "condition", None) or ""
    math_weak = bool(re.search(r"数学", condition))
    def theory(code):
        if not math_weak:
            return (0, 0)
        row = catalog.get(code, {}) or {}
        cap = row.get("capability") if isinstance(row.get("capability"), dict) else {}
        text = " ".join([row.get("name") or "", row.get("skill_tags") or "",
                         row.get("discipline") or "", " ".join(cap.get("knowledge_topics") or [])])
        quantitative = 1 if re.search(r"数学基础|数学|算法设计|抽象建模|逻辑推理|统计", text) else 0
        practice = cap.get("theory_practice") or ""
        style = 0 if practice == "偏实践" else 1 if "并重" in practice or "实践" in practice else 2 if practice else 1
        return quantitative, style
    relation = {"direct": 3, "supporting": 2, "indirect": 1, "explore": 0}
    def order_key(code):
        foundation = {"ready":0,"unknown":1,"prepare":2}.get(scope.previous_rows[code].get("foundation"),1)
        prepare = code in getattr(scope, "prepare_codes", ())
        if not math_weak:
            return (prepare, foundation, term(code))
        quant, style = theory(code)
        basis = scope.previous_rows[code].get("basis") or {}
        strength = relation.get(basis.get("relation"), 0)
        score = (scope.previous_rows[code].get("scores") or {}).get("semantic_rank") or 0
        return (prepare, quant, style, -strength, -score, foundation, term(code))
    if op == "filter" and not selected and getattr(scope, "filter_limit", None):
        limit = scope.filter_limit
        if type(limit) is int and 0 < limit < len(codes):
            ranked = sorted(codes, key=lambda c: (-sum((scope.previous_rows[c].get("scores") or {}).values()),
                                                  codes.index(c)))
            keep = set(ranked[:limit])
            kept = [c for c in codes if c in keep]
            if getattr(scope, "sequence_within_filter", False):
                return sorted(kept, key=order_key)
            return kept
        if getattr(scope, "sequence_within_filter", False):
            return sorted(codes, key=order_key)
        return codes
    if op == "exclude":
        return [c for c in codes if c not in selected]
    if op == "demote":
        return sorted(codes,key=lambda c:c in selected)
    if op == "sequence":
        if selected and selected != codes:
            return [c for c in selected if c in codes]+[c for c in codes if c not in selected]
        # A ranking copied verbatim is not a pedagogical sequence; order_key uses
        # published suggested terms and verified prerequisites as tie-breakers.
        return sorted(codes, key=order_key)
    if selected:
        codes = [c for c in codes if c in selected]
    if op == "lower":
        if not codes or any("semantic_rank" not in scope.contributions[c] for c in codes):
            return []
        top = max(scope.contributions[c]["semantic_rank"] for c in codes)
        return sorted((c for c in codes if scope.contributions[c]["semantic_rank"] < top),
                      key=lambda c:scope.contributions[c]["semantic_rank"])
    return codes

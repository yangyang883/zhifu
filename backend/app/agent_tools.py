"""Scoped, typed read tools shared by all academic conversations."""
from functools import cached_property, lru_cache
import hashlib
import json
import logging
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .academic_advice import AdviceText, occupied_codes, pathway, recommendations, risk
from .catalog_activation import approved_catalog, catalog_binding_status
from .db.importer import _canonical
from .curriculum_resolver import key_from_row
from .audit_workflow import DATA, audit_workflow, additional_rules, prerequisite_scan
from .db.repository import CourseRecordRepository, CurriculumRepository, PlanRepository, SessionRepository, StagedCurriculumRepository
from .official_references import policy_rows
from .session_board import read_board

Query = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Credits = Annotated[float, Field(ge=0, le=40)]
log = logging.getLogger(__name__)


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Search(Args):
    queries: list[Query] = Field(min_length=1, max_length=8)


class Courses(Args):
    codes: list[Query] = Field(min_length=1, max_length=8)


class Records(Args):
    codes: list[Query] = Field(default_factory=list, max_length=8)
    status: Literal["PASSED", "FAILED", "IN_PROGRESS"] | None = None
    offset: int = Field(default=0, ge=0, le=1000)


class Details(Args):
    version: int | None = Field(default=None, ge=1)


class Plan(Args):
    target_credits: Credits | None = None
    min_credits: Credits | None = None
    max_credits: Credits | None = None
    required_courses: list[Query] = Field(default_factory=list, max_length=12)
    excluded_courses: list[Query] = Field(default_factory=list, max_length=12)
    # Optional whitelist for the solver's candidate pool. required_courses only
    # guarantees inclusion; allowed_courses additionally forbids any course
    # outside the user's stated scope. Solver/algorithm untouched: this narrows
    # PlanRequest.candidate_courses at request-construction time only.
    allowed_courses: list[Query] = Field(default_factory=list, max_length=12)
    avoid_early_morning: bool | None = None
    prefer_free_friday: bool | None = None
    preferred_course_groups: list[Query] | None = Field(default=None, max_length=8)

    @model_validator(mode="after")
    def bounds(self):
        if self.min_credits is not None and self.max_credits is not None and self.min_credits > self.max_credits:
            raise ValueError("min_credits exceeds max_credits")
        if set(self.required_courses) & set(self.excluded_courses):
            raise ValueError("A course cannot be both required and excluded")
        return self


class Scenario(Args):
    baseline: Plan = Field(default_factory=Plan)
    target_credits: Credits | None = None
    remove_course: Query | None = None

    @model_validator(mode="after")
    def single_change(self):
        if (self.target_credits is None) == (self.remove_course is None):
            raise ValueError("Specify exactly one hypothetical change")
        return self


class SkillMatch(Args):
    code: Query
    skill: AdviceText
    practice: AdviceText
    gap: Literal["build", "extend", "explore"] = "explore"
    foundation: Literal["ready", "prepare", "unknown"] = "unknown"
    relation: Literal["direct", "supporting", "indirect", "explore"] = "direct"


class Recommendation(Args):
    skill_matches: list[SkillMatch] = Field(default_factory=list, max_length=8)
    goal: AdviceText
    queries: list[AdviceText] = Field(min_length=1, max_length=6)
    background: list[AdviceText] = Field(default_factory=list, max_length=4)
    limit: int = Field(default=4, ge=1, le=8)

    def course_args(self, codes):
        return Courses(codes=codes)


class PathStage(Args):
    #: 阶段落在哪个学期（如「2026-2027 学年第一学期」）。可选：拿不准就不填，
    #: 由正文如实说明"未求解跨学期硬约束"，不许猜一个学期名凑结构。
    semester: AdviceText | None = None
    title: AdviceText
    objective: AdviceText
    skills: list[AdviceText] = Field(min_length=1, max_length=3)
    practice: AdviceText
    courses: list[Query] = Field(default_factory=list, max_length=3)


class AcademicPathway(Args):
    current_stage: AdviceText
    goal: AdviceText
    gaps: list[AdviceText] = Field(default_factory=list, max_length=4)
    stages: list[PathStage] = Field(min_length=1, max_length=3)
    advisory_risks: list[AdviceText] = Field(default_factory=list, max_length=3)


class Action(Args):
    kind: Literal["SWITCH_CURRICULUM", "CONFIRM_PLAN", "ROLLBACK_PLAN",
                  "CONFIRM_MEMORY", "DELETE_MEMORY", "MEMORY_CANDIDATE", "UPDATE_CONSTRAINTS"]
    candidate_id: Query | None = None

    @model_validator(mode="after")
    def confirmation_target(self):
        if self.candidate_id is not None and self.kind != "CONFIRM_PLAN":
            raise ValueError("candidate_id is reserved for plan confirmation")
        return self


class AnswerNeeds(Args):
    needs: list[AdviceText] = Field(min_length=2, max_length=4)


class FollowUp(Args):
    question: Query


TOOLS = {
    "search_courses": (Search, "Search names, codes or groups in the official catalog. Use short Chinese topic terms or exact names. This lookup cannot produce a personalized ranking; use recommend_courses for suitability and career matching. Returns up to 12 matches with evidence and available groups."),
    "recommend_courses": (Recommendation, "Required for personalized course selection, sorting, and reviewing a shortlist in the student's curriculum. Searches, course details and rules cannot substitute for this tool. Not for general career advice. Limit 1–8. Supply the user's current goal, stated background and short course/topic search terms. Verified passed and current enrollment are excluded; user-declared records are labeled. For different goals revise the query terms. General skills and official prerequisites are distinct."),
    "academic_pathway": (AcademicPathway, "Use for multi-semester study or career paths, including 'from now until graduation'. Retrieve real courses first, then propose stages with exact codes from scoped results. Skills, exercises, priorities and risk notes are advice. Does not solve across semesters or verify offerings."),
    "academic_risk": (Args, "Use only for graduation-requirement, credit-shortfall or risk questions; include actual Planner checks if already run. Not for study-path or course-recommendation questions. Rule states, incomplete evidence and advice must remain distinct."),
    "course_details": (Courses, "Look up exact course codes, credits, categories, suggested term and known prerequisite/dependent relations. An empty relation list means unknown. Teaching content and offerings may be unavailable."),
    "search_rules": (Search, "Find scoped official rule excerpts and cohort-wide general requirements text. Supply short Chinese phrases. Returns at most 8 excerpts with source and page. No match is not proof the rule does not exist."),
    "search_policies": (Search, "Find consultation references for school policies on enrollment, credits, graduation, degree, exams, thesis, academic evaluation or graduate recommendation. Supply short Chinese policy names or document numbers. Historical texts, notices, and index-only records do not establish current rules."),
    "student_records": (Records, "Read current student's passed/failed/in-progress records, optionally filtered by status and codes. Returns at most 25 plus pagination, with verification status. Empty does not establish that the student took no courses."),
    "planning_constraints": (Args, "Read effective current-plan constraints. Does not include confirmed long-term preferences."),
    "confirmed_preferences": (Args, "Read applicable, effective confirmed long-term preferences. Only call when pertinent."),
    "credit_audit": (Args, "个人学分自查，统计已保存的自报和核验记录，不能证明毕业资格。 The result may be PARTIAL or unavailable."),
    "plan_semester": (Plan, "Run Planner for a real semester draft using official candidates and active preferences. Optional overrides apply only to this draft. Accepts exact codes, soft credit target or explicit hard bounds. Unknown constraints remain unknown."),
    "simulate_plan": (Scenario, "Run an isolated Planner what-if: compare a baseline with one credit-target change or one course removal."),
    "plan_versions": (Details, "Read previous draft candidates by ID, label, order and version when explaining or comparing prior results. Read current formal plan and prior versions of its lineage in the bound curriculum, optionally one version. Does not retrieve unrelated plans."),
    "curriculum_options": (Args, "Find registered, activated official curricula available to the same cohort. Use this to resolve an explicit switch or list the student's options. This does not switch the binding."),
    "request_clarification": (FollowUp, "Ask one focused question when a safe and useful answer is impossible without the missing information."),
    "propose_action": (Action, "Hand an explicit business execution request to the existing guarded workflow. Terminal. For CONFIRM_PLAN use a candidate_id returned by plan_versions when identifiable from the user's request. Choose MEMORY_CANDIDATE only for a clearly durable preference or explicit memory request, never for a semester-specific preference or a read. UPDATE_CONSTRAINTS is for saving or removing active plan constraints, not an ordinary draft."),
}


def terms(text):
    words = re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", text.casefold())
    return [word for word in words if len(word) > 1]


def rank(rows, queries, key, limit):
    tokens = [word for query in queries for word in terms(query)]
    bigrams = {word[i:i + 2] for word in tokens if ord(word[0]) > 127
               for i in range(len(word) - 1)}
    scored = []
    for row in rows:
        haystack = key(row).casefold()
        score = sum(12 + len(word) for word in tokens if word in haystack)
        score += sum(1 for part in bigrams if part in haystack)
        if score:
            scored.append((score, row))
    return [row for _, row in sorted(scored, key=lambda pair: -pair[0])[:limit]]


def pdf_backend():
    """PDF 解析组件。缺依赖时返回 None，由调用方如实说明"通识文件未检索"。

    为什么不在导入期直接报错：`search_rules` 还有培养方案内的规则摘录可用，
    整个工具因为一个可选依赖缺失而 500，等于把能回答的部分也一起吞掉。
    """
    try:
        import pymupdf
    except ImportError:  # pragma: no cover - 依赖缺失属于部署问题，正常环境不会走到
        return None
    return pymupdf


@lru_cache(maxsize=1)
def general_by_cohort():
    from .student_catalog import expanded_common
    data = json.loads((DATA / "general_requirements.json").read_bytes())
    return {row["cohort"]: expanded_common(row["cohort"]) or row for row in data["cohorts"]}


def _cap_name(value):
    """Normalize a course name for same-code/different-name verification."""
    return "".join(re.sub(r"[+＊*\s]", "", str(value or "")).casefold().split())


@lru_cache(maxsize=1)
def capability_by_code():
    """Analytical course-capability labels (ANALYTICAL_INFERENCE, not official facts).

    Indexed by code, each entry also carries the source course name so a label is
    attached only when the bound curriculum's name matches (no same-code leakage).
    Missing file degrades to no labels; it never fabricates teaching content.
    """
    path = DATA / "course_capability.json"
    if not path.is_file():
        return {}
    data = json.loads(path.read_bytes())
    return {row["code"]: {"name": row.get("name", ""), "capability": row["capability"]}
            for row in data.get("courses", [])}


def capability_for_row(row):
    """Return the capability label only when code AND normalized name agree.

    The knowledge base is keyed by course code, but a code can carry slightly
    different names across curricula/versions. Verify the name before attaching
    so analytical labels never propagate to a different course sharing the code.
    """
    entry = capability_by_code().get(row.get("code"))
    if not entry:
        return None
    official = _cap_name(row.get("name"))
    expected = _cap_name(entry["name"])
    # Accept exact matches and benign prefix/suffix marker differences; reject a
    # genuinely different subject sharing the code.
    if official and expected and official != expected and not (
            official in expected or expected in official):
        return None
    return entry["capability"]


def with_capability(row):
    """Attach analytical capability labels to an official course row.

    Official fields (code/name/credits/category/evidence) are never modified.
    The labels feed the existing recommendation recall() through FIELDS-compatible
    keys `discipline` and `skill_tags`; the structured `capability` object keeps
    basis/evidence_nature/study_stage so analysis stays distinct from official facts.
    Name verification prevents same-code/different-meaning label propagation.
    """
    cap = capability_for_row(row)
    if not cap:
        return row
    merged = dict(row)
    merged.setdefault("discipline", cap.get("discipline") or "")
    tags = [*(cap.get("capabilities") or []), *(cap.get("knowledge_topics") or []),
            *(cap.get("application_domains") or [])]
    merged.setdefault("skill_tags", "、".join(tags))
    merged["capability"] = cap
    return merged


@lru_cache(maxsize=4)
def verified_pdf(file, sha256):
    path = DATA / "curriculum-source" / file
    return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == sha256


@lru_cache(maxsize=4)
def common_text(file, sha256):
    """Search the cohort-wide PDF only. Program PDFs can contain several majors."""
    pymupdf = pdf_backend()
    if pymupdf is None:
        return []

    path = DATA / "curriculum-source" / file
    if not verified_pdf(file, sha256):
        return []
    rows = []
    with pymupdf.open(path) as pdf:
        for page in pdf:
            lines = [" ".join(line.split()) for line in page.get_text().splitlines() if line.strip()]
            for start in range(0, len(lines), 6):
                excerpt = " ".join(lines[max(0, start - 1):start + 7])[:420]
                rows.append({"description": excerpt, "evidence": {
                    "file": file, "page": page.number + 1, "verification": "verified",
                }})
    return rows


@lru_cache(maxsize=32)
def professional_subtotals(file, digest, page, total):
    """Read the local allocation table only when the checked page yields one complete match."""
    pymupdf = pdf_backend()
    if not digest or pymupdf is None or not verified_pdf(file, digest):
        return None
    with pymupdf.open(DATA / "curriculum-source" / file) as pdf:
        text = " ".join(pdf[page - 1].get_text().split())
    tables = re.findall(rf"专业课程\s*[（(]\s*{total:g}\s*学分\s*[）)]\s*(.*?)(?:\s\d+[.．]\s|[三四]、|$)", text)
    if len(tables) != 1:
        return None
    amounts = re.findall(r"(必修|选修)(?:课程|课)?\s*(\d+(?:\.\d+)?)", tables[0])
    if not amounts or sum(float(value) for _, value in amounts) != total:
        return None
    required = sum(float(value) for kind, value in amounts if kind == "必修")
    mandatory = " ＋ ".join(value for kind, value in amounts if kind == "必修")
    return required, f"专业必修合计 {required:g} 学分（原表必修分项相加：{mandatory}）。"


def general_courses(common):
    return {
        row["code"]: {field: row.get(field) for field in (
            "code", "name", "category", "attribute", "group", "credits", "suggested_term", "evidence",
        )} | {"scope": "同届通识通修目录，课程组与专业计入关系以专业培养方案为准"}
        for row in (common or {}).get("courses", [])
        if row["category"] != "来华留学生公共基础课程"
    }


def personal_totals(records, catalog):
    unique = {r.course_code:r.completion_status for r in records if r.source_type != "SIMULATED"}
    return {status: round(sum(catalog[c]["credits"] or 0 for c,s in unique.items()
                              if c in catalog and s == status), 2)
            for status in ("PASSED", "IN_PROGRESS")}


class AcademicTools:
    @cached_property
    def credit_modules(self):
        from .student_records import progress_report
        index = {}
        report = progress_report(self.db, self.context.student_id, module_index=index)
        return index if report["curriculum"] == self.key else {}

    @property
    def personal_records(self):
        if not hasattr(self, "_personal_records"):
            self._personal_records = CourseRecordRepository(self.db).review_records(
                self.context.student_id, self.key, personal=True)
        return self._personal_records

    def __init__(self, db, context, state, planning, make_intent, profile=None):
        self.db = db
        self.context = context
        self.key = context.curriculum
        self.state = state
        self.planning = planning
        self.make_intent = make_intent
        #: 本轮个人目标/兴趣/基础/负担的信号（`ai.profile` 产出）。只用于排序与建议措辞，
        #: 不写记忆、不当官方事实；缺省为 None 时所有派生措辞自动跳过。
        self.profile = profile
        self.repo = StagedCurriculumRepository(db)
        self.audit = None
        self.audited = False
        self.plan = None
        self.scenario = None
        self.references = {}
        self.seen_courses = {}
        self.checked_relations = {}
        # D09：FactCheck 需要的可核验事实快照。只记录工具真实返回的内容，
        # 不记录模型说法；字段缺失一律留空，让 FactCheck 跳过而不是判违规。
        self.ref_codes: dict[int, set[str]] = {}
        self.records_seen = False
        self.records_complete = False
        self.passed_courses: set[str] = set()
        self.declared_courses: set[str] = set()
        self.in_progress_courses: set[str] = set()
        self.candidate_courses: set[str] = set()

    @cached_property
    def staged(self):
        return self.repo.payload(self.key) or {}

    @cached_property
    def courses(self):
        # Attach analytical capability labels for target-college core courses.
        # Official fields (code/name/credits/category/evidence) remain untouched;
        # `discipline` and `skill_tags` feed the existing recommendation recall(),
        # and the structured `capability` object preserves basis/evidence_nature.
        return {row["code"]: with_capability(row) for row in self.staged.get("courses", [])}

    @cached_property
    def general(self):
        if not self.staged:
            return None
        common = general_by_cohort().get(self.key.cohort)
        if common and verified_pdf(common["source"]["file"], common["source"]["sha256"]):
            return common
        return None

    @cached_property
    def lookup_courses(self):
        general = general_courses(self.general)
        return general | self.courses

    def evidence(self, row):
        evidence = row.get("evidence") or {}
        if evidence.get("verification") != "verified" or not evidence.get("page"):
            return row
        pair = (evidence["file"], evidence["page"])
        ref = self.references.setdefault(pair, len(self.references) + 1)
        # D09：记下「这个编号直接支撑哪些课程」。规则条文类证据没有 code，
        # 于是它天然不支撑任何单门课程的属性——正文拿它断言学分/先修即为错误关联。
        if row.get("code"):
            self.ref_codes.setdefault(ref, set()).add(str(row["code"]).upper().replace("-", ""))
        return row | {"reference": ref}

    def course(self, row):
        self.seen_courses[row["code"]] = row
        return self.evidence(row)

    @cached_property
    def declared_grades(self):
        return CourseRecordRepository(self.db).declared_grades(self.context.student_id, self.key)

    def recommend_courses(self, args):
        self.recommendation_executed = True
        return recommendations(self, args, rank)

    def academic_pathway(self, args):
        return pathway(self, args)

    def academic_risk(self, args):
        return risk(self, args)

    def search_courses(self, args):
        def normalized(text):
            return "".join(text.casefold().split())

        def catalog_text(row):
            return " ".join([row["code"], row["name"], row["category"] or "",
                             row.get("attribute") or "", row.get("group") or "",
                             row.get("course_note") or ""])

        def capability_text(row):
            # Analytical labels only (discipline/skill_tags added by with_capability).
            # Kept separate from catalog_text so an analytical hit is marked, never
            # presented as an official course name/code fact.
            return " ".join([row.get("discipline") or "", row.get("skill_tags") or ""])

        def catalog_text_contains(row):
            haystack = normalized(catalog_text(row))
            return any(normalized(q) in haystack for q in args.queries)

        def category_query_matches(query):
            """Handle category-level queries (通识/通修/荣誉/公共课) without single-title shadowing."""
            q = normalized(query)
            cats = set()
            if "通识" in q:
                cats.add("通识课程")
            if "通修" in q:
                cats.add("通修课程")
            if "荣誉" in q:
                cats.add("荣誉课程")
            if not cats and ("公共课" in q or "公共基础" in q):
                cats.update({"通识课程", "通修课程"})
            if not cats:
                return None
            attr = "必修" if "必修" in q else "选修" if "选修" in q else None
            remainder = re.sub(r"通识|通修|荣誉|公共基础|公共|必修|选修|课程|课|有哪些|有什么|列表|清单|目录|类", "", q)
            pool = [row for row in self.lookup_courses.values() if row.get("category") in cats]
            if attr:
                pool = [row for row in pool if row.get("attribute") == attr or attr in (row.get("category") or "")]
            if remainder:
                narrowed = [row for row in pool if remainder in normalized(catalog_text(row))]
                if narrowed:
                    pool = narrowed
                else:
                    ranked_rem = rank(pool, [remainder], catalog_text, 12)
                    if ranked_rem:
                        pool = ranked_rem
            if not pool:
                return [], 0, []
            # Prioritize courses not yet passed/in-progress, then mandatory courses, then diversify across groups.
            occupied = occupied_codes(self.personal_records) if getattr(self.context, "student_id", None) and self.key else set()
            pool.sort(key=lambda r: (
                1 if r.get("code") in occupied else 0,
                0 if r.get("attribute") == "必修" else 1,
                r.get("suggested_term") if isinstance(r.get("suggested_term"), int) else 99,
                r.get("group") or "",
                r.get("code") or "",
            ))
            groups_seen = list(dict.fromkeys(r.get("group") for r in pool if r.get("group")))
            picked, overflow, per_group = [], [], {}
            for row in pool:
                grp = row.get("group") or row.get("category") or ""
                cap = 4 if row.get("attribute") == "必修" else 2
                if per_group.get(grp, 0) < cap:
                    picked.append(row)
                    per_group[grp] = per_group.get(grp, 0) + 1
                else:
                    overflow.append(row)
            return (picked + overflow)[:10], len(pool), groups_seen[:8]

        matches = []
        total_category_matches = 0
        category_totals = {}
        matched_groups = []
        cat_hits = [(q, category_query_matches(q)) for q in args.queries]
        cat_count = sum(1 for _, hit in cat_hits if hit is not None)
        per_cat_limit = max(4, 10 // cat_count) if cat_count else 10
        for query, cat_hit in cat_hits:
            if cat_hit is not None:
                ranked, total_hits, group_names = cat_hit
                ranked = ranked[:per_cat_limit]
                total_category_matches += total_hits
                category_totals[query] = total_hits
                for g in group_names:
                    if g not in matched_groups:
                        matched_groups.append(g)
            else:
                exact = [row for row in self.lookup_courses.values()
                         if normalized(query) in {normalized(row["code"]), normalized(row["name"])}]
                contained = [r for r in self.lookup_courses.values() if normalized(query) in normalized(r["name"])]
                ranked = exact or contained
                if not ranked:
                    # Official catalog fields first; fall back to analytical capability
                    # semantics so "数据可视化"/"机器学习方向" style queries can find
                    # courses whose names do not literally contain the query.
                    ranked = rank(self.lookup_courses.values(), [query], catalog_text, 6)
                if not ranked:
                    ranked = rank(self.lookup_courses.values(), [query], capability_text, 6)
            matches.extend(row for row in ranked if row not in matches)
        matches = matches[:10 if total_category_matches else 12]
        rows = []
        for row in matches:
            out = self.course(row)
            if "capability" in row and not catalog_text_contains(row):
                # Mark analytical-only hits so the answer layer cannot treat a
                # capability match as an official name/code/credit claim.
                out = out | {"match_kind": "ANALYTICAL_CAPABILITY"}
            rows.append(out)
        extra = {}
        if total_category_matches > len(rows):
            extra["total_matches"] = total_category_matches
        if len(category_totals) > 1:
            extra["category_totals"] = category_totals
        if matched_groups:
            extra["matched_groups"] = matched_groups[:8]
        return {"matches": rows,
                "groups": sorted({row["category"] for row in self.lookup_courses.values() if row["category"]}),
                "coverage": self.staged.get("coverage", "PENDING"),
                "limitation": "学科领域/能力关联标签为分析性推断（ANALYTICAL_INFERENCE），仅用于缩小检索范围，不是官方教学内容、正式先修或毕业要求；课程事实以课号、课名及官方证据为准。",
                **extra}

    def course_details(self, args):
        all_rules = self.repo.prerequisites(self.key)
        for code in args.codes:
            self.checked_relations[code] = [rule for rule in all_rules if rule.course_code == code]
        relations = [rule.model_dump(mode="json", exclude={"curriculum"}) for rule in all_rules
                     if rule.course_code in args.codes or set(rule.required_courses or ()) & set(args.codes)]
        return {"courses": [self.course(self.lookup_courses[code]) for code in args.codes if code in self.lookup_courses],
                "unknown_codes": [code for code in args.codes if code not in self.lookup_courses],
                "known_relations": [self.evidence(row) for row in relations[:24]]}

    @staticmethod
    def requested_rule(row, wording):
        topic = row.get("rule_topic", "")
        label = topic.removesuffix("课程")
        total = row.get("rule_id", "").startswith("grad-") and "毕业" in wording and "学分" in wording
        return bool(total or (label and (topic in wording or (len(label)==2 and label in wording and label!="专业")
                                         or (label=="专业" and "专业课" in wording))))

    def search_rules(self, args):
        readable = pdf_backend() is not None
        program = []
        for row in self.staged.get("rules", []):
            topic = next((item for item in ("专业课程", "通识课程", "通修课程")
                          if row["description"].startswith(item + "学分要求")), None)
            if topic and (hit := re.search(r"(\d+(?:\.\d+)?)\s*学分", row["description"])):
                credits = float(hit[1])
                if topic == "专业课程":
                    source = row["evidence"]
                    approved = approved_catalog().get(_canonical(self.key.model_dump(mode="json")))
                    subtotal = professional_subtotals(source["file"], approved[1]["sha256"], source["page"], credits) if (
                        approved and approved[0] == source["file"] and source.get("page")
                    ) else None
                    if subtotal:
                        program.append({"description": subtotal[1], "evidence": source,
                                        "rule_topic": "专业必修", "rule_credits": subtotal[0]})
                row = row | {"rule_topic": topic, "rule_credits": credits}
            program.append(row)
        program.extend(additional_rules(self.key, self.staged))
        common = common_text(self.general["source"]["file"], self.general["source"]["sha256"]) if self.general else []
        describe = lambda row: row["description"] + " " + (row.get("evidence", {}).get("excerpt") or "")
        headings = [row for row in common if re.search(r"通[识修]课程教学计划", row["description"])]
        # One query may name several categories. Reserve a slot for each evidenced
        # requirement before fuzzy retrieval so a better lexical hit cannot displace its sibling.
        wording = " ".join([*args.queries, getattr(self, "rule_request", "")])
        requested = []
        for row in program:
            if self.requested_rule(row,wording):
                requested.append({**row, "requested_rule": True})
        primary = [row for query in args.queries for row in rank(program, [query], describe, 1)]
        matches = requested[:6]
        for row in (primary[:5] + rank(headings, args.queries, describe, 2)
                    + rank(program, args.queries, describe, 4) + rank(common, args.queries, describe, 4)):
            if not any(item["description"] == row["description"] and item.get("evidence")==row.get("evidence") for item in matches):
                matches.append(row)
        if common:
            scope = "绑定专业的培养方案规则摘录及同届通识通修原文"
        else:
            scope = "绑定专业的培养方案规则摘录"
        limitation = (
            "类别最低学分以本专业培养方案为准，同届课程分组仅用于查询。"
            if common else "同届通识原文当前无法检索，请核对官方文件、校验值及 PDF 解析依赖。"
        )
        return {"matches": [self.evidence(row) for row in matches[:8]],
                "coverage": self.staged.get("coverage", "PENDING"),
                "scope": scope,
                "limitation": limitation,
                "prerequisite_scan": prerequisite_scan(self.key, self.staged),
                "pdf_backend": readable}

    @cached_property
    def policies(self):
        return policy_rows(self.db, self.key.cohort)

    def search_policies(self, args):
        rows = self.policies
        matches = []
        # Official topic words already attached to the reviewed rows. Reusing them
        # as bounded terms keeps colloquial/compound policy names on indexed rows
        # without introducing any new source or inventing a rule.
        known_topics = {word for row in rows
                        for word in (row.get("search_topics") or "").split()}
        for query in args.queries:
            topic = "".join(re.findall(r"[\w]+", query))
            parts = {part[i:i + 4] for part in terms(topic) for i in range(len(part) - 3)}
            document = re.search(r"(20\d{2})\D{0,4}(\d{1,3})\s*号", query)
            def searchable(row):
                return " ".join(row.get(field,"") for field in ("title","version","search_topics","excerpt","fulltext"))
            def by_parts(parts):
                return [row for row in rows if any(part in searchable(row) for part in parts)
                        or (len(topic) in (2, 3) and topic in searchable(row))]
            if document:
                candidates = [row for row in rows if (document[1] in row["version"]
                              and document[2] + "号" in row["version"])]
            else:
                candidates = by_parts(parts)
                if not candidates:
                    # A short topic word or a compound colloquial name is not a
                    # contiguous 4-gram. Fall back only when the strict lookup
                    # found nothing, so existing precise hits stay untouched.
                    loose = {word for word in known_topics if word in topic}
                    loose |= {part[i:i + 2] for part in terms(topic)
                              for i in range(len(part) - 1) if ord(part[i]) > 127}
                    candidates = by_parts(loose)
            for row in rank(candidates, [query], lambda item: searchable(item) + " " + item.get("excerpt", ""),
                            3 if document else 2):
                if not any(m["title"] == row["title"] and m.get("locator")==row.get("locator") for m in matches):
                    body = row.get("fulltext","")
                    if body and topic:
                        # Stay on the approved page. Do not splice clauses across source boundaries.
                        clauses = re.split(r"(?=第[一二三四五六七八九十百零〇0-9]+条)", body)
                        hits = [s for s in clauses if topic in s or any(p in s for p in parts)]
                        if hits:
                            clause = (rank(hits, [query], lambda s:s, 1) or hits)[0]
                            pos = clause.find(topic)
                            if pos < 0:
                                pos = min(clause.find(p) for p in parts if p in clause)
                            start, end = max(0, pos-140), min(len(clause), pos+360)
                            row = row | {"passage": ("…" if start else "") + clause[start:end]
                                         + ("…" if end < len(clause) else "")}
                    matches.append(row)
        # A scope clause explains who is covered, not how the rule works.
        # Include the reviewed clauses from the same applicable edition.
        scoped = {(r["url"],r["version"]) for r in matches if r.get("scope_evidence")}
        for row in rows:
            if (row["url"],row["version"]) in scoped and row.get("excerpt") and not row.get("scope_evidence"):
                if not any(r["url"]==row["url"] and r.get("locator")==row.get("locator") for r in matches):
                    matches.insert(0,row)
        matches.sort(key=lambda r: (not bool(r.get("passage") or r.get("excerpt")), not bool(r.get("passage"))))
        return {"matches": [{field: row[field] for field in row if field not in {
                                "search_topics", "fulltext", "scope_evidence", "cohort", "min_cohort",
                            }}
                            for row in matches[:4]],
                "limitation": "仅供政策咨询；以文件的版本、条款和适用范围为准。正文缺失及现行性待核验的资料不得用于正式审核。"}

    @cached_property
    def record_coverage(self):
        from .audit_workflow import record_status
        return record_status(self.db, self.context.student_id, self.key, self.personal_records)

    def student_records(self, args):
        rows = [row.model_dump(mode="json", exclude={"student_id", "curriculum"})
                for row in self.personal_records
                if (not args.codes or row.course_code in args.codes)
                and (args.status is None or row.completion_status == args.status)]
        end = args.offset + 25
        page = rows[args.offset:end]
        # D09：把这一页里可核验的状态落成 FactCheck 能用的集合。
        # `VERIFIED` 才是已核验的已通过；`USER_DECLARED` 只是学生自报，回显不算违规。
        self.records_seen = True
        self.records_complete = self.records_complete or (
            self.record_coverage == "VERIFIED_COMPLETE" and not args.offset and not args.codes
            and args.status is None and len(rows) <= end)
        for row in page:
            if row["source_type"] == "USER_DECLARED" and row["course_code"] in self.declared_grades:
                row["declared_grade"] = self.declared_grades[row["course_code"]]
            course = self.lookup_courses.get(row["course_code"])
            if course:
                row["catalog_name"] = course["name"]
            code = str(row["course_code"]).upper().replace("-", "")
            if row["completion_status"] == "IN_PROGRESS":
                self.in_progress_courses.add(code)
            elif row["completion_status"] == "PASSED":
                (self.passed_courses if row["source_type"] == "VERIFIED"
                 else self.declared_courses).add(code)
        return {"records": page, "record_status": self.record_coverage, "total": len(rows), "next_offset": end if len(rows) > end else None}

    def planning_constraints(self, args):
        return {k:v for k,v in self.state.items() if k != "advice.last_recommendation"}

    def confirmed_preferences(self, args):
        return [item.model_dump(mode="json") for item in self.context.effective_state if item.scope == "long_term"]

    @cached_property
    def personal_audit(self):
        return audit_workflow(self.db, self.context, self.make_intent("CREDIT_AUDIT"), personal_review=True)

    def run_audit(self):
        if not self.audited:
            self.audit = self.personal_audit
            self.audited = True
        return self.audit

    def credit_audit(self, args):
        result = self.run_audit()
        if result is None:
            return {"available": False}
        data = result.model_dump(mode="json", exclude={"curriculum", "rule_issues"})
        issues = []
        staged_evidence = {entry["rule_id"]: entry
                           for key in ("rules", "prerequisites") for entry in self.staged.get(key, [])}
        for issue in result.rule_issues:
            row = issue.model_dump(mode="json", exclude={"curriculum"})
            source = (issue.source_ref or "").split("#page=")
            if len(source) == 2 and source[1].isdecimal() and issue.evidence_level == "SOURCE_BACKED":
                row = self.evidence(row | {"evidence": {
                    "file": source[0], "page": int(source[1]), "verification": "verified",
                }})
            if issue.evidence_level == "SOURCE_BACKED":
                entry = staged_evidence.get(issue.rule_id) or {}
                evidence = entry.get("evidence")
                if evidence and evidence.get("file") == source[0] and evidence.get("verification") == "verified":
                    if len(source) == 1 or source[1] == str(evidence.get("page")):
                        row = self.evidence(row | {"evidence": evidence})
                        if "description" in entry:
                            row["description"] = entry["description"]
            issues.append(row)
        totals = personal_totals(self.personal_records, self.lookup_courses)
        status = self.record_coverage
        progress = None
        try:
            from .student_records import progress_report
            raw_progress = progress_report(self.db, self.context.student_id)
            if isinstance(raw_progress, dict):
                progress = {k: v for k, v in raw_progress.items() if k != "curriculum"}
        except Exception:
            progress = None
        return data | {
            "record_status": status,
            "rule_issues": issues,
            "personal_credits": None if status == "MISSING" else totals,
            "progress": progress,
            "basis": "个人自查，含自报，不是正式核验",
        }

    def curriculum_options(self, args):
        rows = CurriculumRepository(self.db).catalog(self.context.profile.cohort)
        keys = [(key_from_row(row), row["id"]) for row in rows]
        return [key.model_dump(mode="json") for key, key_id in keys
                if catalog_binding_status(self.db, key, key_id) is True]

    def plan_versions(self, args):
        session = SessionRepository(self.db).get(self.context.student_id, self.context.session_id)
        board_enabled = self.db.execute("SELECT 1 FROM sqlite_master WHERE name='session_board'").fetchone()
        draft = []
        if session and board_enabled:
            board = read_board(self.db, self.context.student_id, self.context.session_id, session["curriculum_fk"],
                               self.key, self.context.state_version)
            if (board.result and board.result.state_version == self.context.state_version
                    and board.result.response.planning):
                draft = [{"candidate_id": row.candidate_id, "label": row.label, "course_codes": row.course_codes,
                          "total_credits": row.total_credits, "turn": board.result.turn,
                          "state_version": board.result.state_version, "has_unknown": row.has_unknown,
                          "eligible": not row.is_simulated and row.valid and not row.has_unknown}
                         for row in board.result.response.planning.plan_candidates]
        repo = PlanRepository(self.db)
        current = self.context.current_plan
        if current is None:
            return {"current": None, "versions": [], "draft_candidates": draft}
        rows = repo.history(self.context.student_id, self.key, current.plan_id, version=args.version)
        return {"current": current.model_dump(mode="json", exclude={"student_id", "curriculum"}),
                "versions": [dict(row) for row in rows], "draft_candidates": draft}

    def run_planner(self, args, scenario=None):
        if (self.scenario if scenario else self.plan) is not None:
            return {"available": False, "reason": "Planner tool has already run for this operation"}
        if not self.staged or self.planning is None:
            return {"available": False, "reason": "No staged official planner catalog"}
        codes = set(args.required_courses + args.excluded_courses + args.allowed_courses)
        if scenario and scenario.remove_course:
            codes.add(scenario.remove_course)
        if codes - self.courses.keys():
            return {"available": False, "unknown_courses": sorted(codes - self.courses.keys())}
        state = dict(self.state)
        if args.allowed_courses:
            state["constraints.candidate_scope"] = list(dict.fromkeys(args.allowed_courses))
        state["advice.omit"] = occupied_codes(self.personal_records)
        required = set(args.required_courses) | set(state.get("constraints.course_selection",{}).get("required_courses",[]))
        if required & state["advice.omit"]:
            return {"available": False, "reason": "指定课程已通过或在修，不能重复安排。"}
        if self.personal_audit is None and self.record_coverage != "MISSING":
            self.run_audit()
        self.advice_gaps = [
            i.rule_id for i in getattr(self.personal_audit, "rule_issues", ())
            if (i.status == "FAIL" or i.unknown_reason == "INCOMPLETE_RECORDS")
            and self.record_coverage != "MISSING"
        ]
        categories = {c.get("category") for c in self.courses.values() if c.get("category")}
        state["advice.gap_groups"] = sorted(g for g in categories if any(
            rule == "cat-" + g or rule.startswith("cat-" + g + "-") for rule in self.advice_gaps))
        if getattr(self,"goal_courses",None):
            state["advice.goal_courses"] = [c for c in self.goal_courses if c in self.courses and c not in state["advice.omit"]]
        overrides = {
            "goal.target_credits": args.target_credits,
            "preferences.avoid_early_morning": args.avoid_early_morning,
            "preferences.prefer_free_friday": args.prefer_free_friday,
            "preferences.preferred_course_groups": args.preferred_course_groups,
        }
        state.update({key: value for key, value in overrides.items() if value is not None})
        # A model echo of a confirmed target must not shadow the effective preference.
        targets = []
        if "goal.target_credits" not in self.state:
            targets = [item.params.get("value") for item in self.context.effective_state
                       if item.key == "target_credits" and item.scope == "long_term"]
            if targets and type(targets[-1]) in (int, float) and args.target_credits == targets[-1]:
                state.pop("goal.target_credits", None)
        auto = getattr(self, "auto_target", None)
        use_auto = (auto and "goal.target_credits" not in self.state
                    and args.target_credits in (None,auto) and not targets)
        if use_auto:
            state["goal.target_credits"] = auto
        bounds = args.model_dump(include={"min_credits", "max_credits"}, exclude_none=True)
        if scenario:
            # The baseline uses the same student, omissions and boundaries as normal planning.
            bounds = {}
        for source in (state.get("constraints.credit_bounds", {}), state.get("advice.session_bounds", {})):
            for name, merge in (("max_credits", min), ("min_credits", max)):
                if source.get(name) is not None:
                    bounds[name] = merge(source[name], bounds.get(name, source[name]))
        if bounds:
            bounds = state.get("constraints.credit_bounds", {}) | bounds
            if bounds.get("min_credits", 0) > bounds.get("max_credits", 40):
                return {"available": False, "reason": "Conflicting credit bounds"}
            state["constraints.credit_bounds"] = bounds
        if args.required_courses or args.excluded_courses:
            initial = state.get("constraints.course_selection", {})
            selection = {name: sorted(set(initial.get(name, ())) | set(getattr(args, name)))
                         for name in ("required_courses", "excluded_courses")}
            if set(selection["required_courses"]) & set(selection["excluded_courses"]):
                return {"available": False, "reason": "Conflicting required and excluded courses"}
            state["constraints.course_selection"] = selection
        intent = self.make_intent("SCENARIO_SIMULATION" if scenario else "PLAN_CREATE")
        change = None
        if scenario:
            from planning.contracts import ScenarioChange

            change = (ScenarioChange(change_type="REMOVE_CANDIDATE", course_code=scenario.remove_course)
                      if scenario.remove_course else ScenarioChange(change_type="UPDATE_TARGET_CREDITS",
                                                                    target_credits=scenario.target_credits))
        formal_audit = audit_workflow(self.db, self.context, self.make_intent("CREDIT_AUDIT"))
        if not self.audited:
            self.audit = self.personal_audit
        result = self.planning(self.db, self.context, intent, state, audit=formal_audit, change=change)
        target_source = ("automatic_memory" if use_auto else "turn_or_plan" if "goal.target_credits" in state else "confirmed_memory"
                         if any(item.key == "target_credits" and item.scope == "long_term"
                                for item in self.context.effective_state) else "default")
        baseline_target = state.get("goal.target_credits", targets[-1] if targets else None)
        if scenario and scenario.target_credits is not None:
            target_source = "scenario"
        self.plan_basis = {"source":target_source, "baseline":baseline_target,
                           "target":scenario.target_credits if target_source=="scenario" else baseline_target,
                           "bounds":state.get("constraints.credit_bounds",{}),
                           "personal_gaps":self.advice_gaps,
                           "ranking":getattr(self,"contributions",{})}
        log.info("planner_target request=%s source=%s simulated=%s",
                 self.context.request_id, target_source, bool(scenario))
        if scenario:
            self.scenario = result
        else:
            self.plan = result
        self.plan_basis["candidates"] = [{
            "id":c.candidate_id, "goal_hits":[code for code in c.course_codes if code in state.get("advice.goal_courses",())],
            "gap_hits":[code for code in c.course_codes if self.courses.get(code,{}).get("category") in state["advice.gap_groups"]],
            "unknown":c.unknown_count, "unmet":c.unmet_preferences[:3],
            "distance":round(c.total_credits-self.plan_basis["target"],2) if type(self.plan_basis["target"]) in (int,float) else None
        } for c in result.plan_candidates]
        # D09 / P0：方案候选与情景候选都是「计划要修」，不是「已经修过」。
        # 记下来供 FactCheck 拦截「你已通过 BDT201」这类升级表述。
        for candidate in result.plan_candidates:
            self.candidate_courses.update(candidate.course_codes)
        data = result.model_dump(mode="json", include={
            "is_simulated", "planning_status", "truncated", "scenario_diff", "infeasibility",
        })
        data["goal_courses"] = list(state.get("advice.goal_courses", []))
        data["warnings"] = result.warnings[:5]
        data["errors"] = [issue.message for issue in result.errors[:5]]
        data["plan_candidates"] = [{
            "label": candidate.label,
            "total_credits": candidate.total_credits,
            "valid": candidate.valid,
            "unknown_count": candidate.unknown_count,
            "hard_issues": [{"status": issue.status, "message": issue.message} for issue in candidate.hard_issues[:6]],
            "unmet_preferences": candidate.unmet_preferences[:5],
            "courses": [{"code": code, "name": self.courses[code]["name"], "credits": self.courses[code]["credits"]}
                        for code in candidate.course_codes if code in self.courses],
        } for candidate in result.plan_candidates[:3]]
        return data

    def plan_semester(self, args):
        return self.run_planner(args)

    def simulate_plan(self, args):
        return self.run_planner(args.baseline, scenario=args)

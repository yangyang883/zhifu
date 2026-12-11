"""Scoped, typed read tools shared by all academic conversations."""
from functools import cached_property, lru_cache
import hashlib
import json
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .academic_advice import AdviceText, pathway, recommendations, risk
from .catalog_activation import catalog_binding_status
from .curriculum_resolver import key_from_row
from .audit_workflow import DATA, audit_workflow
from .db.repository import CourseRecordRepository, CurriculumRepository, PlanRepository, SessionRepository, StagedCurriculumRepository
from .session_board import read_board

Query = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Credits = Annotated[float, Field(ge=0, le=40)]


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


class Recommendation(Args):
    goal: AdviceText
    queries: list[AdviceText] = Field(min_length=1, max_length=6)
    background: list[AdviceText] = Field(default_factory=list, max_length=4)
    limit: int = Field(default=4, ge=1, le=5)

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
    "search_courses": (Search, "Search names, codes or groups in the official catalog. Use short Chinese topic terms or exact names. Returns up to 18 matches with evidence and available groups."),
    "recommend_courses": (Recommendation, "Use for personalized course recommendations. Supply the user's current goal, stated background and short course/topic search terms. Verified passed and current enrollment are excluded; user-declared records are labeled. For different goals revise the query terms. General skills and official prerequisites are distinct."),
    "academic_pathway": (AcademicPathway, "Use for multi-semester study or career paths, including 'from now until graduation'. Retrieve real courses first, then propose stages with exact codes from scoped results. Skills, exercises, priorities and risk notes are advice. Does not solve across semesters or verify offerings."),
    "academic_risk": (Args, "Use only for graduation-requirement, credit-shortfall or risk questions; include actual Planner checks if already run. Not for study-path or course-recommendation questions. Rule states, incomplete evidence and advice must remain distinct."),
    "course_details": (Courses, "Look up exact course codes, credits, categories, suggested term and known prerequisite/dependent relations. An empty relation list means unknown. Teaching content and offerings may be unavailable."),
    "search_rules": (Search, "Find scoped official rule excerpts and cohort-wide general requirements text. Supply short Chinese phrases. Returns at most 8 excerpts with source and page. No match is not proof the rule does not exist."),
    "student_records": (Records, "Read current student's passed/failed/in-progress records, optionally filtered by status and codes. Returns at most 25 plus pagination, with verification status. Empty does not establish that the student took no courses."),
    "planning_constraints": (Args, "Read effective current-plan constraints. Does not include confirmed long-term preferences."),
    "confirmed_preferences": (Args, "Read applicable, effective confirmed long-term preferences. Only call when pertinent."),
    "credit_audit": (Args, "Run CreditAudit over official rules and verified student records. The result may be PARTIAL or unavailable."),
    "plan_semester": (Plan, "Run Planner for a real semester draft using official candidates and active preferences. Optional overrides apply only to this draft. Accepts exact codes, soft credit target or explicit hard bounds. Unknown constraints remain unknown."),
    "simulate_plan": (Scenario, "Run an isolated Planner what-if: compare a baseline with one credit-target change or one course removal."),
    "plan_versions": (Details, "Read current formal plan and prior versions of its lineage in the bound curriculum, optionally one version. Does not retrieve unrelated plans."),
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


@lru_cache(maxsize=4)
def common_text(file, sha256):
    """Search the cohort-wide PDF only. Program PDFs can contain several majors."""
    pymupdf = pdf_backend()
    if pymupdf is None:
        return []

    path = DATA / "curriculum-source" / file
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != sha256:
        return []
    rows = []
    with pymupdf.open(path) as pdf:
        for page in pdf:
            lines = [" ".join(line.split()) for line in page.get_text().splitlines() if line.strip()]
            for start in range(0, len(lines), 6):
                excerpt = " ".join(lines[max(0, start - 1):start + 7])[:600]
                rows.append({"description": excerpt, "evidence": {
                    "file": file, "page": page.number + 1, "verification": "verified",
                }})
    return rows


class AcademicTools:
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
        return {row["code"]: row for row in self.staged.get("courses", [])}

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

    def recommend_courses(self, args):
        return recommendations(self, args, rank)

    def academic_pathway(self, args):
        return pathway(self, args)

    def academic_risk(self, args):
        return risk(self, args)

    def search_courses(self, args):
        matches = rank(self.courses.values(), args.queries,
                       lambda row: " ".join([row["code"], row["name"], row["category"] or "", row.get("course_note") or ""]), 18)
        return {"matches": [self.course(row) for row in matches],
                "groups": sorted({row["category"] for row in self.courses.values() if row["category"]}),
                "coverage": self.staged.get("coverage", "PENDING")}

    def course_details(self, args):
        all_rules = self.repo.prerequisites(self.key)
        for code in args.codes:
            self.checked_relations[code] = [rule for rule in all_rules if rule.course_code == code]
        relations = [rule.model_dump(mode="json", exclude={"curriculum"}) for rule in all_rules
                     if rule.course_code in args.codes or set(rule.required_courses or ()) & set(args.codes)]
        return {"courses": [self.course(self.courses[code]) for code in args.codes if code in self.courses],
                "unknown_codes": [code for code in args.codes if code not in self.courses],
                "known_relations": [self.evidence(row) for row in relations[:24]]}

    def search_rules(self, args):
        rows = list(self.staged.get("rules", []))
        general = json.loads((DATA / "general_requirements.json").read_bytes())
        common = next((row for row in general["cohorts"] if row["cohort"] == self.key.cohort), None)
        readable = pdf_backend() is not None
        if common and self.staged and readable:
            source = common["source"]
            rows.extend(common_text(source["file"], source["sha256"]))
        limitation = (
            "当前检索未纳入校级或院系专项政策通知。关键词命中不能证明政策存在或适用于学生。"
            if readable else
            "当前运行环境缺少 PDF 解析组件（pymupdf），本轮的培养方案规则摘录可用，但同届通识文件未能检索；"
            "这不是文件不存在，请安装依赖后重试。"
        )
        return {"matches": [self.evidence(row) for row in rank(rows, args.queries, lambda row: row["description"] + " " + (row.get("evidence", {}).get("excerpt") or ""), 8)],
                "coverage": self.staged.get("coverage", "PENDING"),
                "scope": "绑定专业的培养方案规则摘录和同届通识通修文件",
                "limitation": limitation,
                "pdf_backend": readable}

    def student_records(self, args):
        rows = [row.model_dump(mode="json", exclude={"student_id", "curriculum"})
                for row in CourseRecordRepository(self.db).completed(self.context.student_id, self.key)
                if (not args.codes or row.course_code in args.codes)
                and (args.status is None or row.completion_status == args.status)]
        end = args.offset + 25
        page = rows[args.offset:end]
        # D09：把这一页里可核验的状态落成 FactCheck 能用的集合。
        # `VERIFIED` 才是已核验的已通过；`USER_DECLARED` 只是学生自报，回显不算违规。
        self.records_seen = True
        self.records_complete = self.records_complete or len(rows) <= end
        for row in page:
            code = str(row["course_code"]).upper().replace("-", "")
            if row["completion_status"] == "IN_PROGRESS":
                self.in_progress_courses.add(code)
            elif row["completion_status"] == "PASSED":
                (self.passed_courses if row["source_type"] == "VERIFIED"
                 else self.declared_courses).add(code)
        return {"records": page, "total": len(rows), "next_offset": end if len(rows) > end else None}

    def planning_constraints(self, args):
        return self.state

    def confirmed_preferences(self, args):
        return [item.model_dump(mode="json") for item in self.context.effective_state if item.scope == "long_term"]

    def run_audit(self):
        if not self.audited:
            self.audit = audit_workflow(self.db, self.context, self.make_intent("CREDIT_AUDIT"))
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
        for issue in result.rule_issues[:12]:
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
        return data | {"rule_issues": issues}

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
        codes = set(args.required_courses + args.excluded_courses)
        if scenario and scenario.remove_course:
            codes.add(scenario.remove_course)
        if codes - self.courses.keys():
            return {"available": False, "unknown_courses": sorted(codes - self.courses.keys())}
        state = dict(self.state)
        overrides = {
            "goal.target_credits": args.target_credits,
            "preferences.avoid_early_morning": args.avoid_early_morning,
            "preferences.prefer_free_friday": args.prefer_free_friday,
            "preferences.preferred_course_groups": args.preferred_course_groups,
        }
        state.update({key: value for key, value in overrides.items() if value is not None})
        bounds = args.model_dump(include={"min_credits", "max_credits"}, exclude_none=True)
        if bounds:
            bounds = state.get("constraints.credit_bounds", {}) | bounds
            if bounds.get("min_credits", 0) > bounds.get("max_credits", 40):
                return {"available": False, "reason": "Conflicting credit bounds"}
            state["constraints.credit_bounds"] = bounds
        if args.required_courses or args.excluded_courses:
            state["constraints.course_selection"] = args.model_dump(
                include={"required_courses", "excluded_courses"})
        intent = self.make_intent("SCENARIO_SIMULATION" if scenario else "PLAN_CREATE")
        change = None
        if scenario:
            from planning.contracts import ScenarioChange

            change = (ScenarioChange(change_type="REMOVE_CANDIDATE", course_code=scenario.remove_course)
                      if scenario.remove_course else ScenarioChange(change_type="UPDATE_TARGET_CREDITS",
                                                                    target_credits=scenario.target_credits))
        result = self.planning(self.db, self.context, intent, state, audit=self.run_audit(), change=change)
        if scenario:
            self.scenario = result
        else:
            self.plan = result
        # D09 / P0：方案候选与情景候选都是「计划要修」，不是「已经修过」。
        # 记下来供 FactCheck 拦截「你已通过 BDT201」这类升级表述。
        for candidate in result.plan_candidates:
            self.candidate_courses.update(candidate.course_codes)
        data = result.model_dump(mode="json", include={
            "is_simulated", "planning_status", "truncated", "scenario_diff", "infeasibility",
        })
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

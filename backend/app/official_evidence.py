"""Bind official fact claims to the evidence domain that can actually prove them.

A course lookup receipt cannot prove a graduation rule, a policy index cannot
prove an execution condition, and the absence of a prerequisite record cannot
prove that no prerequisite exists. This module keeps those boundaries explicit
so the answer layer can (a) refuse definite in-school claims without the
matching receipt and (b) name the unverified sub-question instead of dropping
the rest of a compound answer.

Pure functions only: no model calls, no state, no writes.
"""
import re

from ai.grounding import course_codes, course_titles

COURSE = "course"
PREREQUISITE = "prerequisite"
RULE = "rule"
POLICY = "policy"
SYLLABUS = "syllabus"
RECORD = "record"

DOMAINS = (COURSE, PREREQUISITE, RULE, POLICY, SYLLABUS, RECORD)

# What the user asked to verify. General study advice and personal analysis are
# deliberately absent: they must never be forced to carry official evidence.
_ASK = {
    PREREQUISITE: re.compile(r"先修|前置(?:课|要求|课程|条件)|预修|先修关系"),
    RULE: re.compile(r"通识|通修|专业(?:必修|选修|课程|要求|学分)|毕业(?:要求|条件|最低|资格|学分)"
                     r"|总学分|培养方案|学分要求|实践(?:教学)?(?:环节)?学分|课程学分要求"
                     r"|哪几类学分|类别.{0,6}学分|补足类别|重点.{0,4}类别"),
    POLICY: re.compile(r"政策|办法|规定|通知|细则|条例|文件|文号|条款|现行|施行|废止"
                       r"|适用(?:范围|条件)|资格|学籍管理|管理规定"),
    SYLLABUS: re.compile(r"教学大纲|教学内容|讲授内容|课堂(?:上讲|里讲)|会不会教|是否教授"
                         r"|教.{0,4}(?:什么|哪些|某技术)"),
    COURSE: re.compile(r"课程代码|课号|课程名称|课名|课程类别|学分.{0,6}类别|代码.{0,6}学分"
                       r"|哪[几些]门课|课程目录|官方目录|[A-Za-z]{2,5}-?\d{3}|《[^》]+》"),
    RECORD: re.compile(r"已通过|已修|在修|成绩|绩点|挂科|修读记录|修读情况|学分自查|已获(?:得)?学分"),
}

# The marker that makes a sentence a claim about a given domain. Kept generic
# (topic words and shapes), never a copy of any test sentence.
_CLAIM = {
    PREREQUISITE: re.compile(r"先修|前置|预修"),
    RULE: re.compile(r"通识|通修|专业(?:必修|选修|课程)|毕业|总学分|培养方案|学分要求"
                     r"|实践教学|学分小计|模块|哪几类|类别"),
    POLICY: re.compile(r"政策|办法|规定|通知|细则|条例|文件|条款|资格|适用|现行|施行|废止|校内"),
    SYLLABUS: re.compile(r"教学大纲|教学内容|讲授内容|会教|教你|涵盖|覆盖|涉及|教授|主讲"
                         r"|重点讲|主要讲|核心主题|入门基础课|课上|课堂|以.{0,8}为主"),
    COURSE: re.compile(r"课程代码|课号|学分|必修|选修|限选|任选|课程目录|官方目录|开课"
                       r"|[A-Za-z]{2,5}-?\d{3}|《[^》]+》"),
    RECORD: re.compile(r"已通过|已修|在修|成绩|绩点|挂科|修读"),
}

# An honest statement of the evidence boundary is never an unsupported claim.
# These are concrete "cannot verify" collocations, not a bare negation: "没有
# 强制前置课" is itself the definite claim that must be blocked. A mere "查不到"
# is kept out of this list because the same sentence may go on to turn UNKNOWN
# into an official "no prerequisite" conclusion.
_UNKNOWN = re.compile(
    r"无法(?:核实|确认|查到|查证|判断|证明)|未能(?:核实|查到|取得)|未(?:核实|列出|检索|找到|提供|明确|给出|纳入)"
    r"|证据(?:不足|缺失)|资料(?:不足|缺失|不全)|待(?:核验|核实|确认)|不确定|不清楚|尚未|不详|待核实"
    r"|不能(?:确认|据此|断定|解释为|证明|推出)|只(?:表示|说明|能说明|是)|不代表|不等于"
    r"|没有(?:列出|找到|取得|提供|明确|给出|具体|可核实|单独的|单列)"
    r"|以.{0,10}(?:学校|官方|教务|原文|最新公布|核验结果).{0,6}为准"
    r"|需(?:要)?(?:向|和|与|请)?(?:学校|教务|官方|老师).{0,10}(?:核实|确认|查询|查证)"
    r"|仅(?:用于|作为|是|供)|属于(?:分析性|推断|建议|一般)|尚需|有待"
)

# UNKNOWN presented as an official negative conclusion. These survive an
# accompanying "查不到/未查到" so the absence of a clause is never published
# as "该课程没有先修要求" / "无硬性前置要求".
_UNKNOWN_AS_FACT = re.compile(
    r"(?:没有|无|不设|既没有|也没有|即无|不存在|不要求|无需|不需要|不涉及)"
    r"[^，,。；;！？\n]{0,12}?"
    r"(?:强制|建议|硬性|任何|明确|指定|单独|对应|具体|相关|官方|其他)?"
    r"(?:先修|前置|大纲|条款|规则|政策|资格|条件|限制|要求|门槛|模块|替代|免修|开课|学分|考核|分级考试|毕业)"
)

# General advice, personal analysis and hypotheticals carry no official claim.
_ADVICE = re.compile(
    r"建议(?:你|先|自行|把|用|从|按|多|结合|在|把)|可以(?:先|自行|考虑|尝试|把)|不妨"
    r"|自行(?:选择|安排|核对)|一般来说(?:的)?(?:学习|方法)"
    r"|属于(?:个人|学习|课外|复习)?建议|只是(?:假设|举例|建议)|自拟例子|假设|如果|假如"
)

# A definite assertion: a number with an academic unit, or a rule/identity verb
# tied to the domain marker. Hedges above win over this.
_ASSERT = re.compile(
    r"\d+(?:\.\d+)?\s*(?:学分|分|门|年|年级|学期|%|％|个月|周|次|项|条|以上|以下)"
    r"|\d+(?:\.\d+)?\s*[-–~至到]\s*\d+(?:\.\d+)?"
    r"|必须|不得|不予|应当|须|需(?:要|通过|完成|修满|达到)|要求|规定|计(?:入|为|算)|占"
    r"|属于|列为|设为|定为|准予|资格|标准|门槛|条件|有效|现行|生效|施行|废止|适用|仅限"
    r"|不能跨|不可用|替代|免修|通过才|是|为|有|没有|无|不设|即"
    r"|会教|教你|涵盖|覆盖|涉及|教授|主讲|重点讲|主要讲|不讲|以.{0,8}为考核|门槛低|难度低"
)

_CITATION = re.compile(r"\[\[([^\[\]\r\n]*)\]\]")

_NOTES = {
    PREREQUISITE: "本轮没有取得官方先修关系回执，无法确认是否列出先修要求；缺少先修资料只表示未核实，不能解释为没有先修要求。",
    RULE: "本轮没有取得官方培养方案规则回执，通识、通修、专业与毕业等学分要求的具体数值和适用条件无法核实。",
    POLICY: "本轮没有取得政策原文回执，具体执行条件、资格、时间与适用范围无法核实；政策标题或历史版本不作为现行规则。",
    SYLLABUS: "官方教学大纲未纳入本轮资料，不能确认课程实际讲授的技术或内容；能力标签只是分析性关联。",
    COURSE: "本轮没有取得官方课程目录回执，课程代码、学分与类别无法核实。",
    RECORD: "本轮没有取得个人修读记录回执，已通过、在修与成绩状态无法核实。",
}
# A course-details receipt that contains no verified relation is a different
# state from "no detail lookup was executed at all"; name it precisely.
_DETAIL_CHECKED_NOTE = ("官方课程详情中没有列出可核实的先修关系，缺少先修资料只表示未核实，"
                        "不能据此断定没有先修要求。")


def _verified(row):
    return (row.get("evidence") or {}).get("verification") == "verified" and bool(row.get("reference"))


_INQUIRY = re.compile(
    r"吗|呢|多少|几|哪些|哪|是什么|有没有|是否|查|核对|核实|列出|给出|说明|分别"
    r"|要求|条件|规定|怎么|如何|凭什么|讲清|照官方|能不能|可不可以|属于|查得到|标出"
)

# A lookup of one course's catalog metadata (name/code/credits/category/page)
# is a COURSE question even when it says "in the training plan" or "category".
# Only aggregate credit-rule wording turns the same clause into a RULE question.
# Generic shapes only: no course name or fixed phrasing is hard-coded.
_SIMPLE_COURSE_FACT = re.compile(
    r"课程代码|课号|叫什么|名称|多少学分|几学分|学分是|属于哪[一类]|"
    r"哪[一类]|类别|第几页|页码|出处|[A-Za-z]{2,5}-?\d{3,4}|《[^》]+》")
_RULE_AGGREGATE = re.compile(
    r"毕业最低|最低总学分|总学分|三类分别|各类分别|分别要修|修够|"
    r"哪几类学分|课程学分要求|实践教学|通识.{0,8}通修|通修.{0,8}通识")
_COURSE_LISTING_ASK = re.compile(
    r"(?:有哪些|有什么|有啥|还有什么|还有啥|还要修|还要学|要修|要学|差哪些|缺哪些|没修|列出|列一下|查一下|查一查|看看|看下|哪几门|哪些).{0,10}"
    r"(?:通识|通修|荣誉|公共)(?:必修|选修|核心)?(?:课程|课)"
    r"|(?:通识|通修|荣誉|公共)(?:通识|通修)?(?:必修|选修|核心)?(?:课程|课).{0,8}"
    r"(?:有哪些|有什么|有啥|还要修|还要学|要修啥|要修什么|要学啥|要学什么|能选啥|能选什么|可选哪些|差哪些|缺哪些|没修|列表|清单|目录|包括哪些|都有什么)")
_GENERAL_CREDIT_RULE = re.compile(r"学分要求|多少学分|几学分|修够|修满|毕业最低|总学分")


def asked_domains(message, history=()):
    """Official fact domains the current turn actually asks about.

    A bound curriculum mentioned only as the scope of a planning/recommendation
    request is not a new fact question, so each clause needs its own inquiry
    marker before its domain words count as an ask.
    """
    found = set()
    for clause in re.split(r"[。！？；\n？?]+", message or ""):
        if clause.strip() and (_INQUIRY.search(clause) or _COURSE_LISTING_ASK.search(clause)):
            domains = {name for name, pattern in _ASK.items() if pattern.search(clause)}
            # A single-course catalog lookup must not light the RULE domain just
            # because it mentions "培养方案"/"类别"/"学分". Keep COURSE (and any
            # explicitly asked prerequisite); drop only the spurious RULE hit.
            if RULE in domains and _SIMPLE_COURSE_FACT.search(clause) and not _RULE_AGGREGATE.search(clause):
                domains.discard(RULE)
            # Asking to list/browse general-ed courses ("有哪些通识课/通修必修课/还有什么通识通修课程")
            # is a COURSE catalog lookup, not a credit-rule requirement question.
            if _COURSE_LISTING_ASK.search(clause) and not _GENERAL_CREDIT_RULE.search(clause):
                domains.add(COURSE)
                domains.discard(RULE)
            found.update(domains)
    return found


def evidenced_domains(results):
    """Domains backed by a real, verified receipt of the matching type.

    A course receipt never lights RULE/POLICY/PREREQUISITE/SYLLABUS; a policy
    index without passage text never lights POLICY; analytical capability tags
    never light COURSE. SYLLABUS has no source in this product by design.
    """
    found = set()
    for result in results or []:
        if result.get("status") != "ok":
            continue
        tool, data = result.get("tool"), result.get("data") or {}
        if not isinstance(data, dict):
            continue
        if tool in {"search_courses", "course_details"}:
            rows = (data.get("matches") or []) + (data.get("courses") or [])
            if any(_verified(row) and row.get("match_kind") != "ANALYTICAL_CAPABILITY" for row in rows):
                found.add(COURSE)
        if tool in {"course_details", "recommend_courses"}:
            relations = (data.get("known_relations") or []) + [
                relation for item in data.get("recommendations") or []
                for relation in (item.get("prerequisites") or [])]
            if any(_verified(row) and row.get("evidence_state") == "VERIFIED" for row in relations):
                found.add(PREREQUISITE)
        if tool in {"search_rules", "academic_risk", "credit_audit"}:
            rows = (data.get("matches") or []) + (data.get("rules") or []) + (data.get("rule_issues") or [])
            if any(_verified(row) for row in rows):
                found.add(RULE)
        if tool == "search_policies":
            if any(row.get("passage") or row.get("excerpt") for row in data.get("matches") or []):
                found.add(POLICY)
        if tool == "student_records" and data.get("records") is not None:
            found.add(RECORD)
        if tool == "credit_audit":
            found.add(RECORD)
    return found


_COURSE_CATALOG_CLAIM = re.compile(r"课程代码|课号|学分|必修|选修|限选|任选|课程目录|官方目录|开课")
_RECORD_ARCHIVE_MARKER = re.compile(r"自报|自述|学业档案|个人档案|档案录入|档案记录")


def unproved_domain(sentence, evidenced):
    """Return the domain of a definite in-school claim with no matching receipt."""
    text = _CITATION.sub("", sentence or "")
    if not text.strip() or _UNKNOWN.search(text) or _ADVICE.search(text):
        return None
    if not (_ASSERT.search(text) or _UNKNOWN_AS_FACT.search(text)):
        return None
    # A course identity (code or title) with a course receipt is a verified
    # course fact; NativeFacts.supports() owns its credit/category consistency.
    # Do not re-label it as a rule/policy claim just because the category word
    # also appears in a rule topic, and do not drop the answered part.
    if COURSE in evidenced and (course_codes(text) or course_titles(text)):
        return None
    # A credit-rule or credit-audit summary (no specific course code/title) with
    # a RULE receipt is a rule/audit fact, not a single-course catalog claim just
    # because it contains the unit word "学分" or category words like "必修/选修".
    if RULE in evidenced and _CLAIM[RULE].search(text) and not course_codes(text) and not course_titles(text):
        return None
    record_only = (
        RECORD in evidenced
        and not _COURSE_CATALOG_CLAIM.search(text)
        and bool(_CLAIM[RECORD].search(text) or _RECORD_ARCHIVE_MARKER.search(text))
    )
    for domain in DOMAINS:
        if domain == COURSE and record_only:
            continue
        if domain not in evidenced and _CLAIM[domain].search(text):
            return domain
    return None


def unverified_notes(message, results, history=()):
    """Name each unverified official sub-question without dropping the rest."""
    evidenced = evidenced_domains(results)
    detail_checked = any(row.get("status") == "ok" and row.get("tool") == "course_details"
                         for row in results or [])
    return [(_DETAIL_CHECKED_NOTE if domain == PREREQUISITE and detail_checked else _NOTES[domain])
            for domain in DOMAINS
            if domain in asked_domains(message, history) and domain not in evidenced]

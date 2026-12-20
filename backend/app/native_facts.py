"""Check the Native answer's supported fact shapes against current, typed tool rows."""
import re

from ai.grounding import course_codes, course_titles, ground_answer
from .official_evidence import evidenced_domains, unproved_domain

CITATION = re.compile(r"\[\[([^\[\]\r\n]*)\]\]")
_CREDITS = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*(?:个)?\s*学分")
_REQUIREMENT = re.compile(r"(?:要求|至少|最低|需(?:要)?|为|不少于)(?:(?:总|课程|实践)?学分)?\s*(\d{1,3}(?:\.\d+)?)")
_LIMITATION = re.compile(r"无法|未核验|待核验|未核实|未查到|证据不足|未提供|没有官方记录|不清楚|未知|UNKNOWN")
_GRADUATION = re.compile(r"毕业.{0,12}(学分|要求)|培养方案.{0,10}(总学分|总要求)|毕业最低")
_RULE_TOPIC = re.compile(
    r"专业(?:方向|基础)?(?:必修|选修|任选|限选)(?:课(?:程)?)?|专业课程|通识(?:课程)?|通修(?:课程)?")
_TOTAL = re.compile(r"总学分|合计|总计|共计|一共|总共")
# A summary over a result set (all / every / only / max / min) is an official
# claim about the actual returned rows, not a general remark. Keep these words
# generic so any catalog/rule/plan aggregation is checked against the receipts.
_UNIVERSAL = re.compile(r"所有|均为|都是|全部|每门|各门|统一(?:为|是)|(?:这|该|以上|本轮)[^。！？\n]{0,12}门课.{0,8}(?:都|均|全)")
_EXTREME = re.compile(r"最高|最低|仅有|只有")
# "毕业最低要求 142 学分" is an official rule value, not an extremum claim
# over the returned course set; supports_requirement() owns that check.
_RULE_EXTREME = re.compile(r"最低(?:总)?学分|最低(?:学分)?要求|毕业最低|最高(?:总)?学分|学分(?:的)?(?:上限|下限)")
# A course currently being taken is neither earned credit nor a retake requirement.
_IN_PROGRESS_MISREAD = re.compile(
    r"(?:在修|正在修|进行中|还在上|未修完)[^。！？\n]{0,30}(?:需重修|要重修|需替换|或替换|当作挂科)"
    r"|(?:这门课|该课|它)[^。！？\n]{0,12}不计入已获学分[^。！？\n]{0,6}(?:需|要|须)")
_ESTIMATE = re.compile(r"约|大约|估计|大概|累计|折算下来|算下来")
_PLAN_RESULT = re.compile(r"(?:这|该|以上)(?:个|组|些)?(?:组合|方案|候选).{0,16}(?:满足|符合|可行|达到)|(?:已|共)生成.{0,8}(?:候选|组合)")
_PLAN_ASSURANCE = re.compile(r"(?:合规|可行|满足全部条件)(?:的)?(?:候选|方案|组合)")
_RECORDS = {"PASSED": ("已通过", "已修完", "已经修完", "已完成", "已经完成", "修过", "已修", "已获得", "自述通过", "自报通过", "本人通过"),
            "FAILED": ("未通过", "不及格", "挂科"), "IN_PROGRESS": ("正在修", "在修")}
_DECLARED_MARKERS = (
    "自报", "自述", "你说", "你录入", "你刚录入", "你自己录入", "自行录入",
    "已录入", "你目前录入", "目前录入", "当前录入", "你的记录", "个人记录",
    "学业档案", "个人档案", "档案录入", "档案中", "档案记录", "录入的记录", "录入记录",
)
_OFFICIAL_RECORD_MARKERS = (
    "已核验", "已核实", "教务确认", "教务已核验", "教务记录",
    "官方确认", "官方记录", "正式学籍", "学校学籍",
)
_GRADE_TOKEN = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*分(?![钟别类析配享段层阶解]|以上|以下|左右|上下|及格|以内)")
_GRADE_PREFIX = re.compile(r"(?:满分|满|低于|高于|超过|达到|至少|不少于|不低于|不高于|扣|加|占|约|大约)\s*$")
_CATEGORIES = ("必修", "任选", "限选", "选修")
# Course catalog metadata does not establish teaching content, assessment or difficulty.
_SYLLABUS_CLAIM = re.compile(
    r"(?:这门课|该课(?:程)?|课程|课上|课堂|它).{0,12}?(?:教你|会教|不?考(?:你|查|核|试|算法)|不讲|主讲|重点讲|主要讲|门槛低|难度低|专门讲)"
    r"|(?:下学期|当前学期|本学期)[（(即为是暂按预设\s]*第[一二三四五六七八0-9]+学期"
    r"|(?:课程|这门课|重点|它).{0,8}(?:不是推导|聚焦的是|以.+为考核|门槛低)"
)
_UNSUPPORTED = ("开课", "授课教师", "教学班", "教室", "教学内容", "大纲包括", "上课时间")


def _verified(row):
    return (row.get("evidence") or {}).get("verification") == "verified" and bool(row.get("reference"))


def _code(value):
    return str(value).upper().replace("-", "")


def _name(value):
    return re.sub(r"\s+", "", value or "")


def _numbers(text):
    return {float(value) for value in _CREDITS.findall(text)}


def _grade_numbers(text):
    found = set()
    for match in _GRADE_TOKEN.finditer(text):
        prefix = text[max(0, match.start() - 4):match.start()]
        if _GRADE_PREFIX.search(prefix):
            continue
        value = float(match.group(1))
        if 0 <= value <= 100:
            found.add(value)
    return found


class NativeFacts:
    def __init__(self, results, curriculum):
        self.courses = []
        self.recommended_codes = set()
        self.relations = []
        self.requirements = []
        self.records = []
        self.audits = []
        self.candidates = []
        self.result_codes = set()
        self.incomplete_catalog = False
        self.evidenced = evidenced_domains(results)
        for row in results:
            if row["status"] != "ok" or row["curriculum"] != curriculum or curriculum is None:
                continue
            kind, data = row["tool"], row["data"]
            if kind == "search_courses":
                self.courses.extend(data["matches"])
                if any(r.get("match_kind") == "ANALYTICAL_CAPABILITY" for r in data["matches"]) or (
                        data.get("coverage") not in (None, "COMPLETE", "VERIFIED")):
                    self.incomplete_catalog = True
            elif kind == "course_details":
                self.courses.extend(data["courses"])
                self.relations.extend(data["known_relations"])
            elif kind == "recommend_courses":
                for item in data["recommendations"]:
                    self.courses.append(item["course"])
                    self.recommended_codes.add(_code(item["course"]["code"]))
                    self.relations.extend(item["prerequisites"])
                    self.records.extend(dict(record, course_code=item["course"]["code"])
                                        for record in item.get("records", []))
            elif kind == "academic_pathway":
                for stage in data["stages"]:
                    self.courses.extend(stage["courses"])
                    for item in stage["deferred"]:
                        self.courses.append(item["course"])
                        self.relations.extend(item["sources"])
            elif kind == "search_rules":
                self.requirements.extend(data["matches"])
            elif kind == "credit_audit":
                self.requirements.extend(data["rule_issues"])
                self.audits.extend((rule["message"], data.get("simulated", False))
                                   for rule in data["rule_issues"])
            elif kind == "academic_risk":
                self.requirements.extend(data["rules"])
                self.audits.extend((rule["message"], False) for rule in data["rules"])
                self.courses.extend(data["mandatory"]["without_verified_pass"])
            elif kind == "student_records":
                self.records.extend(data["records"])
            elif kind in {"plan_semester", "simulate_plan"}:
                self.candidates.extend((candidate, data["is_simulated"] or kind == "simulate_plan")
                                       for candidate in data["plan_candidates"])
            elif kind == "plan_versions":
                for candidate in data["draft_candidates"]:
                    self.result_codes.update(map(_code, candidate["course_codes"]))

    @property
    def verified_courses(self):
        return [row for row in self.courses if _verified(row)]

    def ground(self, answer, message, history, curriculum_id):
        verified = self.verified_courses
        reported = self.result_codes | {_code(row["code"]) for row in self.courses}
        reported.update(_code(row["course_code"]) for row in self.records if row.get("course_code"))
        reported.update(_code(row["code"]) for plan, _ in self.candidates for row in plan["courses"])
        reported.update(_code(code) for row in self.relations
                        for code in [row["course_code"], *(row.get("required_courses") or [])])
        quoted = "\n".join([message, *(turn["text"] for turn in history)])
        checked = ground_answer(
            answer, verified_codes=[row["code"] for row in verified], reported_codes=reported,
            verified_names=[row["name"] for row in self.courses] +
                           [row.get("course_name") for row in self.relations],
            mentionable_codes=course_codes(quoted),
            mentionable_names=course_titles(quoted) | {
                row["catalog_name"] for row in self.records if row.get("catalog_name")
            },
            current_curriculum=curriculum_id,
        )
        withheld = 0
        parts = re.split(r"([。！？；\n]+)", checked.text)
        output = []
        user_text = "\n".join([message, *(turn["text"] for turn in history if turn["role"] == "user")])
        material = re.compile(r"(?:教材|课件|讲义|课堂笔记|PPT)\s*(?:中|的)?\s*第\s*[一二三四五六七八九十百0-9]+\s*[章节页]", re.I)
        # A topic in an assistant suggestion does not establish what the student's materials contain.
        topic_in_material = re.compile(
            r"(?:课堂笔记|教材|课件|讲义|课程中|课上|PPT).{0,12}?(?:关于|讲过|提到|介绍|涉及|学过|讲解|中的)[「《“]?([^，。？！；、」》”]{2,28})"
            r"|(?:关于|讲过的)[「《“]?([^，。？！；、」》”]{2,28})[」》”]?的(?:课堂笔记|教材|课件|讲义|PPT)", re.I)
        named_material = re.compile(r"[「《“]([^」》”]{1,60})[」》”]")
        section_reference = re.compile(r"(?:小节|章节|课件|教材|课堂笔记|讲义|课程资料|PPT)", re.I)
        declared_context = False
        for index in range(0, len(parts), 2):
            part = parts[index]
            if any(word in part for word in _DECLARED_MARKERS) and not any(
                word in part for word in _OFFICIAL_RECORD_MARKERS
            ):
                declared_context = True
            topics = [first or second for first, second in topic_in_material.findall(part)]
            if section_reference.search(part) and not CITATION.search(part):
                # A quoted concept before an example is not a title in materials
                # mentioned only inside the example. Preserve lists of section names.
                for clause in re.split(r"[，,]|——", part):
                    if not section_reference.search(clause):
                        continue
                    heading, separator, example = clause.partition("：")
                    linked = example if separator and not section_reference.search(heading) else clause
                    topics.extend(named_material.findall(linked))
            locators = material.findall(part)
            missing_domain = unproved_domain(part, self.evidenced)
            if (missing_domain == "course" and "record" in self.evidenced
                    and not any(w in part for w in _CATEGORIES + _UNSUPPORTED)):
                part_codes = course_codes(CITATION.sub("", part))
                rec_with_credits = {_code(r["course_code"]) for r in self.records
                                    if r.get("course_code") and r.get("catalog_credits") is not None}
                if part_codes and part_codes <= rec_with_credits:
                    missing_domain = None
            if (all(value in user_text for value in locators + topics)
                    and self.supports(part, declared_context=declared_context)
                    and not missing_domain):
                output.append(part)
                if index + 1 < len(parts):
                    output.append(parts[index + 1])
            else:
                withheld += 1
        return "".join(output).strip(), checked.withheld_blocks + withheld, bool(checked.caveat or withheld)

    def supports(self, sentence, *, declared_context=False):
        if re.search(r"无(?:需任何)?先修(?:课|要求|门槛|限制)|没有(?:任何)?先修|不设先修|保证开课|保证无冲突|时间无冲突|不存在时间冲突", sentence):
            return False
        refs = set(CITATION.findall(sentence))
        text = CITATION.sub("", sentence)
        codes, titles = course_codes(text), course_titles(text)
        official_rows = self.verified_courses
        # Co-occurrence at paragraph level cannot prove that a name belongs to a code.
        # Check explicit pairs locally, including reversed and unquoted catalog names.
        if codes:
            if self.recommended_codes and codes - self.recommended_codes and re.search("推荐|优先选|建议选", text):
                return False
            names = {}
            for row in official_rows:
                names.setdefault(_name(row["name"]), set()).add(_code(row["code"]))
            for row in self.records:
                if row.get("catalog_name") and row.get("course_code"):
                    names.setdefault(_name(row["catalog_name"]), set()).add(_code(row["course_code"]))
            compact = _name(text).upper()
            for name in sorted(names, key=len, reverse=True):
                if not name:
                    continue
                token = re.escape(name.upper())
                for left, right in re.findall(
                        rf"([A-Z]{{2,8}}-?\d{{3,5}})[:：·《（(]*{token}|"
                        rf"{token}[》）):：·（(]*([A-Z]{{2,8}}-?\d{{3,5}})", compact):
                    if _code(left or right) not in names[name]:
                        return False
                compact = compact.replace(name.upper(), " ")
            if len(codes) == 1 and titles and not all(names.get(t, set()) & codes for t in titles):
                return False
        identity = codes or (
            {_code(row["code"]) for row in self.courses if _name(row["name"]) in _name(text)}
            | {_code(row["course_code"]) for row in self.records
               if row.get("catalog_name") and _name(row["catalog_name"]) in _name(text)}
        )
        resolved = [row for row in official_rows if _code(row["code"]) in identity]
        if refs and not identity:
            scoped = [row for row in official_rows if row["reference"] in refs]
            if len({_code(row["code"]) for row in scoped}) == 1:
                resolved = scoped
        values = _numbers(text)
        verdict = self.consistency(text, values, identity)
        if verdict is False:
            return False
        limitation = _LIMITATION.search(text)
        if limitation and not values and not any(marker in text[:limitation.start()] for marker in
                                                ("已完成", "已修", "已通过", "正式确认", "已排定", "是必修", "必须先修")):
            return not refs
        if (identity or titles or self.recommended_codes) and re.search(
                r"(?:不需要|无需|没有要求|不涉及|零基础|不考|不用学).{0,10}(?:数学|高数|微积分|线代|概率)"
                r"|(?:数学|高数|微积分|线代|概率).{0,8}(?:要求很低|无要求|没要求|门槛低)"
                r"|(?:这门课|该课|课堂|课内|课程|实验课).{0,15}(?:教授|使用|采用|涵盖|会教|要求掌握)", text):
            return False
        if _SYLLABUS_CLAIM.search(text) and (self.courses or self.candidates or titles or identity):
            return False
        if _PLAN_RESULT.search(text) or _PLAN_ASSURANCE.search(text):
            if not self.candidates:
                return False
            if any(word in text for word in ("满足", "符合", "可行", "合规")) and any(
                not candidate["valid"] or candidate.get("unknown_count", 0) > 0
                for candidate, _ in self.candidates
            ):
                return False

        # A grade or completion is supported only by the matching explicit student record.
        statuses = {status for status, words in _RECORDS.items() if any(word in text for word in words)}
        scores = _grade_numbers(text)
        if identity and (statuses or scores):
            if statuses:
                proven = self.record_statuses(identity, text, declared_context=declared_context)
                if len(identity) == 1:
                    status_ok = all((code, status) in proven for code in identity for status in statuses)
                else:
                    status_ok = (all(any((code, status) in proven for status in statuses) for code in identity)
                                 and all(any((code, status) in proven for code in identity) for status in statuses))
            else:
                status_ok = True
            if scores:
                proven_grades = self.record_grades(identity, text, declared_context=declared_context)
                grade_ok = bool(proven_grades) and scores <= proven_grades
            else:
                grade_ok = True
            refs_ok = (not refs) or (bool(resolved) and refs <= {row["reference"] for row in resolved})
            credit_pool = {row.get("credits") for row in resolved if row.get("credits") is not None} | {
                row.get("catalog_credits") for row in self.records
                if _code(row.get("course_code")) in identity and row.get("catalog_credits") is not None
            }
            return (refs_ok and status_ok and grade_ok
                    and (not values or (len(identity) == 1 and values <= credit_pool)))

        earned = re.search(r"已获(?:得)?|已取得|累计获得|已修(?:学分|完)?", text)
        if not identity and values and earned:
            verified_rule_refs = {row.get("reference") for row in self.requirements if _verified(row)}
            if refs and not (refs <= verified_rule_refs):
                return False
            return self.supports_audit_summary(text, values)
        if statuses and not identity and titles:
            return False

        if any(marker in text for marker in _UNSUPPORTED) and (identity or refs or titles):
            return False

        if _GRADUATION.search(text) and (values or _REQUIREMENT.search(text) or refs):
            return self.supports_requirement(text, values or {float(n) for n in _REQUIREMENT.findall(text)}, refs)

        mentions = _RULE_TOPIC.findall(text)
        if mentions and values and not identity and not titles:
            labels = {"专业必修" if label.startswith("专业") and "必修" in label else
                      label[:2] + "课程" if label.startswith(("通识", "通修")) else label for label in mentions}
            supporting = {row.get("rule_topic"): row.get("reference") for row in self.requirements
                          if row.get("rule_topic") in labels and values == {row.get("rule_credits")}
                          and _verified(row)}
            if labels <= supporting.keys() and refs <= set(supporting.values()):
                return True
            verified_rule_refs = {row.get("reference") for row in self.requirements if _verified(row)}
            if (not refs or refs <= verified_rule_refs) and self.supports_audit_summary(text, values, labels=labels):
                return True
            return False

        if _TOTAL.search(text) and values:
            return not refs and any(values == {candidate["total_credits"]}
                                    and (not identity or identity == {_code(c["code"]) for c in candidate["courses"]})
                                    and (not simulated or "模拟" in text or "情景" in text)
                                    and ((label := re.search(r"\bPLAN-[A-Z0-9]+\b", text)) is None
                                         or label.group() == candidate["label"])
                                    for candidate, simulated in self.candidates)

        if "先修" in text and (identity or titles or refs):
            return self.supports_prerequisites(text, identity, refs, resolved)

        matches = [row for row in resolved if not titles or _name(row["name"]) in titles]
        record_matches = [row for row in self.records
                          if _code(row.get("course_code")) in identity
                          and (not titles or _name(row.get("catalog_name")) in titles)]
        if identity and titles and len(identity) == 1 and not matches and not record_matches:
            return False
        categories = {kind for kind in _CATEGORIES if kind in text}
        if categories and (identity or titles or refs) and not all(
            any(kind in ((row.get("category") or "") + (row.get("attribute") or "")) for row in matches)
            for kind in categories
        ):
            return False
        if values and (identity or refs or titles or "这门课" in text or "该课程" in text):
            if len({_code(row["code"]) for row in matches}) == 1:
                if not all(value in {row.get("credits") for row in matches} for value in values):
                    return False
            elif not refs and len({_code(row.get("course_code")) for row in record_matches}) == 1:
                rec_credits = {row.get("catalog_credits") for row in record_matches if row.get("catalog_credits") is not None}
                if not rec_credits or not all(value in rec_credits for value in values):
                    return False
            else:
                return False
        if refs:
            if matches:
                return refs <= {row["reference"] for row in matches}
            if not (identity or values or categories) and "已查到" in text:
                return refs <= {row["reference"] for row in official_rows}
            return self.supports_requirement(text, values, refs)
        # Course identity itself is an official claim when the wording asserts the scoped catalog.
        if identity and any(marker in text for marker in ("本校", "我校", "培养方案", "官方")):
            return identity <= {_code(row["code"]) for row in matches}
        return True

    def _result_credits(self):
        return {float(row["credits"]) for row in self.courses
                if isinstance(row.get("credits"), (int, float))} | {
            float(candidate["total_credits"]) for candidate, _ in self.candidates
            if isinstance(candidate.get("total_credits"), (int, float))}

    def consistency(self, text, values, identity):
        """Reject prose that contradicts the checked result set or audit totals.

        Returns False for a definite contradiction, None when no check applies.
        Numbers and status distinctions belong to the receipts, not the model.
        """
        if _IN_PROGRESS_MISREAD.search(text) and (
                any(r.get("completion_status") == "IN_PROGRESS" for r in self.records) or self.audits):
            return False
        if not values:
            return None
        pool = self._result_credits()
        if _UNIVERSAL.search(text):
            # "所有课程均为 2 学分" needs the whole result set, and a complete catalog.
            if self.incomplete_catalog or len(values) != 1:
                return False
            if pool and any(value != next(iter(values)) for value in pool):
                return False
        if _EXTREME.search(text) and pool and not identity and not _RULE_EXTREME.search(text):
            if "最高" in text and max(pool) not in values:
                return False
            if "最低" in text and min(pool) not in values:
                return False
        # An estimate that mixes in-progress credits into earned credits has no
        # authoritative source; CreditAudit owns every published credit number.
        if self.audits and _ESTIMATE.search(text) and not re.search(r"^仅按已录入记录估算", text):
            allowed = self._result_credits() | {
                float(v) for rule, _ in self.audits
                for v in re.findall(r"(?<![\d.])\d+(?:\.\d+)?", rule)
            }
            if not values <= allowed:
                return False
        return None

    def supports_audit_summary(self, text, values, *, labels=None):
        """Verify credit-audit summary lines (earned / required / gap) against CreditAudit receipts."""
        if not self.audits or not values:
            return False
        earned_text = re.search(r"(?:已获(?:课程学分|得)?|已取得|累计获得|已修(?:学分)?)\s*(\d+(?:\.\d+)?)", text)
        req_text = re.search(r"(?:要求|最低要求|需修)\s*(\d+(?:\.\d+)?)", text)
        gap_text = re.search(r"(?:尚差|缺口上限为?|还差|缺少|差额(?:为)?|剩余(?:缺口)?(?:为)?|缺口(?:为)?)\s*(\d+(?:\.\d+)?)", text)
        topic_labels = labels
        if topic_labels is None:
            mentions = _RULE_TOPIC.findall(text)
            topic_labels = {"专业必修" if label.startswith("专业") and "必修" in label else
                            label[:2] + "课程" if label.startswith(("通识", "通修")) else label
                            for label in mentions} if mentions else set()
        for rule, simulated in self.audits:
            if simulated and not ("模拟" in text or "情景" in text):
                continue
            rule_nums = {float(m) for m in re.findall(r"(?<![\d.])\d+(?:\.\d+)?", rule)}
            if not values <= rule_nums:
                continue
            if topic_labels and not all(label in rule for label in topic_labels):
                continue
            if not topic_labels:
                if "实践" in text and "实践" not in rule:
                    continue
                if not any(word in text for word in (
                    "核验记录", "审核", "自查", "已录入", "自报", "要求", "缺口", "尚差", "还差", "差额", "剩余", "课程学分", "总学分"
                )):
                    continue
            rule_earned = re.search(r"已获(?:课程学分)?\s*(\d+(?:\.\d+)?)", rule)
            if earned_text and rule_earned and float(earned_text.group(1)) != float(rule_earned.group(1)):
                continue
            rule_req = re.search(r"要求\s*(\d+(?:\.\d+)?)", rule)
            if req_text and rule_req and float(req_text.group(1)) != float(rule_req.group(1)):
                continue
            rule_gap = re.search(r"(?:尚差|缺口上限为?)\s*(\d+(?:\.\d+)?)", rule)
            if gap_text and rule_gap and float(gap_text.group(1)) != float(rule_gap.group(1)):
                continue
            return True
        return False

    def record_statuses(self, identity, text, *, declared_context=False):
        results = set()
        declared_ok = (declared_context or any(word in text for word in _DECLARED_MARKERS)) and not any(
            word in text for word in _OFFICIAL_RECORD_MARKERS
        )
        for row in self.records:
            source = row.get("source_type")
            code = _code(row.get("course_code"))
            if code not in identity:
                continue
            if source == "VERIFIED" and row.get("confirmed"):
                results.add((code, row["completion_status"]))
            elif source == "USER_DECLARED" and declared_ok:
                results.add((code, row["completion_status"]))
            elif source == "SIMULATED" and any(word in text for word in ("模拟", "假设")):
                results.add((code, row["completion_status"]))
        return results

    def record_grades(self, identity, text, *, declared_context=False):
        grades = set()
        declared_ok = (declared_context or any(word in text for word in _DECLARED_MARKERS)) and not any(
            word in text for word in _OFFICIAL_RECORD_MARKERS
        )
        for row in self.records:
            code = _code(row.get("course_code"))
            grade = row.get("declared_grade")
            if code not in identity or grade is None:
                continue
            if row.get("source_type") == "USER_DECLARED" and declared_ok:
                grades.add(float(grade))
        return grades

    def supports_requirement(self, text, values, refs):
        supporting = set()
        for row in self.requirements:
            known = row.get("description") or row.get("message") or ""
            ref = row.get("reference")
            if not known or (refs and ref not in refs):
                continue
            if _GRADUATION.search(text):
                if not _GRADUATION.search(known):
                    continue
                targets = {float(number) for number in _REQUIREMENT.findall(known)} or _numbers(known)
                if not values or not values <= targets or (not ref and refs):
                    continue
            elif _name(known).rstrip("。") not in _name(text):
                continue
            if not refs:
                return True
            supporting.add(ref)
        return bool(refs) and refs <= supporting

    def supports_prerequisites(self, text, identity, refs, courses):
        absent = any(word in text for word in ("无需", "没有", "无先修", "不设"))
        # The prefix before “的先修” identifies the dependent course; “是…的先修” reverses it.
        if "的先修" in text:
            prefix = text.split("的先修", 1)[0]
            dependent = course_codes(prefix.rsplit("是", 1)[-1])
        else:
            dependent = course_codes(text.split("先修", 1)[0])
        if not dependent and len(identity) == 1:
            dependent = identity
        supporting = set()
        relation_refs = set()
        for row in self.relations:
            if not _verified(row) or row["evidence_state"] != "VERIFIED":
                continue
            code = _code(row["course_code"])
            if dependent != {code}:
                continue
            required = set(map(_code, row.get("required_courses") or []))
            mentioned = identity - {code}
            if (absent and row["prereq_status"] == "EXPLICIT_NONE") or (
                    not absent and mentioned and mentioned <= required
                    and (not any(word in text for word in ("只有", "仅有")) or mentioned == required)):
                relation_refs.add(row["reference"])
                supporting.add(row["reference"])
                supporting.update(item["reference"] for item in courses if _code(item["code"]) == code)
        return bool(relation_refs) and (not refs or bool(refs & relation_refs) and refs <= supporting)

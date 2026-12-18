"""Preserve independent lookup results when synthesis or grounding omits a need."""

import re


LOOKUPS = {"search_courses", "course_details", "search_rules", "student_records", "planning_constraints",
           "confirmed_preferences", "curriculum_options", "plan_versions", "search_policies"}

# Published answers render citations as single-bracket [N] where N is the source
# id carried in the returned `sources` list. Every number appearing in the body
# (or in a structured card's answer) must be one of those ids.
_CITATION_NUMBER = re.compile(r"\[(\d+)\]")


def cited_ids(text):
    """Numeric source ids cited in a published answer or card answer."""
    return {int(n) for n in _CITATION_NUMBER.findall(text or "")}


def citation_subset_ok(text, source_ids):
    """True when no body/card citation points at a source that was not returned."""
    return cited_ids(text) <= {int(i) for i in source_ids}

# A user asking for course names containing a word wants an exact name filter,
# not a semantic/capability neighbour. Keep the condition generic.
_NAME_CONDITION = re.compile(
    r"(?:名称|课名|名字|课程)?\s*(?:带|含|包含|带有|含有|中含)\s*[《「『“]?([^》」』”\s，,。、]{1,12})[》」』”]?\s*字样"
    r"|[《「『“]([^》」』”]{1,12})[》」』”]\s*字样")


def describe_coverage(schema, tool):
    if tool in LOOKUPS:
        schema["properties"]["covers"] = {
            "type": "string", "maxLength": 80,
            "description": "Optional short label for the user's specific need addressed by this lookup.",
        }
    return schema


def course_reported(row, text):
    code = re.compile(rf'(?<![A-Za-z0-9_-]){re.escape(row["code"])}(?![A-Za-z0-9_-])')
    if row.get("credits") is None:
        return bool(code.search(text))
    credits = re.escape(format(row["credits"], "g"))
    amount = re.compile(rf"(?<![\d.]){credits}(?![\d.])\s*学分")
    return any(code.search(line) and amount.search(line) for line in text.splitlines())


def supplement_answer(results, text, cited, message=""):
    notes, refs, seen, represented = [], set(), set(), set()
    gaps, resolved = {}, set()
    condition = _NAME_CONDITION.search(message or "")
    name_word = (condition.group(1) or condition.group(2)) if condition else ""
    declared = next((row["data"]["needs"] for row in results
                     if row["tool"] == "declare_answer_needs" and row["status"] == "ok"), [])
    for result in results:
        tool = result["tool"]
        if tool not in LOOKUPS or result["status"] == "duplicate":
            continue
        label = result.get("covers") or ""
        label = label if isinstance(label, str) and len(label) <= 80 and label.isalnum() else ""
        if label:
            represented.add(label)
        need = (tool, label)
        data = result.get("data") or {}
        if result["status"] != "ok":
            if label:
                gaps[need] = f"「{label}」未取得可核验结果。"
            continue
        if tool == "student_records":
            statuses = {"PASSED": "已通过", "IN_PROGRESS": "在修", "FAILED": "未通过"}
            records = data.get("records", [])
            if len(records) > 3 or any(r["tool"] in {"recommend_courses","plan_semester","academic_pathway","academic_risk","simulate_plan"} for r in results):
                continue
            for row in records:
                code = row["course_code"]
                grade = row.get("declared_grade")
                if row.get("source_type") != "USER_DECLARED" or not code or (
                        code in text and (grade is None or f"{grade:g}" in text)):
                    continue
                status = statuses.get(row.get("completion_status"))
                if status and (code, status) not in seen:
                    seen.add((code, status))
                    name = row.get("catalog_name") or ""
                    suffix = f"，自报成绩 {grade:g} 分" if grade is not None else ""
                    notes.append(f"按你录入的记录，{name}（{code}）的状态是{status}{suffix}。")
            continue
        fields = {"search_rules": ("matches", "规则原文摘录"),
                  "search_courses": ("matches", "目录核验结果"),
                  "course_details": ("courses", "课程核验结果")}
        if tool not in fields:
            resolved.add(need)
            continue
        key, title = fields[tool]
        rows = [row for row in data[key] if row.get("reference") in result["evidence_ids"]]
        if tool in {"search_courses", "course_details"} and rows:
            official = [row for row in rows if row.get("match_kind") != "ANALYTICAL_CAPABILITY"]
            if official:
                rows = official
            elif any(row.get("match_kind") == "ANALYTICAL_CAPABILITY" for row in rows):
                # Analytical capability hits are not official name/code/credit facts.
                continue
        if tool == "search_courses" and name_word:
            rows = [row for row in rows if name_word in (row.get("name") or "")]
            if not rows:
                continue
        if tool in {"search_courses", "course_details"} and not label and (
                text or any(r["tool"] in {"recommend_courses", "academic_pathway", "plan_semester"}
                            and r["status"] == "ok" for r in results)):
            # A lookup can return many neighbours. Only complete the facts for courses
            # the reviewed answer actually discusses, unless a separate need was declared.
            rows = [r for r in rows if r.get("code") in text or r.get("name") in text]
            if not rows:
                continue
        if not rows:
            subject = f"「{label}」" if label else f"{title}中的一次检索"
            gaps[need] = f"{subject}：本轮没有找到可引用的对应资料。"
            continue
        resolved.add(need)
        if tool == "search_rules":
            # A PDF page can support several different facts. A matching ID alone is insufficient.
            rows.sort(key=lambda row: (not row.get("requested_rule"), not row.get("rule_topic")))
            used = lambda row: row["description"][:36] in text
        else:
            used = lambda row: course_reported(row, text)
        lines = []
        requested = [r for r in rows if r.get("requested_rule")]
        if requested:
            rows = requested
        limit = (len(requested) or 3) if tool == "search_rules" else 2
        for row in rows:
            if used(row):
                continue
            ref = row["reference"]
            content = row["description"][:220] if tool == "search_rules" else f'{row["name"]}（{row["code"]}）'
            if tool != "search_rules" and row.get("credits") is not None:
                content += f' · {row["credits"]:g} 学分'
                if row.get("category"):
                    content += f' · {row["category"]}'
            if (content, ref) in seen:
                continue
            seen.add((content, ref))
            lines.append(f'- {content} [{ref.rsplit(":", 1)[1]}]')
            refs.add(ref)
            if len(lines) == limit:
                break
        if lines:
            notes.append(f"{title}\n" + "\n".join(lines))
    notes.extend(message for need, message in gaps.items() if not need[1] or need not in resolved)
    for label in declared:
        if label.isalnum() and label not in represented and label not in text:
            notes.append(f"「{label}」本轮没有取得明确的核验结果。")
    return notes, refs

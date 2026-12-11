"""Preserve independent lookup results when synthesis or grounding omits a need."""

LOOKUPS = {"search_courses", "course_details", "search_rules", "student_records", "planning_constraints",
           "confirmed_preferences", "curriculum_options", "plan_versions", "search_policies"}


def describe_coverage(schema, tool):
    if tool in LOOKUPS:
        schema["properties"]["covers"] = {
            "type": "string", "maxLength": 80,
            "description": "Optional short label for the user's specific need addressed by this lookup.",
        }
    return schema


def supplement_answer(results, text, cited):
    notes, refs, seen, represented = [], set(), set(), set()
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
        if (tool, label) in seen:
            continue
        seen.add((tool, label))
        data = result.get("data") or {}
        if result["status"] != "ok":
            if label:
                notes.append(f"「{label}」未取得可核验结果。")
            continue
        fields = {"search_rules": ("matches", "规则原文摘录"),
                  "search_courses": ("matches", "目录核验结果"),
                  "course_details": ("courses", "课程核验结果")}
        if tool not in fields:
            continue
        key, title = fields[tool]
        rows = [row for row in data[key] if row.get("reference") in result["evidence_ids"]]
        if not rows:
            notes.append(f"{title}：本轮没有找到可引用的对应资料。")
            continue
        if tool == "search_rules":
            # A PDF page can support several different facts. A matching ID alone is insufficient.
            rows.sort(key=lambda row: not bool(row.get("rule_topic")))
            used = lambda row: row["description"][:36] in text
        else:
            used = lambda row: row["code"] in text and (
                row.get("credits") is None or any(
                    row["code"] in line and "学分" in line and f'{row["credits"]:g}' in line
                    for line in text.splitlines()
                )
            )
        lines = []
        for row in [row for row in rows if not used(row)][:3 if tool == "search_rules" else 2]:
            ref = row["reference"]
            content = row["description"][:220] if tool == "search_rules" else f'{row["name"]}（{row["code"]}）'
            if tool != "search_rules" and row.get("credits") is not None:
                content += f' · {row["credits"]:g} 学分'
                if row.get("category"):
                    content += f' · {row["category"]}'
            lines.append(f'- {content} [{ref.rsplit(":", 1)[1]}]')
            refs.add(ref)
        if lines:
            notes.append(f"{title}\n" + "\n".join(lines))
    for label in declared:
        if label.isalnum() and label not in represented and label not in text:
            notes.append(f"「{label}」本轮没有取得明确的核验结果。")
    return notes, refs

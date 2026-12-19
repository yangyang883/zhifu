"""Reproducible PDF-table supplement. Does not overwrite the versioned import bundle."""
import hashlib
import json
import re
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

# Reviewed PDF page ranges: actual teaching-plan tables only, excluding the
# international-student track and unrelated following major tables.
PROGRAM_PAGES = {
    "uibe-2024-080910T-none": [10, 11],
    "uibe-2024-080910T-数字贸易实验班": [18, 19, 20, 21],
    "uibe-2024-080717T-none": [28, 29],
    "uibe-2024-110209W-none": [32, 39, 40],
    "uibe-2024-120102-none": [32, 46, 47, 48],
    "uibe-2025-120102-none": [14, 15],
    "uibe-2025-080910T-none": [7, 22, 23],
    "uibe-2025-080910T-数字贸易实验班": [32, 33, 34, 35],
    "uibe-2025-080717T-none": [7, 54],
    "uibe-2025-080907T-none": [7, 61],
    "uibe-2025-080910T-中外合作办学项目（乔治梅森）": [42, 43, 44, 45, 46],
}


def clean(value):
    return re.sub(r"\s+", "", value or "")


def number(value):
    return float(value) if re.fullmatch(r"\d+(?:\.\d+)?", value or "") else None


def build():
    original = json.loads((DATA / "general_requirements.json").read_bytes())
    common = []
    for cohort in original["cohorts"]:
        source = cohort["source"]
        path = DATA / "curriculum-source" / source["file"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]
        courses = {}
        category = "通识课程"
        group = sub = ""
        with pymupdf.open(path) as pdf:
            for page in pdf:
                text = page.get_text()
                if "通修课程教学计划" in text:
                    category = "通修课程"
                if "来华留学生" in text or "荣誉课程" in text:
                    # These tracks have independent applicability rules.
                    break
                for table in page.find_tables().tables:
                    for raw in table.extract():
                        row = [clean(v) for v in raw]
                        if len(row) != 9 or not re.fullmatch(r"[A-Z]{2,}\d{3,4}", row[2]):
                            continue
                        if row[0]:
                            if row[0] != group:
                                sub = ""
                            group = row[0]
                        sub = row[1] or sub
                        credit = number(row[6])
                        if credit is None or not row[3]:
                            continue
                        courses[row[2]] = {"code": row[2], "name": row[3], "credits": credit,
                            "category": category, "group": group + sub, "module_levels": [group, sub],
                            "attribute": row[4], "suggested_term": None,
                            "evidence": {"file": source["file"], "page": page.number + 1,
                                         "excerpt": " | ".join(row), "verification": "verified", "extraction": "extracted"}}
        common.append({"cohort": cohort["cohort"], "source": source, "courses": list(courses.values())})
    bundle = json.loads((DATA / "curriculum_target.json").read_bytes())
    audits = {r["key"]["curriculum_id"]: r["audit"] for r in json.loads((DATA / "curriculum_target.audit.json").read_bytes())["curricula"]}
    docs = {}
    table_cache = {}
    def tables(file, page):
        if file not in docs:
            docs[file] = pymupdf.open(DATA / "curriculum-source" / file)
        if (file, page) not in table_cache:
            table_cache[file, page] = [t.extract() for t in docs[file][page - 1].find_tables().tables]
        return table_cache[file, page]
    curricula = []
    for cur in bundle["curricula"]:
        modules = []
        groups = {}
        file = cur["evidence"]["file"]
        tables(file, 1)
        raw_text = (DATA / "curriculum-source" / "text" / file.replace(".pdf", ".txt")).read_text(encoding="utf-8")
        page_text = [clean(p.get_text()) for p in docs[file]]
        assert clean(raw_text) == "".join(page_text), f"Source text changed: {file}"
        audit = audits[cur["key"]["curriculum_id"]]
        gmu = "乔治梅森" in cur["key"]["program_track"]
        pages = set()
        for cat in audit["categories"]:
            offset = len(clean("\n".join(raw_text.splitlines()[:cat["line"] - 1])))
            cumulative = 0
            for n, text in enumerate(page_text):
                cumulative += len(text)
                if cumulative > offset:
                    pages.add(n + 1)
                    break
        # Include the continuation of a split allocation table, never another major block.
        if pages and max(pages) < len(page_text):
            nxt = max(pages) + 1
            if "课程类别" in page_text[nxt - 1][:100]:
                pages.add(nxt)
        categories = {}
        if gmu:
            assert "课程学分为156学分" in page_text[38] and "合计31" in page_text[40]
            pages = {39}
            audit = dict(audit, course_credits=156)
        category = group = ""
        for page in sorted(pages):
            for rows in tables(file, page):
                if not rows or len(rows[0]) != 4 or "课程类别" not in clean(rows[0][0]):
                    continue
                for raw in rows[1:]:
                    a, b, c, d = [clean(v) for v in raw]
                    category = re.split(r"[（(]", a)[0] if a else category
                    if a and (match := re.search(r"[（(](\d+(?:\.\d+)?)", a)):
                        categories[category] = {"required": float(match[1]), "evidence": {"file": file, "page": page, "excerpt": a}}
                    group = re.split(r"[（(]", b)[0] if b else group
                    if group == "英语" and b and (match := re.search(r"[（(](\d+(?:\.\d+)?)", b)):
                        modules.append({"name": "英语", "category": category, "required": float(match[1]),
                                        "evidence": {"file": file, "page": page, "excerpt": b}})
                    credit = number(d)
                    if credit is None:
                        continue
                    if gmu and group in {"核心通识课程", "英语"}:
                        name = c or group
                    elif group == "选修通识课程":
                        name = c if c in {"美育", "劳动"} else "其他选修通识"
                    elif group in {"学科基础课程", "专业方向课程"}:
                        name = group + c
                    elif group == "英语" and "语言技能" in c:
                        continue  # A lower bound is not a separate additive English total.
                    else:
                        name = re.split(r"[（(]", group)[0]
                    if name and not any(m["name"] == name for m in modules):
                        modules.append({"name": name, "category": category, "required": credit,
                            "evidence": {"file": file, "page": page, "excerpt": " | ".join([a,b,c,d])}})
        program_courses = {}
        for p in PROGRAM_PAGES.get(cur["key"]["curriculum_id"], []):
            for rows in tables(file, p):
                header_index = next((i for i,row in enumerate(rows[:3]) if "课程代码" in [clean(v) for v in row]), None)
                if header_index is None:
                    continue
                header = [clean(v) for v in rows[header_index]]
                if "课程代码" not in header or "学分" not in header:
                    continue
                ci, ni, cr = header.index("课程代码"), header.index("课程名称"), header.index("学分")
                current = ""
                for raw in rows[header_index+1:]:
                    row = [clean(v) for v in raw]
                    current = row[0] or current
                    code = row[ci]
                    if not re.fullmatch(r"[A-Z][A-Z0-9]{3,9}", code) or number(row[cr]) is None:
                        continue
                    cat = "通识课程" if "通识" in current else "通修课程" if any(t in current for t in ("数学", "经管法", "新生研讨", "英语", "体育", "政治", "职业发展", "信息技术")) else "专业课程"
                    if gmu and header[0] == '课程组':
                        current_group = current + row[1]
                        if '通识' not in current and not any(t in current for t in ('专业','学科')):
                            cat = '通修课程'
                    else:
                        current_group = current
                    program_courses[code] = {"code": code, "name": (raw[ni] or '').split('\n')[0] if gmu and header[0]=='课程组' else row[ni], "credits": number(row[cr]),
                        "category": cat, "group": current, "suggested_term": None,
                        "evidence": {"file": file, "page": p, "excerpt": " | ".join(row), "verification": "verified", "extraction": "extracted"}}
                    groups[code] = current_group
        for course in ([] if program_courses else cur["courses"]):
            ev = course["evidence"]
            for rows in tables(ev["file"], ev["page"]):
                if not rows or clean(rows[0][0]) not in {"类别", "课程类别"}:
                    continue
                current = ""
                for raw in rows[1:]:
                    row = [clean(v) for v in raw]
                    current = row[0] or current
                    if len(row) > 2 and row[1] == course["code"]:
                        groups[course["code"]] = current
        curricula.append({"key": cur["key"], "modules": modules, "course_groups": groups, "categories": categories,
                          "course_required": audit["course_credits"], "courses": list(program_courses.values()) or None})
    for doc in docs.values():
        doc.close()
    result = {"schema_version": 1, "generated_by": "scripts/build_student_catalog.py",
              "sources": bundle["sources"], "cohorts": common, "curricula": curricula}
    (DATA / "student_catalog.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print({"common_courses": {r["cohort"]: len(r["courses"]) for r in common},
           "curricula": len(curricula), "module_rules": sum(len(r["modules"]) for r in curricula)})


if __name__ == "__main__":
    build()

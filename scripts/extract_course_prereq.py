"""提取培养方案文本中的课程目录与先修关系（样例验证版）。

当前仅适配英语学院（2024/2025）格式，用于验证提取口径，不代表全量交付。

字段来源（逐项可追溯，避免凭空定义）：
  - course_code   : 匹配 ^[A-Z]{2,}\\d{3}$ 的独立行（PDF 表格提取后"列变行"的代码列）
  - course_name   : 代码行的下一行，清理末尾串台的先修段序号数字
  - 先修关系       : "先修"段落中 "修读X《...》需先修Y《...》[和Z《...》]" 句式，正则抓代码
  - prereq_status : 三态，由该课是否出现在先修段决定
      * HAS_PREREQ     -> 先修段明确列出先修课，required_courses 非空，evidence_state=VERIFIED
      * EXPLICIT_NONE  -> 官方明确表述"无先修"（当前语料未出现该表述，留作扩展）
      * UNMENTIONED    -> 先修段未提及，required_courses=null，evidence_state=PENDING
                          （注意：绝不生成 VERIFIED 的空数组，严格区分"明确无"与"未提及"）

页码：从同名 PDF 原件用 PyMuPDF 提取全文，按内容匹配定位 evidence 行首次出现的页码
      （txt 行布局与 fitz 不一致，故用内容匹配而非行号下标映射）。
依赖：PyMuPDF（import pymupdf），需加入 requirements.txt。
"""
import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TEXT_DIR = REPO / "data" / "curriculum-source" / "text"
OUT_PATH = REPO / "data" / "course_prereq.sample.json"

# 课程代码锚点：整行只有 字母+数字（如 ENG183）
RX_CODE_LINE = re.compile(r"^\s*([A-Z]{2,}\d{3})\s*$")
# 先修句式：修读X《名》需先修 ... （先修课可能多个，用"和"连接）
RX_PREREQ = re.compile(r"修读\s*([A-Z]{2,}\d{3})\s*《[^》]*》\s*需先修\s*(.+?)(?:。|$)")
RX_CODE_INLINE = re.compile(r"[A-Z]{2,}\d{3}")
# 课程名末尾串台的数字（先修段序号漏到了名称行尾）
RX_TAIL_NUM = re.compile(r"\s*\d+\s*$")


def clean_name(raw: str) -> str:
    """清理课程名：去首尾空白、去掉末尾串台的先修段序号数字。"""
    name = raw.strip()
    name = RX_TAIL_NUM.sub("", name)
    return name.strip()


def extract_courses(lines):
    """从文本行中提取课程代码+名称列表（按出现顺序，去重相邻重复）。"""
    courses = []
    seen = set()
    for i, line in enumerate(lines):
        m = RX_CODE_LINE.match(line)
        if not m:
            continue
        code = m.group(1)
        name_line = lines[i + 1].strip() if i + 1 < len(lines) else ""
        name = clean_name(name_line)
        # 名称行若本身也是代码行（合并单元格情况），跳过无效名称
        if RX_CODE_LINE.match(name_line):
            name = ""
        key = (code, name)
        if code in seen:
            # 同学院同一代码可能在不同板块重复出现（如学科基础/其他课程），保留首次
            continue
        seen.add(code)
        courses.append({"course_code": code, "course_name": name, "source_line": i + 1})
    return courses


def extract_prereq_pairs(lines):
    """提取先修关系：返回 {course_code: [prereq_codes]}，并记录证据首次出现行号。"""
    pairs = {}
    evidence = {}
    for i, line in enumerate(lines):
        for m in RX_PREREQ.finditer(line):
            target = m.group(1)
            rest = m.group(2)
            prereqs = RX_CODE_INLINE.findall(rest)
            # 去掉可能误抓的 target 自身
            prereqs = [c for c in prereqs if c != target]
            if not prereqs:
                continue
            pairs.setdefault(target, [])
            for c in prereqs:
                if c not in pairs[target]:
                    pairs[target].append(c)
            # 只记首次出现行号（同一规则可能在多个板块重复列出）
            if target not in evidence:
                evidence[target] = i + 1
    return pairs, evidence


def build_page_index(pdf_path: Path):
    """用 PyMuPDF 提取 PDF 全文，返回 [(行文本, 页码 1-based), ...]。
    txt 由其他工具提取、行布局与 fitz 不一致，故不按下标映射，而用内容匹配定位页码。"""
    import pymupdf
    doc = pymupdf.open(pdf_path)
    out = []
    try:
        for pi, page in enumerate(doc):
            for ln in page.get_text("text").splitlines():
                out.append((ln, pi + 1))
    finally:
        doc.close()
    return out


def find_page(pdf_lines, content, start=0):
    """在 pdf_lines 中从 start 起找 content 首次出现的页码。
    先精确匹配（去首尾空白），失败降级用前 20 字符子串匹配。"""
    c = (content or "").strip()
    if not c:
        return None
    for i in range(start, len(pdf_lines)):
        if pdf_lines[i][0].strip() == c:
            return pdf_lines[i][1]
    sub = c[:20]
    for i in range(start, len(pdf_lines)):
        if sub and sub in pdf_lines[i][0]:
            return pdf_lines[i][1]
    return None


def process_file(txt_path: Path):
    cohort = txt_path.parent.name  # "2024" / "2025"
    rel = txt_path.relative_to(TEXT_DIR).as_posix()
    lines = txt_path.read_text(encoding="utf-8").splitlines()

    # PDF 原件（与 txt 同名），用于按内容定位页码
    pdf_path = TEXT_DIR.parent / cohort / (txt_path.stem + ".pdf")
    pdf_lines = build_page_index(pdf_path) if pdf_path.exists() else []

    courses = extract_courses(lines)
    pairs, evidence = extract_prereq_pairs(lines)

    records = []
    cov = {"total": 0, "has_prereq": 0, "explicit_none": 0, "unmentioned": 0}
    for c in courses:
        code = c["course_code"]
        cov["total"] += 1
        if code in pairs:
            status = "HAS_PREREQ"
            required = pairs[code]
            ev_state = "VERIFIED"
            cov["has_prereq"] += 1
            line_no = evidence.get(code)
            line_content = lines[line_no - 1] if line_no and 1 <= line_no <= len(lines) else ""
            page = find_page(pdf_lines, line_content) if pdf_lines else None
            ev = {"source_file": rel, "page": page, "line": line_no}
        else:
            # 未提及：不生成空数组，用 null + PENDING
            status = "UNMENTIONED"
            required = None
            ev_state = "PENDING"
            cov["unmentioned"] += 1
            ev = None
        records.append({
            "course_code": code,
            "course_name": c["course_name"],
            "prereq_status": status,
            "required_courses": required,
            "evidence_state": ev_state,
            "evidence": ev,
        })

    return {
        "cohort": cohort,
        "source_file": rel,
        "total_courses": cov["total"],
        "coverage": cov,
        "courses": records,
    }


def main():
    ap = argparse.ArgumentParser(description="提取课程目录与先修关系（英语学院样例）")
    ap.add_argument("--out", default=str(OUT_PATH), help="输出 JSON 路径")
    args = ap.parse_args()

    targets = [
        TEXT_DIR / "2024" / "07_英语学院本科培养方案.txt",
        TEXT_DIR / "2025" / "06_英语学院本科培养方案.txt",
    ]
    cohorts = {}
    for t in targets:
        if not t.exists():
            print(f"[WARN] 不存在: {t}", file=sys.stderr)
            continue
        res = process_file(t)
        cohorts[res["cohort"]] = res
        print(f"[OK] {res['cohort']}: {res['coverage']}")

    out = {
        "version": "sample-english-college-only",
        "note": "仅英语学院样例，验证提取口径；页码已从 PDF 原件定位；UNMENTIONED 不生成空数组。",
        "cohorts": cohorts,
    }
    out_path = Path(args.out)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(out_path)
    print(f"[DONE] 写入 {out_path}")


if __name__ == "__main__":
    main()

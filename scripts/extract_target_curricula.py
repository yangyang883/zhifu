"""提取目标学院（信息学院 2024 / 人工智能与数据科学学院 2025）及适用双学士项目的
课程目录、学分要求与先修状态，产出对齐 ImportBundle（data/curriculum-structured/schema.json）
的结构化数据。

`extract_course_prereq.py` 默认复用本脚本的分节解析结果生成信息学院 Phase 1 样例。
目标学院解析具有以下特点：
  1. 分节方式：教学计划表可能出现在「专业代码」行之前（如 2024 电子商务大类、
     2025 大数据专业大类），因此按「教学计划表」标题分节，再把每节映射到专业/方向。
  2. 课程表列：类别 / 课程代码 / 课程名称 / 学时 / 学分 / 开课学期 / 子组类别，
     分组标题常拆成两行（「学科基础」+「必修课」），且含「…合计」汇总行需跳过。
  3. 先修：目标学院培养方案全文未出现「需先修」表述，故不产出任何已声明先修规则，
     课程先修状态一律保持 UNMENTIONED/PENDING（不冒充「无先修」）。
  4. 学分要求：从「二、课程学分要求」抽取课程学分/最低总学分/实践学分与分类学分，
     作为结构化审核规则（rules）并逐条带官方页码证据；缺失项记为缺口，不推算。

证据页码限定在所属教学计划节的 PDF 行范围内，避免跨专业串码。
"""
import argparse
import json
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from extract_course_prereq import (  # noqa: E402
    build_page_index,
    clean_name,
    find_page,
    find_major_anchor_idx,
    sha256_file,
)

TEXT_DIR = REPO / "data" / "curriculum-source" / "text"
OUT_PATH = REPO / "data" / "curriculum_target.json"
GEN_OUT_PATH = REPO / "data" / "general_requirements.json"

SCHEMA_VERSION = 1
KIND = "official"

RX_CODE = re.compile(r"^\s*([A-Z]{2,}\d{3,4})\s*$")
RX_TERM = re.compile(r"^\s*\d+(?:\s*[-–−]\s*\d+|\s*,\s*\d+)*\s*$")
RX_MAJOR_CODE = re.compile(r"^\s*(?:依托)?专业代码\s*[：:]\s*(.+?)\s*$")
RX_MAJOR_NAME = re.compile(r"^\s*(?:依托)?专业名称\s*[：:]\s*(.+?)\s*$")
RX_PLAN_HEADING = re.compile(r"教学计划")
RX_YEAR = re.compile(r"(20\d{2})")
RX_CREDIT_TOTAL = re.compile(r"课程学分为\s*(\d+(?:\.\d+)?)\s*学分")
RX_MIN_TOTAL = re.compile(r"最低总学分为\s*(\d+(?:\.\d+)?)\s*学分")
RX_MIN_TOTAL_ALT = re.compile(r"总学分修满\s*(\d+(?:\.\d+)?)\s*学分")
RX_TOTAL_ACHIEVE = re.compile(r"总学分达到\s*(\d+(?:\.\d+)?)\s*分")
RX_COURSE_CREDITS_STMT = re.compile(r"课程学分为\s*(\d+(?:\.\d+)?)\s*学分")
RX_PRACTICE = re.compile(r"实践教学学分为\s*(\d+(?:\.\d+)?)\s*学分")
RX_CATEGORY_CREDIT = re.compile(r"^（\s*(\d+(?:\.\d+)?)\s*(?:学分)?\s*）$")

# 「课程类别」下可能先出现子模块再给学分，如「专业课程 / 学科基础课程 /（43 学分）」。
# 只识别这些官方口径的类别标题，避免把任意短标题误当成学分要求。
CATEGORY_TITLES = {
    "通识课程", "通修课程", "专业课程",
    "学科基础课程", "专业方向课程", "专业必修课程", "专业选修课程",
}

GROUP_TOKENS = {
    "学科基础", "专业方向", "专业必修", "专业选修", "必修课", "选修课", "基础",
    "通识", "核心通识", "选修通识", "数学", "经管法", "新生研讨课", "专业课程",
    "通识课程", "通修课程", "通修", "实践", "专业实践", "公共基础", "专业基础",
    "专业核心", "专业拓展", "专业任选", "限选课", "任选课",
}
TABLE_HEADER_WORDS = {
    "类别", "课程代码", "课程名称", "学时", "学分", "开课学期", "子组类别",
    "课程号", "课程属性", "开课学院", "备　注", "备注", "课程组", "子模块",
}

# 通识通修课程表的一级课程组。仅用于把「组名+子模块」拼接串切成两级，不新增原文没有的层级。
TOP_GROUPS = (
    "核心通识课程", "选修通识课程", "通修课程", "荣誉课程", "来华留学生公共基础课程",
)


def _norm_text(s: str) -> str:
    return re.sub(r"\s+", "", s)


def split_module_levels(module: str):
    """把模块拼接串按已知一级课程组名切分；无法匹配时整体作为一级返回，不推测。"""
    for top in TOP_GROUPS:
        if module.startswith(top) and len(module) > len(top):
            return [top, module[len(top):]]
    return [module]


def read_lines(path: Path):
    return path.read_text(encoding="utf-8").splitlines()


# ---------------------------------------------------------------- 分节

def split_major_blocks(lines):
    """按「（依托）专业代码：」行切分培养方案块，返回 [(codes, name, start, end)]。
    第一个代码行之前的内容并入首块（公共前缀）。"""
    markers = []
    for i, line in enumerate(lines):
        m = RX_MAJOR_CODE.match(line)
        if not m:
            continue
        raw = m.group(1).replace(" ", "")
        codes = [c for c in re.split(r"[、,，/／\-−–]", raw) if c]
        name = ""
        if i + 1 < len(lines):
            nm = RX_MAJOR_NAME.match(lines[i + 1])
            if nm:
                name = nm.group(1)
        markers.append((codes, name, i))
    if not markers:
        return [([], "", 0, len(lines))]
    blocks = []
    for k, (codes, name, idx) in enumerate(markers):
        start = 0 if k == 0 else idx
        end = markers[k + 1][2] if k + 1 < len(markers) else len(lines)
        blocks.append((codes, name, start, end))
    return blocks


def _is_toc_line(s: str) -> bool:
    return "···" in s or re.search(r"\.{4,}", s) is not None


def find_plan_sections(lines):
    """定位教学计划表分节。

    返回 [{anchor, title, specific}]；generic 标题（如「九、教学计划表（2024 年）」）
    若下一行是具体标题则并入，否则视为紧随其前专业的无名教学计划。
    """
    sections = []
    consumed = set()
    for i, raw in enumerate(lines):
        s = raw.strip()
        if i in consumed or not s or _is_toc_line(s) or len(s) > 45:
            continue
        if s.endswith("。") or re.search(r"学生|成绩|毕业要求|规定学习年限", s):
            continue
        if not RX_PLAN_HEADING.search(s):
            continue
        if not (RX_YEAR.search(s) or "教学计划" in s):
            continue
        title = s
        specific = bool(re.search(r"专业|项目|大类", s))
        if not specific:
            for j in range(i + 1, min(i + 12, len(lines))):
                t = lines[j].strip()
                if "教学计划" in t and re.search(r"专业|项目|大类", t):
                    title = t
                    specific = True
                    consumed.add(j)
                    break
        sections.append({"anchor": i, "title": title, "specific": specific})
    sections.sort(key=lambda x: x["anchor"])
    return sections


def classify_plan(title: str, cohort: str, prev_block):
    """把教学计划标题映射到 (codes, track, note)。无法映射返回 (None, None, 原因)。"""
    t = re.sub(r"\s+", "", title)
    year = RX_YEAR.search(t)
    year_note = None
    if year and year.group(1) != str(cohort):
        year_note = (
            f"原始标题标注为 {year.group(1)} 年；依据所在 {cohort} 版培养方案文档收录，"
            "按文档归属认定适用于该届"
        )

    codes, track, note = _classify_title(t, prev_block)
    if year_note:
        note = "；".join([year_note, note]) if note else year_note
    return codes, track, note


def _classify_title(t: str, prev_block):
    if "乔治梅森" in t:
        return ["080910T"], "中外合作办学项目（乔治梅森）", "该方向未收录于官方专业方向字典，暂按 PARTIAL 记录"
    if "来华留学生" in t:
        return ["110209W"], "来华留学生", "该方向未收录于官方专业方向字典，暂按 PARTIAL 记录"
    if "数字贸易实验班" in t:
        return ["080910T"], "数字贸易实验班", None
    if "智能科学与技术" in t:
        return ["080907T"], "none", None
    if "人工智能" in t:
        return ["080717T"], "none", None
    if "信息管理与信息系统" in t:
        return ["120102"], "none", None
    if "电子商务" in t and "大类" in t:
        return ["110209W", "120102"], "none", "电子商务大类共享教学计划，同时归属电子商务与信息管理与信息系统"
    if "电子商务" in t:
        return ["110209W"], "none", None
    if "大数据" in t and "大类" in t:
        return ["080910T", "120102"], "none", "大数据专业大类共享教学计划，同时归属数据科学与大数据技术、信息管理与信息系统"
    if "数据科学与大数据技术" in t:
        return ["080910T"], "none", None
    if prev_block and prev_block[0]:
        return prev_block[0], _track_of_block(prev_block), "该教学计划无独立标题，按前一专业块归属"
    return None, None, "教学计划标题无法映射到专业"


def _track_of_block(block):
    name = block[1] or ""
    if "数字贸易实验班" in name:
        return "数字贸易实验班"
    if "来华留学生" in name:
        return "来华留学生"
    return "none"


# ---------------------------------------------------------------- 课程表

def _first_int(value):
    """把 "2 − 4" / "1,2" / "3" 这类学期取值转为首个整数；无法解析返回 None。"""
    if value is None:
        return None
    m = re.search(r"\d+", str(value))
    return int(m.group()) if m else None


def _is_summary(s: str) -> bool:
    return "合计" in s or s.startswith("总学分") or s.startswith("小计")


def _is_group_token(s: str) -> bool:
    # 「必修课/选修课」是备注（子组类别）列取值，不是分组标题；含「学院」的是开课学院
    # 与备注列的拼接残片（如「英语学院必修课」）。
    if s in ("必修课", "选修课") or "学院" in s:
        return False
    if not s or len(s) > 12 or s in TABLE_HEADER_WORDS:
        return False
    if re.search(r"\d", s) or RX_CODE.match(s):
        return False
    if s in GROUP_TOKENS:
        return True
    # 单行分组标题（如「专业方向选修课」），且不是子组类别取值（如「数学与信息技术类」）
    return len(s) <= 10 and re.search(r"(必修课|选修课)$", s) is not None


def _clean_group_token(s: str):
    """清洗分组标题，拒绝 PDF 断行残片（「向）模块必修课」「块必修课」「础必修课」）。"""
    # 「数学」「英语」「体育」等两字分类是通修表的正式分组标题，需保留
    if len(s) < 3 and s not in GROUP_TOKENS:
        return None
    if re.search(r"\d", s) or re.search(r"[，,。；;：:]", s):
        return None
    if "（" in s or "）" in s:
        return None
    if s[0] in "块础修门向" and s not in GROUP_TOKENS:
        return None
    return s


ROW_ATTRIBUTES = {"必修课", "选修课", "必修", "选修"}


def iter_plan_rows(lines, start, end):
    """产出教学计划表的原始课程行。

    分组标题只在该行确有后续课程行时提交，且行尾「必修课/选修课」是子组类别列取值，
    需随行消费，不能累积成下一个分组的标题（否则出现「必修课必修课」这类拼接残片）。"""
    group = "未分类"
    pending = []
    i = start
    while i < end:
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        if s == "类别":
            pending = []
            i += 1
            continue
        if _is_summary(s):
            pending = []
            i += 1
            continue
        m = RX_CODE.match(s)
        if m:
            code = m.group(1)
            name = clean_name(lines[i + 1]) if i + 1 < end else ""
            if not name or RX_CODE.match(name) or name in TABLE_HEADER_WORDS:
                i += 1
                continue
            j = i + 2
            nums = []
            while j < end and lines[j].strip().isdigit():
                nums.append(int(lines[j].strip()))
                j += 1
            term_alt = None
            if j < end and RX_TERM.match(lines[j].strip()) and not lines[j].strip().isdigit():
                term_alt = lines[j].strip()
                j += 1
            attribute = None
            # 紧跟数字列（不跨空行）的 必修课/选修课 属于本行属性
            if j < end and lines[j].strip() in ROW_ATTRIBUTES:
                attribute = lines[j].strip()
                j += 1
            if pending:
                group = "".join(pending)
                pending = []
            yield {
                "course_code": code,
                "course_name": name,
                "nums": nums,
                "term_alt": term_alt,
                "course_group": group,
                "attribute": attribute,
                "source_line": i + 1,
            }
            i = max(j, i + 1)
            continue
        if _is_group_token(s):
            token = _clean_group_token(s)
            if token:
                if token in ("通识课程", "通修课程", "专业课程"):
                    # 教学计划节级分类，直接替换，不能与相邻标题拼接
                    pending = [token]
                else:
                    if len(pending) >= 2:
                        pending = pending[-1:]
                    pending.append(token)
        i += 1


def build_canonical_values(raw_rows):
    """用三值行（学时/学分/学期俱全）建立课程的数字列基准，用于消解两值行的列序歧义。"""
    canon = {}
    for r in raw_rows:
        nums = r["nums"]
        if r["term_alt"] is None and len(nums) >= 3:
            canon.setdefault(r["course_code"], (nums[-3], float(nums[-2]), nums[-1]))
    return canon


def map_category(group: str) -> str:
    g = group or ""
    if "通识" in g:
        return "通识课程"
    if re.search(r"数学|经管法|英语|外语|体育|政治|新生研讨|通修", g):
        return "通修课程"
    return "专业课程"


def resolve_plan_row(row, canon):
    """把原始数字列解析为 hours/credits/suggested_term；只认可证明的列序，不 guessing。

    两值行的可口径：首值 >=16 视为学时；次值 >=16 视为学时（学分|学时）；
    两值均 <16 时，优先用同文件三值行的基准判定，否则默认「开课学期|学分」
    （目标学院表格两种顺序都以学期列在前、学分列在后的写法为主，且学期 1-8 与学分 1-6
    在无基准时无法可靠区分，故在 gaps 中保留提示）。"""
    nums = row["nums"]
    term_alt = row["term_alt"]
    if term_alt is not None and len(nums) >= 2:
        return nums[-2], float(nums[-1]), _first_int(term_alt)
    if len(nums) >= 3:
        return nums[-3], float(nums[-2]), nums[-1]
    if len(nums) == 2:
        x, y = nums
        if x >= 16 and y < 16:
            return x, float(y), None
        if y >= 16:
            return y, float(x), None
        base = canon.get(row["course_code"])
        if base:
            _, c, t = base
            if x == c and y == t:
                return None, float(x), y
            if x == t and y == c:
                return None, float(y), x
            if y == c:
                return None, float(y), x
            if x == c:
                return None, float(x), y
        return None, float(y), x
    return None


def parse_plan_courses(lines, start, end, canon=None):
    """解析教学计划表课程行，返回课程列表（按出现顺序）。
    返回 [{course_code, course_name, hours, credits, suggested_term, course_group,
           attribute, source_line}]。"""
    canon = canon or {}
    courses = []
    for row in iter_plan_rows(lines, start, end):
        resolved = resolve_plan_row(row, canon)
        if resolved is None:
            continue
        hours, credits, term = resolved
        if credits is None or not (0 <= credits <= 25):
            continue
        courses.append({
            "course_code": row["course_code"],
            "course_name": row["course_name"],
            "hours": hours,
            "credits": credits,
            "suggested_term": _first_int(term),
            "course_group": row["course_group"],
            "attribute": row["attribute"],
            "source_line": row["source_line"],
        })
    return courses


# ---------------------------------------------------------------- 学分要求

def extract_credit_requirements(lines, start, end):
    """从培养方案块抽取学分要求。返回 (req, evidence_lines)。
    缺失项保持 None，不推算。"""
    req = {
        "course_credits": None,
        "min_total_credits": None,
        "practice_credits": None,
        "categories": [],  # [{name, credits, line}]
    }
    ev = {}
    limit = min(end, start + 1200)
    i = start
    while i < limit:
        s = lines[i].strip()
        if req["course_credits"] is None:
            m = RX_CREDIT_TOTAL.search(s)
            if m:
                req["course_credits"] = float(m.group(1))
                ev["course_credits"] = i + 1
        if req["min_total_credits"] is None:
            m = RX_MIN_TOTAL.search(s) or RX_MIN_TOTAL_ALT.search(s)
            if m:
                req["min_total_credits"] = float(m.group(1))
                ev["min_total_credits"] = i + 1
        if req["practice_credits"] is None:
            m = RX_PRACTICE.search(s)
            if m:
                req["practice_credits"] = float(m.group(1))
                ev["practice_credits"] = i + 1
        if s in CATEGORY_TITLES and i + 1 < limit:
            m = RX_CATEGORY_CREDIT.match(lines[i + 1].strip())
            if m:
                item = {"name": s, "credits": float(m.group(1)), "line": i + 1}
                if not any(x["name"] == item["name"] and x["credits"] == item["credits"]
                           for x in req["categories"]):
                    req["categories"].append(item)
        i += 1
    return req, ev


# ---------------------------------------------------------------- 证据

def _find_idx(pdf_lines, text, start=0, end=None):
    """返回 PDF 行索引（不是页码），用于确定分节的 PDF 范围。"""
    c = (text or "").strip()
    if not c:
        return None
    end = len(pdf_lines) if end is None else min(end, len(pdf_lines))
    for i in range(max(0, start), end):
        if pdf_lines[i][0].strip() == c:
            return i
    sub = c[:20]
    for i in range(max(0, start), end):
        if sub and sub in pdf_lines[i][0]:
            return i
    return None


def make_evidence(pdf_lines, pdf_file, txt_rel, line_no, excerpt, pdf_start, pdf_end):
    page = find_page(pdf_lines, excerpt, pdf_start, pdf_end) if pdf_lines else None
    verification = "verified" if page else "pending"
    return {
        "file": pdf_file,
        "page": page,
        "excerpt": (excerpt or "").strip() or "（原文未取得）",
        "extraction": "extracted",
        "verification": verification,
    }


def _page_or_none(ev):
    return ev["page"] if ev and ev.get("page") else None


# ---------------------------------------------------------------- 主流程

def process_file(txt_path: Path, dictionary, apply_filter=None, extra_gaps=None):
    cohort = txt_path.parent.name
    rel = txt_path.relative_to(TEXT_DIR).as_posix()
    pdf_rel = rel.replace("text/", "", 1)[:-4] + ".pdf"
    pdf_path = TEXT_DIR.parent / pdf_rel
    lines = read_lines(txt_path)
    pdf_lines = build_page_index(pdf_path) if pdf_path.exists() else []

    pages = 0
    if pdf_path.exists():
        try:
            import pymupdf
            with pymupdf.open(pdf_path) as d:
                pages = d.page_count
        except Exception:
            pages = 0

    source = {
        "file": pdf_rel,
        "sha256": sha256_file(pdf_path) if pdf_path.exists() else "0" * 64,
        "pages": pages,
    }
    if not pdf_path.exists():
        source = None

    blocks = split_major_blocks(lines)
    sections = find_plan_sections(lines)

    # 分节的 PDF 范围：优先用具体标题定位，否则用首个课程代码行定位
    prev_pdf_end = 0
    for sec in sections:
        idx = _find_idx(pdf_lines, sec["title"], prev_pdf_end) if pdf_lines else None
        if idx is None:
            # 退化为该节内首个课程代码行
            for k in range(sec["anchor"] + 1, len(lines)):
                if RX_CODE.match(lines[k].strip()):
                    idx = _find_idx(pdf_lines, lines[k].strip(), prev_pdf_end)
                    break
        sec["pdf_start"] = idx if idx is not None else prev_pdf_end
        prev_pdf_end = sec["pdf_start"] + 1
    for k, sec in enumerate(sections):
        sec["pdf_end"] = sections[k + 1]["pdf_start"] if k + 1 < len(sections) else len(pdf_lines)
    for k, sec in enumerate(sections):
        nxt = sections[k + 1]["anchor"] if k + 1 < len(sections) else len(lines)
        sec["end"] = nxt

    curricula = []
    covered_codes = set()
    attributed = set()
    processed_ranges = []

    # 大类共享教学计划（如 2024 电子商务大类、2025 大数据专业大类）可能排在专业代码行之前，
    # 需按标题中的归属专业跨块挂接，而不是按专业代码块位置切分。
    shared_sections = []
    for sec in sections:
        ccodes, strack, note = classify_plan(sec["title"], cohort, None)
        if ccodes and len(ccodes) > 1:
            shared_sections.append((sec, ccodes, note))

    for b_idx, (codes, name, b_start, b_end) in enumerate(blocks):
        if not codes:
            continue
        primary = codes[0]
        if apply_filter and not any(c in apply_filter for c in codes):
            continue
        processed_ranges.append((b_start, b_end))
        track = _track_of_block((codes, name, b_start, b_end))
        if len(codes) > 1:
            track = "none"
            major_code = "+".join(codes)
        else:
            major_code = primary
        curriculum_id = f"uibe-{cohort}-{major_code}-{track}"

        req, req_ev = extract_credit_requirements(lines, b_start, b_end)

        # 归属到本块的教学计划节
        own_sections = []
        for sec in sections:
            if sec["anchor"] < b_start or sec["anchor"] >= b_end:
                continue
            ccodes, strack, note = classify_plan(sec["title"], cohort, (codes, name, b_start, b_end))
            if ccodes and primary in ccodes and (len(codes) > 1 or track == strack):
                own_sections.append((sec, note))
                attributed.add(id(sec))
        own_anchors = {id(s) for s, _ in own_sections}
        for sec, ccodes, note in shared_sections:
            if id(sec) in own_anchors or primary not in ccodes or track != "none" or len(codes) > 1:
                continue
            own_sections.append((sec, note))
            attributed.add(id(sec))
        own_sections.sort(key=lambda x: x[0]["anchor"])

        gaps = list(extra_gaps or [])
        courses = []
        # 先用同块全部教学计划节的三值行建立数字列基准，再解析两值行，避免列序错位
        raw_rows = []
        for sec, note in own_sections:
            if note:
                gaps.append(f"教学计划《{sec['title']}》：{note}")
            if "2022" in sec["title"]:
                ev2022 = make_evidence(
                    pdf_lines, pdf_rel, rel, sec["anchor"] + 1, lines[sec["anchor"]],
                    sec["pdf_start"], sec["pdf_end"],
                )
                where = f"PDF p.{ev2022['page']}" if ev2022["page"] else "PDF 页码未能定位"
                gaps.append(
                    f"2024 级适用教学计划《{sec['title']}》为 2022 版，见 {where}；"
                    "依据 2024 版培养方案文档收录，按文档归属认定适用于 2024 级"
                )
            for r in iter_plan_rows(lines, sec["anchor"] + 1, min(sec["end"], b_end)):
                raw_rows.append((r, sec))
        canon = build_canonical_values([r for r, _ in raw_rows])
        best = {}
        for r, sec in raw_rows:
            resolved = resolve_plan_row(r, canon)
            if resolved is None:
                continue
            hours, credits, term = resolved
            if credits is None or not (0 <= credits <= 25):
                continue
            score = sum(v is not None for v in (hours, credits, term))
            prev = best.get(r["course_code"])
            # 同一课程在多张表重复出现时保留字段最完整的记录，而不是盲目取首现
            if prev is None or score > prev["score"]:
                best[r["course_code"]] = {
                    "score": score, "row": r, "sec": sec, "parsed": (hours, credits, term),
                }
        for code_, item in best.items():
            c, sec, (hours, credits, term) = item["row"], item["sec"], item["parsed"]
            ev = make_evidence(
                pdf_lines, pdf_rel, rel, c["source_line"],
                lines[c["source_line"] - 1] if 1 <= c["source_line"] <= len(lines) else c["course_code"],
                sec["pdf_start"], sec["pdf_end"],
            )
            if ev["page"] is None:
                gaps.append(f"课程 {c['course_code']} 未能在 PDF 定位页码，已跳过并入缺口")
                continue
            courses.append({
                "code": c["course_code"],
                "name": c["course_name"],
                "credits": credits,
                "category": map_category(c["course_group"]),
                "suggested_term": _first_int(term),
                "evidence": ev,
            })

        if not courses:
            gaps.append("未解析到课程目录（该专业块无适用教学计划表），覆盖状态保持 PARTIAL")
        else:
            sum_credits = sum((c["credits"] or 0) for c in courses)
            if req["course_credits"] and sum_credits + 0.01 < req["course_credits"]:
                gaps.append(
                    f"教学计划表课程学分合计 {sum_credits:g} 低于培养方案课程学分要求 "
                    f"{req['course_credits']:g}，差额可能来自未列出的通识通修课程或合并单元格课程行，未补齐"
                )
            zero = [c["code"] for c in courses if not c["credits"]]
            if zero:
                gaps.append("以下课程原始学分为 0（含「N 学分实验」备注），未推算补全：" + "、".join(zero[:8]))
            no_term = [c["code"] for c in courses if c["suggested_term"] is None]
            if no_term:
                gaps.append("以下课程原始教学计划表未列开课学期，suggested_term 置 null 未推测："
                            + "、".join(no_term[:8]))

        # 结构化学分要求规则
        rules = []
        block_pdf_start = find_major_anchor_idx(pdf_lines, primary, 0) if pdf_lines else None
        b_pdf_start = block_pdf_start if block_pdf_start is not None else 0
        b_pdf_end = sections[-1]["pdf_end"] if sections else len(pdf_lines)
        for key, label in (
            ("course_credits", "课程学分要求"),
            ("min_total_credits", "毕业最低总学分要求（含课程学分与实践教学学分）"),
            ("practice_credits", "实践教学学分要求"),
        ):
            val = req.get(key)
            if val is None:
                continue
            ln = req_ev.get(key)
            excerpt = lines[ln - 1] if ln and 1 <= ln <= len(lines) else ""
            ev = make_evidence(pdf_lines, pdf_rel, rel, ln or 1, excerpt, b_pdf_start, b_pdf_end)
            if ev["page"] is None:
                ev["verification"] = "pending"
            rules.append({
                "rule_id": f"grad-{key}-{cohort}-{major_code}-{track}".replace("+", "-"),
                "description": f"{label}：{val:g} 学分",
                "evidence": ev,
            })
        for cat in req["categories"]:
            excerpt = lines[cat["line"] - 1] if 1 <= cat["line"] <= len(lines) else cat["name"]
            ev = make_evidence(pdf_lines, pdf_rel, rel, cat["line"], excerpt, b_pdf_start, b_pdf_end)
            if ev["page"] is None:
                ev["verification"] = "pending"
            rules.append({
                "rule_id": f"cat-{cat['name']}-{cohort}-{major_code}-{track}".replace("+", "-"),
                "description": f"{cat['name']}学分要求：{cat['credits']:g} 学分",
                "evidence": ev,
            })

        for key, label in (
            ("course_credits", "课程学分"),
            ("min_total_credits", "毕业最低总学分"),
            ("practice_credits", "实践教学学分"),
        ):
            if req.get(key) is None:
                if key == "min_total_credits":
                    hint = None
                    for k2 in range(b_start, b_end):
                        m2 = RX_TOTAL_ACHIEVE.search(lines[k2]) or RX_COURSE_CREDITS_STMT.search(lines[k2])
                        if m2:
                            hint = (k2 + 1, lines[k2].strip(), m2.group(0))
                            break
                    if hint:
                        ev2 = make_evidence(pdf_lines, pdf_rel, rel, hint[0], hint[1],
                                            b_pdf_start, b_pdf_end)
                        page = f"PDF p.{ev2['page']}" if ev2["page"] else "页码未定位"
                        gaps.append(
                            f"培养方案未找到「毕业最低总学分」直接表述；原文仅见「{hint[2]}」"
                            f"（{page}），为避免把条件句/单学位路径数值当成要求，该项保持 PENDING"
                        )
                    else:
                        gaps.append("培养方案未找到「毕业最低总学分」表述，该项保持 PENDING，未推算")
                else:
                    gaps.append(f"培养方案未找到「{label}」表述，该项保持 PENDING，未推算")
        if not req["categories"]:
            gaps.append("未找到分类学分要求表（通识/通修/专业课程），分类审核规则为 PENDING")
        names = {cat["name"] for cat in req["categories"]}
        if "专业课程" not in names and ({"学科基础课程", "专业方向课程"} & names):
            gaps.append("「专业课程」总学分原文未单列，仅给出学科基础/专业方向子模块学分；"
                        "未做合并推算，需回原文核对")

        gaps.append("目标学院培养方案全文未出现「需先修」表述，先修关系为 UNMENTIONED/PENDING，未声明无先修")
        if any(c["credits"] is None for c in courses):
            gaps.append("存在学分缺失课程，未参与学分合计")

        curricula.append({
            "key": {
                "cohort": int(cohort),
                "major_code": major_code,
                "program_track": track,
                "curriculum_id": curriculum_id,
                "curriculum_version": "1",
            },
            "major_name": name or primary,
            "track_name": None if track == "none" else track,
            "evidence": make_evidence(
                pdf_lines, pdf_rel, rel, b_start + 1,
                lines[b_start] if b_start < len(lines) else name,
                0, len(pdf_lines),
            ),
            "coverage": "PARTIAL",
            "courses": courses,
            "rules": rules,
            "prerequisites": [],
            "gaps": gaps,
            # 审核用扩展（不写入 ImportBundle 正式文件）
            "_audit": {
                "course_credits": req["course_credits"],
                "min_total_credits": req["min_total_credits"],
                "practice_credits": req["practice_credits"],
                "categories": req["categories"],
            },
        })
        covered_codes.add(major_code)

    leftover = [
        s for s in sections
        if id(s) not in attributed
        and any(a <= s["anchor"] < b for a, b in processed_ranges)
    ]

    # specific=True 且 classify_plan 能返回 codes/track 的独立 section
    # （如 2025 乔治梅森中外合作办学项目）——用最近前面的同 major_code block
    # 复用学分要求和 evidence，独立成 curriculum 条目。
    orphan_entries = []
    for sec in leftover:
        ccodes, strack, note = classify_plan(sec["title"], cohort, None)
        if not ccodes or strack is None or not sec.get("specific"):
            continue
        primary = ccodes[0]
        ref_block = None
        for b_codes, b_name, b_start, b_end in blocks:
            if b_codes and primary in b_codes and b_start <= sec["anchor"]:
                ref_block = (b_codes, b_name, b_start, b_end)
        orphan_entries.append((sec, primary, strack, note, ref_block))

    for sec, primary, track, note, ref_block in orphan_entries:
        curriculum_id = f"uibe-{cohort}-{primary}-{track}"
        gaps = []
        if note:
            gaps.append(note)
        if ref_block is None:
            gaps.append(
                f"该教学计划无对应专业代码块，学分要求与培养目标无法定位，"
                "复用同 major_code 最近前面的培养方案条目作为语义参考"
            )
            req = {"course_credits": None, "min_total_credits": None, "practice_credits": None, "categories": []}
            req_ev = {}
            b_start = sec["anchor"]
            b_end = sec.get("end", len(lines))
            name = primary
        else:
            b_codes, name, b_start, b_end = ref_block
            req, req_ev = extract_credit_requirements(lines, b_start, b_end)

        raw_rows = []
        for r in iter_plan_rows(lines, sec["anchor"] + 1, sec.get("end", len(lines))):
            raw_rows.append((r, sec))
        canon = build_canonical_values([r for r, _ in raw_rows])
        best = {}
        for r, s in raw_rows:
            resolved = resolve_plan_row(r, canon)
            if resolved is None:
                continue
            hours, credits, term = resolved
            if credits is None or not (0 <= credits <= 25):
                continue
            score = sum(v is not None for v in (hours, credits, term))
            prev = best.get(r["course_code"])
            if prev is None or score > prev["score"]:
                best[r["course_code"]] = {"score": score, "row": r, "sec": s, "parsed": (hours, credits, term)}
        courses = []
        for code_, item in best.items():
            c, s, (hours, credits, term) = item["row"], item["sec"], item["parsed"]
            ev = make_evidence(
                pdf_lines, pdf_rel, rel, c["source_line"],
                lines[c["source_line"] - 1] if 1 <= c["source_line"] <= len(lines) else c["course_code"],
                s.get("pdf_start", 0), s.get("pdf_end", len(pdf_lines)),
            )
            if ev["page"] is None:
                gaps.append(f"课程 {c['course_code']} 未能在 PDF 定位页码，已跳过并入缺口")
                continue
            courses.append({
                "code": c["course_code"],
                "name": c["course_name"],
                "credits": credits,
                "category": map_category(c["course_group"]),
                "suggested_term": _first_int(term),
                "evidence": ev,
            })
        if not courses:
            gaps.append("未解析到课程目录（该独立教学计划节无有效课程行）")
        else:
            sum_credits = sum((c["credits"] or 0) for c in courses)
            if req["course_credits"] and sum_credits + 0.01 < req["course_credits"]:
                gaps.append(
                    f"教学计划表课程学分合计 {sum_credits:g} 低于同 major_code 主培养方案的课程学分要求 "
                    f"{req['course_credits']:g}，差额含共享通修/通识课程，未补齐"
                )
        gaps.append("目标学院培养方案全文未出现「需先修」表述，先修关系为 UNMENTIONED/PENDING，未声明无先修")

        b_pdf_start = ref_block[2] if ref_block else sec.get("pdf_start", 0)
        b_pdf_end = ref_block[3] if ref_block else sec.get("pdf_end", len(pdf_lines))
        # orphan curriculum 级 evidence 先求出来，后面 rule evidence page=None 时 fallback 用
        cur_ev = make_evidence(
            pdf_lines, pdf_rel, rel, sec["anchor"] + 1,
            sec["title"],
            sec.get("pdf_start", 0) or 0,
            sec.get("pdf_end", len(pdf_lines)) or len(pdf_lines),
        )
        fallback_page = cur_ev.get("page") or (courses[0]["evidence"]["page"] if courses else None)
        rules = []
        for key, label in (
            ("course_credits", "课程学分要求"),
            ("min_total_credits", "毕业最低总学分要求（含课程学分与实践教学学分）"),
            ("practice_credits", "实践教学学分要求"),
        ):
            val = req.get(key)
            if val is None:
                continue
            ln = req_ev.get(key)
            excerpt = lines[ln - 1] if ln and 1 <= ln <= len(lines) else ""
            ev = make_evidence(pdf_lines, pdf_rel, rel, ln or 1, excerpt, b_pdf_start, b_pdf_end)
            if ev["page"] is None and fallback_page:
                ev["page"] = fallback_page
                ev["verification"] = "pending"
            rules.append({
                "rule_id": f"grad-{key}-{cohort}-{primary}-{track}".replace("+", "-"),
                "description": f"{label}：{val:g} 学分",
                "evidence": ev,
            })
        for cat in req["categories"]:
            excerpt = lines[cat["line"] - 1] if 1 <= cat["line"] <= len(lines) else cat["name"]
            ev = make_evidence(pdf_lines, pdf_rel, rel, cat["line"], excerpt, b_pdf_start, b_pdf_end)
            if ev["page"] is None and fallback_page:
                ev["page"] = fallback_page
                ev["verification"] = "pending"
            rules.append({
                "rule_id": f"cat-{cat['name']}-{cohort}-{primary}-{track}".replace("+", "-"),
                "description": f"{cat['name']}学分要求：{cat['credits']:g} 学分",
                "evidence": ev,
            })

        curricula.append({
            "key": {
                "cohort": int(cohort), "major_code": primary, "program_track": track,
                "curriculum_id": curriculum_id, "curriculum_version": "1",
            },
            "major_name": name,
            "track_name": track if track != "none" else None,
            "evidence": cur_ev,
            "coverage": "PARTIAL",
            "courses": courses, "rules": rules, "prerequisites": [], "gaps": gaps,
            "_audit": {
                "course_credits": req["course_credits"],
                "min_total_credits": req["min_total_credits"],
                "practice_credits": req["practice_credits"],
                "categories": req["categories"],
            },
        })

    leftover_generic = [
        s for s in leftover
        if not (any(id(e[0]) == id(s) for e in orphan_entries) and s.get("specific"))
    ]
    if leftover_generic and curricula:
        curricula[0]["gaps"].append(
            "以下教学计划节未归属到任何专业方向（通用标题或无法映射）："
            + "；".join(s["title"] for s in leftover_generic)
        )

    return source, curricula


def parse_flat_catalog(lines, start, end):
    """解析通识/通修课程表（课程号 / 课程名称 / 必修|选修 / 学时 / 学分 / 开课学期 / 开课学院）。

    课程组与子模块列在 PDF 中被拆成多行字符碎片，且同一模块跨页时表头会重复出现。
    这里按「表头结束 → 首个课程号」之间的碎片顺序原样拼接成模块路径，还原官方层级；
    只有拼接串以已知一级课程组名开头时才切成两级，其余保持一级，不推测原文没有的层级。
    """
    courses = []
    seen = set()
    category = "未分类"
    module = "未分类"
    pending = []
    in_header = False
    collecting = False
    i = start
    while i < end:
        s = lines[i].strip()
        norm = _norm_text(s)
        # 2024 版 PDF 把「课程组 子模块」压在同一行，2025 版分行，两种都要识别
        if norm in ("课程组", "学科门类") or norm.startswith("课程组"):
            in_header = True
            collecting = False
            pending = []
            i += 1
            continue
        if in_header:
            if norm == "开课学院":
                in_header = False
                collecting = True
            i += 1
            continue
        if collecting:
            if not RX_CODE.match(s):
                if (s and not s.isdigit() and len(s) <= 12
                        and "教学计划" not in s and s not in TABLE_HEADER_WORDS):
                    pending.append(s)
                i += 1
                continue
            if pending:
                module = "".join(pending)
            pending = []
            collecting = False
        # 按教学计划节标题划分通识/通修/来华留学生公共基础/荣誉课程
        if s == "荣誉课程":
            category = "荣誉课程"
            i += 1
            continue
        if "教学计划" in s and len(s) <= 30 and not RX_CODE.match(s):
            if "通识" in s:
                category = "通识课程"
            elif "通修" in s:
                category = "通修课程"
            elif "来华留学生" in s:
                category = "来华留学生公共基础课程"
            elif category != "荣誉课程":
                # 「1 教学计划（2024）」是荣誉课程节标题的断行残片，保持荣誉课程分类
                category = "其他课程"
            i += 1
            continue
        m = RX_CODE.match(s)
        if not m:
            i += 1
            continue
        code = m.group(1)
        j = i + 1
        name_parts = []
        while j < end:
            t = lines[j].strip()
            if not t:
                j += 1
                continue
            if t in ("必修", "选修"):
                break
            if RX_CODE.match(t) or t in TABLE_HEADER_WORDS or len(name_parts) >= 4:
                break
            name_parts.append(t)
            j += 1
        if not name_parts or j >= end or lines[j].strip() not in ("必修", "选修"):
            i += 1
            continue
        attribute = lines[j].strip()
        j += 1
        nums = []
        while j < end and lines[j].strip().isdigit():
            nums.append(int(lines[j].strip()))
            j += 1
        if len(nums) < 3 or not (0 <= nums[1] <= 20):
            i += 1
            continue
        if code not in seen:
            seen.add(code)
            courses.append({
                "code": code,
                "name": clean_name("".join(name_parts)),
                "attribute": attribute,
                "category": category,
                "hours": nums[0],
                "credits": float(nums[1]),
                "suggested_term": nums[2],
                "group": module,
                "module_levels": split_module_levels(module),
                "source_line": i + 1,
            })
        i = max(j, i + 1)
    return courses


def build_general(cohort: str, txt_path: Path, out_rel: str):
    rel = txt_path.relative_to(TEXT_DIR).as_posix()
    pdf_rel = rel.replace("text/", "", 1)[:-4] + ".pdf"
    pdf_path = TEXT_DIR.parent / pdf_rel
    lines = read_lines(txt_path)
    pdf_lines = build_page_index(pdf_path) if pdf_path.exists() else []
    pages = 0
    if pdf_path.exists():
        try:
            import pymupdf
            with pymupdf.open(pdf_path) as d:
                pages = d.page_count
        except Exception:
            pages = 0

    courses = parse_flat_catalog(lines, 0, len(lines))
    for c in courses:
        ev = make_evidence(pdf_lines, pdf_rel, rel, c["source_line"],
                           lines[c["source_line"] - 1], 0, len(pdf_lines))
        c["evidence"] = ev
    gaps = []
    if not courses:
        gaps.append("未解析到通识/通修课程行")
    else:
        gaps.append("课程组与子模块按 PDF 列内碎片顺序原样拼接为 group；只有拼接串以已知一级课程组名"
                    "开头时才切分 module_levels 两级，其余保持一级，未推测原文没有的层级")
        if any(c["group"] == "未分类" for c in courses):
            gaps.append("部分课程行未能定位所属模块，group 记为「未分类」，需回原文核对")
    gaps.append("非专业培养要求以各专业培养方案「课程学分要求」表的通识/通修学分为准，本文件仅提供课程清单")
    return {
        "cohort": int(cohort),
        "source": {
            "file": pdf_rel,
            "sha256": sha256_file(pdf_path) if pdf_path.exists() else "0" * 64,
            "pages": pages,
        },
        "courses": courses,
        "gaps": gaps,
    }


def main():
    ap = argparse.ArgumentParser(description="提取目标学院课程目录与学分要求")
    ap.add_argument("--out", default=str(OUT_PATH))
    ap.add_argument("--general-out", default=str(GEN_OUT_PATH))
    args = ap.parse_args()

    targets = [
        TEXT_DIR / "2024" / "09_信息学院本科培养方案.txt",
        TEXT_DIR / "2025" / "09_人工智能与数据科学学院本科培养方案.txt",
    ]
    sources = []
    curricula = []
    for t in targets:
        if not t.exists():
            print(f"[WARN] missing: {t}", file=sys.stderr)
            continue
        src, curs = process_file(t, {})
        if src:
            sources.append(src)
        curricula.extend(curs)
        print(f"[OK] {t.name}: {len(curs)} curricula, courses={sum(len(c['courses']) for c in curs)}, "
              f"rules={sum(len(c['rules']) for c in curs)}")

    # 适用双学士项目：依托专业含 080910T（数据科学与大数据技术）
    double_targets = [
        TEXT_DIR / "2024" / "19_双学士学位项目教学计划.txt",
        TEXT_DIR / "2025" / "20_双学士学位项目培养方案.txt",
    ]
    for t in double_targets:
        if not t.exists():
            continue
        src, curs = process_file(
            t, {}, apply_filter={"080910T"},
            extra_gaps=["双学士项目为跨学院联合培养，仅提取与数据科学与大数据技术相关的教学内容"],
        )
        if src:
            sources.append(src)
        curricula.extend(curs)
        print(f"[OK] {t.name}: {len(curs)} curricula, courses={sum(len(c['courses']) for c in curs)}")

    out = {
        "schema_version": SCHEMA_VERSION,
        "kind": KIND,
        "sources": sources,
        "curricula": curricula,
    }
    out_path = Path(args.out)
    audit = [{"key": c["key"], "audit": c.pop("_audit")} for c in curricula]
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(out_path)

    audit_path = out_path.with_name(out_path.stem + ".audit.json")
    audit_doc = {
        "schema_version": SCHEMA_VERSION,
        "kind": "official-supplement",
        "note": "审核用数值扩展，不属于 ImportBundle；课程目录与规则见 curriculum_target.json",
        "curricula": audit,
    }
    audit_path.write_text(json.dumps(audit_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    general = []
    for cohort, fname in (
        ("2024", "02_通识通修部分培养方案.txt"),
        ("2025", "01_通识通修部分培养方案.txt"),
    ):
        p = TEXT_DIR / cohort / fname
        if not p.exists():
            print(f"[WARN] missing general file: {p}", file=sys.stderr)
            continue
        g = build_general(cohort, p, None)
        general.append(g)
        print(f"[OK] general {cohort}: courses={len(g['courses'])}, source={g['source']['file']}")

    gen_out = {
        "schema_version": SCHEMA_VERSION,
        "kind": "official-supplement",
        "note": "通识通修课程清单与要求补充件，不属于 ImportBundle；各专业通识/通修学分要求见 curriculum_target.json 的 rules",
        "cohorts": general,
    }
    gen_path = Path(args.general_out)
    tmp = gen_path.with_suffix(gen_path.suffix + ".tmp")
    tmp.write_text(json.dumps(gen_out, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(gen_path)
    print(f"[DONE] wrote {gen_path}")

    print(f"[DONE] wrote {out_path}  curricula={len(curricula)}  courses={sum(len(c['courses']) for c in curricula)}")
    print(f"[DONE] wrote {audit_path}")


if __name__ == "__main__":
    main()

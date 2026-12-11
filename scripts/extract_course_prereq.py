"""提取培养方案文本中的课程目录与先修关系（样例验证版，Phase 1 修复）。

默认提取信息学院（2024）及人工智能与数据科学学院（2025）样例，复用目标学院
教学计划分节解析器，产出对齐 contracts-v3.0-rc3 候选 schema 的 ImportBundle
结构样例。信息学院原文未提及先修，所有课程保持 UNMENTIONED/PENDING。
使用 --college english 可重新生成旧英语学院历史回归样例；不代表全量交付。

Phase 1 修复项（对照组员4 验收 P0/P1）：
  P0-1  先修跨行截断：句子拼接至句号「。」再正则抽取，分隔符兼容「和」「、」
        （修复 ENG186 漏抽次行 ENG185 却仍标 VERIFIED 的缺陷）。
  P0-2  课程记录补全：credits / hours / suggested_term / course_group /
        course_note / is_simulated，不再只输出 code+name。
  P0-3  完整 CurriculumKey：在 curriculum 外层统一提供 cohort / major_code /
        program_track / curriculum_id / curriculum_version，按专业块拆分。
  P0-4  证据对齐：区分 PDF 原件路径 + 页码 + 原文摘录 excerpt 与 TXT 路径 + 行号，
        通过 source_id 与原始资料关联；不再只留 TXT 路径。
  P1-5  先修规则补 rule_id；实现 EXPLICIT_NONE（明确无先修 -> [] + VERIFIED）识别。
  P1-6  区分「课程目录已核实」(catalog_evidence_state) 与「先修关系待核实」
        (prereq_evidence_state) 两层 evidence_state；课程目录条目带 catalog_evidence。
  P1-7  无学时列表（如实验课程列表）的 学期|学分 两值行不再被误当作 学时|学分，
        hours 置 null 而不是用学期冒充学时。
  P1-8  分组标题拒绝 PDF 断行残片（备注/括号片段/带数字短行），且要求其后紧跟课程行。
  P1-9  课程记录回填 curriculum_id/curriculum_version，先修规则补 curriculum 完整键；
        EXPLICIT_NONE 也落成规则（空数组 + VERIFIED），避免消费方误判为 UNMENTIONED。

字段来源（逐项可追溯，避免凭空定义）：
  - course_code   : 整行只有 字母+数字（PDF 表格提取后"列变行"的代码列）
  - course_name   : 代码行下一行，清理末尾串台的先修段序号数字
  - credits/hours : 收集 name 后连续裸整数，取末尾 3 个为 hours/credits/term，
                    前置多余裸整数（PDF 泄漏的序号列）丢弃；带短横学期单独识别
  - course_group  : 课程表内最近的分组标题短行（如「学科基础」「专业方向必修」）
  - 先修关系       : "修读X《名》需先修Y《名》[和Z《名》]" 句式，跨行拼接至句号后抓代码
  - 页码          : 从同名 PDF 原件用 PyMuPDF 提取全文，按内容匹配定位首次出现页码，
                    搜索范围限定在当前专业块（专业代码锚点划分），避免跨专业串码

注意：curriculum_id=uibe-{cohort}-{major}-{track}、curriculum_version="1" 已获组员3 确认
      （内部数据版本，非学校官方版本号；正式激活后数据变更应建新版本，不静默覆盖）。
      schema_version 对准 contracts-v3.0-rc3 候选，冻结 SHA 待组员3 统一通知。
依赖：PyMuPDF（import pymupdf），需加入 requirements.txt。
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TEXT_DIR = REPO / "data" / "curriculum-source" / "text"
DICT_PATH = REPO / "data" / "curriculum_dictionary.json"
OUT_PATH = REPO / "data" / "course_prereq.sample.json"
ENGLISH_OUT_PATH = REPO / "data" / "course_prereq.english.sample.json"

# 课程代码锚点：整行只有 字母+数字（如 ENG183）
RX_CODE_LINE = re.compile(r"^\s*([A-Z]{2,}\d{3})\s*$")
# 先修句式：修读X《名》需先修 ... （先修课可能多个，用「和」「、」连接）
RX_PREREQ = re.compile(r"修读\s*([A-Z]{2,}\d{3})\s*《[^》]*》\s*需先修\s*(.+?)(?:。|$)")
RX_CODE_INLINE = re.compile(r"[A-Z]{2,}\d{3}")
# 明确无先修表述（当前语料未出现，留作识别路径）
RX_NONE = re.compile(
    r"([A-Z]{2,}\d{3})\s*《[^》]*》[^。\n]*?(?:无先修|没有先修|不需先修|先修课程[：:\s]*无|无前置)"
)
# 课程名末尾串台的数字（先修段序号漏到了名称行尾）
RX_TAIL_NUM = re.compile(r"\s*\d+\s*$")
# 专业代码 / 名称行
RX_MAJOR_CODE = re.compile(r"^\s*专业代码\s*[：:]\s*([0-9A-Za-z]+)\s*$")
RX_MAJOR_NAME = re.compile(r"^\s*专业名称\s*[：:]\s*(.+?)\s*$")
# 课程表表头关键词（用于识别分组标题时排除）
TABLE_HEADERS = {
    "课程代码", "课程名称", "学时", "学分", "学期", "开课学期", "备注",
    "课程分类", "课程性质", "课程类别", "课程组", "课程子模块",
}
# 学期可能带短横或逗号（PDF 提取形态如 "3–4"、"2 − 3"、"1,2"）
RX_TERM = re.compile(r"^\s*\d+(?:\s*[-–−]\s*\d+|\s*,\s*\d+)*\s*$")
# 裸页码 / 行号（PDF 提取串台，如 "354"），用于识别课程表边界
RX_PAGE_NUM = re.compile(r"^\s*\d{1,4}\s*$")
# 课程表「备注」列的已知取值；仅这些才捕获为 course_note，避免吃掉分组标题
NOTE_TOKENS = {"必修课", "选修课"}
# 先修句跨行拼接时，遇到即停的课程表边界关键词
PREREQ_BOUNDARY_HEADERS = TABLE_HEADERS | {
    "类别", "子组类别", "课程分类", "课程组", "课程子模块",
    "开课学院", "课程号", "课程名",
}

SCHEMA_VERSION = "contracts-v3.0-rc3-candidate"
PROVISIONAL_VERSION = "1"  # curriculum_version，已获组员3 确认（内部数据版本）


def clean_name(raw: str) -> str:
    name = raw.strip()
    name = RX_TAIL_NUM.sub("", name)
    return name.strip()


def load_dictionary():
    """读取 curriculum_dictionary.json，返回 {cohort: {major_code: {label, tracks}}}。
    文件不存在时返回空 dict（脚本降级为不回填 label/tracks）。"""
    if not DICT_PATH.exists():
        return {}
    d = json.loads(DICT_PATH.read_text(encoding="utf-8"))
    out = {}
    for cohort, items in (d.get("cohorts") or {}).items():
        out[str(cohort)] = {}
        for it in items:
            out[str(cohort)][str(it.get("major_code"))] = {
                "label": it.get("label", ""),
                "tracks": it.get("tracks", ["none"]),
            }
    return out


def split_major_blocks(lines):
    """按「专业代码：」行拆分专业块，返回 [(major_code, major_name, start, end), ...]。
    第一个专业代码行之前的内容（公共/大类培养块）并入第一个专业块。"""
    markers = []
    for i, line in enumerate(lines):
        m = RX_MAJOR_CODE.match(line)
        if m:
            code = m.group(1)
            name = ""
            if i + 1 < len(lines):
                nm = RX_MAJOR_NAME.match(lines[i + 1])
                if nm:
                    name = nm.group(1)
            markers.append((code, name, i))
    if not markers:
        return [("", "", 0, len(lines))]
    blocks = []
    for k, (code, name, idx) in enumerate(markers):
        start = 0 if k == 0 else idx
        end = markers[k + 1][2] if k + 1 < len(markers) else len(lines)
        blocks.append((code, name, start, end))
    return blocks


def is_group_header(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 15:
        return False
    if s in TABLE_HEADERS:
        return False
    if s.isdigit():
        return False
    if RX_CODE_LINE.match(s):
        return False
    # 含课程/模块/基础/方向/必修/选修/平台/通识/专业 等关键词的短行
    return bool(re.search(r"课|模块|基础|方向|必修|选修|平台|通识|专业|实践|实验", s))


def _next_is_table_row(lines, i, end):
    """判断第 i 行之后是否紧跟课程数据行（跳过空行与「XX学院」开课单位行）。"""
    j = i + 1
    while j < end and not lines[j].strip():
        j += 1
    s = lines[j].strip() if j < end else ""
    if s.endswith("学院") and len(s) <= 12:
        j += 1
        while j < end and not lines[j].strip():
            j += 1
    return j < end and bool(RX_CODE_LINE.match(lines[j].strip()))


def clean_group_header(raw, lines, i, end):
    """清洗分组标题，拒绝 PDF 断行残片。

    实测残片形如「（实验学分）」「课程）」「其他方向选修」「必修2」：多来自
    备注列或跨行标题，若直接写入 course_group 会污染后续整段课程。规则：
    长度 >=3、不含数字、不含句读、首尾不是括号/标点，且其后确实紧跟课程行。"""
    s = raw.strip()
    if len(s) < 3:
        return None
    if re.search(r"\d", s):
        return None
    if re.search(r"[，,。；;：:]", s):
        return None
    if s[0] in "）)，,、" or s[-1] in "）)，,、":
        return None
    # 方向备注句（「文学方向必修，其他方向选修」「文学方向不可选」）不是课程组标题
    if "不可选" in s or s.startswith("其他方向") or s.endswith(("方向选修", "方向必修")):
        return None
    if not _next_is_table_row(lines, i, end):
        return None
    return s


def extract_courses_from_block(lines, start, end):
    """解析块内课程表，返回课程列表（按出现顺序，code 去重保留首次）。

    字段偏移不硬编码：PDF 提取会把序号列泄漏成裸数字行插在 name 与 hours 之间
    （2025 常见，如 31/32/33…），使每行课程行数不固定。改为先收集 name 之后的连续
    裸整数，取末尾 3 个为 hours/credits/term，前置多余裸整数视为泄漏序号丢弃；
    带短横的学期（"3–4"）单独识别。（修复 Bug 2：2025 credits/hours 错位）

    两值行的列序判定：主课程表为 学时|学分|学期，但「实验课程列表」等表没有学时列，
    列序是 开课学期|学分。学时正常 >=16，故首值 <16 时按 学期|学分 解释、hours 置
    null（实测 2024/2025 学时最小值为 16，不会误伤正常行）。"""
    courses = []
    seen = set()
    current_group = "未分类"
    i = start
    while i < end:
        line = lines[i]
        m = RX_CODE_LINE.match(line)
        if m:
            code = m.group(1)
            name = clean_name(lines[i + 1]) if i + 1 < end else ""
            # 名称行若本身是代码行（合并单元格），跳过
            if RX_CODE_LINE.match(lines[i + 1].strip() if i + 1 < end else ""):
                i += 1
                continue
            # 收集 name 之后的连续裸整数（可能含泄漏的序号列）
            j = i + 2
            ints = []
            while j < end and lines[j].strip().isdigit():
                ints.append(lines[j].strip())
                j += 1
            # 带短横/逗号的学期可能出现在数字串之后的下一行
            term_raw = None
            if j < end and RX_TERM.match(lines[j]):
                term_raw = lines[j].strip()
                j += 1
            # 备注：仅捕获已知取值，避免吃掉分组标题/开课学院等
            note_raw = ""
            if j < end and lines[j].strip() in NOTE_TOKENS:
                note_raw = lines[j].strip()
                j += 1
            # 确定 hours / credits / term
            if term_raw is not None and len(ints) >= 2:
                hours_raw, credits_raw = ints[-2], ints[-1]
                term_val = term_raw
            elif len(ints) >= 3:
                hours_raw, credits_raw, term_val = ints[-3], ints[-2], ints[-1]
            elif len(ints) == 2:
                # 无学时列的表：开课学期|学分；首值 <16 视为学期，不冒充学时
                if int(ints[0]) < 16:
                    hours_raw, credits_raw, term_val = None, ints[1], ints[0]
                else:
                    hours_raw, credits_raw, term_val = ints[0], ints[1], None
            else:
                i = j  # 数据不足，跳到扫描位置避免误判
                continue
            try:
                credits = float(credits_raw)
            except (ValueError, TypeError):
                i = j
                continue
            # 学分合理性校验：异常值说明行结构误判，跳过避免污染
            if not (0 <= credits <= 25):
                i = j
                continue
            if code not in seen:
                seen.add(code)
                courses.append({
                    "course_code": code,
                    "course_name": name,
                    "credits": credits,
                    "hours": _to_int(hours_raw),
                    "suggested_term": _to_int(term_val),
                    "course_group": current_group,
                    "course_note": note_raw,
                    "source_line": i + 1,
                })
            i = j  # 跳到本行扫描结束位置（行数不固定，不再固定 +6）
            continue
        if is_group_header(line):
            g = clean_group_header(line, lines, i, end)
            if g:
                current_group = g
        i += 1
    return courses


def _to_int(s):
    if s is None:
        return None
    m = re.search(r"\d+", str(s))
    return int(m.group()) if m else None


def _is_prereq_boundary(line: str) -> bool:
    """先修句跨行拼接时，判断下一行是否为课程表边界（应停止拼接）。

    防止 PDF 分页断行（如 2024 L1768 先修句以「和」结尾，下一行是空白+页码+课程表）
    时，拼接循环一路吞到下一个句号，把整张课程表的课程代码都抓进先修列表。"""
    s = line.strip()
    if not s:
        return False
    if s in PREREQ_BOUNDARY_HEADERS:
        return True
    if RX_CODE_LINE.match(s):          # 裸课程代码 = 课程表新一行
        return True
    if RX_PAGE_NUM.match(s):           # 裸页码（如 "354"）
        return True
    if re.match(r"^\s*\d+\s*修读", s):  # 新的编号先修规则
        return True
    return False


def extract_prereq_from_block(lines, start, end):
    """提取先修关系，返回 (pairs, none_codes, evidence)。
    pairs:        {target: [prereq_codes]}
    none_codes:   set of codes explicitly stated "无先修"
    evidence:     {target: {"line": n, "excerpt": "..."}}
    关键：先修句跨行时拼接至句号「。」再抽取，避免漏抽次行。"""
    pairs = {}
    none_codes = set()
    evidence = {}
    i = start
    while i < end:
        line = lines[i]
        if "需先修" not in line and "先修" not in line:
            i += 1
            continue
        # 拼接跨行至句号；遇课程表边界（表头/裸课程代码/裸页码/新编号规则）即停，
        # 且最多再拼 2 行，防止 PDF 分页断行时吞掉整张课程表。
        # （修复 Bug 1：2024 L1768 先修句以「和」结尾后断行，后续是页码+课程表）
        buf = line
        j = i
        appended = 0
        while "。" not in buf and j + 1 < end and appended < 2:
            nxt = lines[j + 1]
            if _is_prereq_boundary(nxt):
                break
            j += 1
            buf += nxt
            if nxt.strip():
                appended += 1
        # 明确无先修
        for nm in RX_NONE.finditer(buf):
            none_codes.add(nm.group(1))
            if nm.group(1) not in evidence:
                evidence[nm.group(1)] = {"line": i + 1, "excerpt": buf.strip()}
        # 有先修
        for m in RX_PREREQ.finditer(buf):
            target = m.group(1)
            rest = m.group(2)
            prereqs = RX_CODE_INLINE.findall(rest)
            prereqs = [c for c in prereqs if c != target]
            if not prereqs:
                continue
            pairs.setdefault(target, [])
            for c in prereqs:
                if c not in pairs[target]:
                    pairs[target].append(c)
            if target not in evidence:
                evidence[target] = {"line": i + 1, "excerpt": buf.strip()}
        i = j + 1
    return pairs, none_codes, evidence


def build_page_index(pdf_path: Path):
    """用 PyMuPDF 提取 PDF 全文，返回 [(行文本, 页码 1-based), ...]。"""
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


def find_page(pdf_lines, content, start=0, end=None):
    """在 pdf_lines 的 [start, end) 范围内找 content 首次出现的页码。
    先精确匹配（去首尾空白），失败降级用前 20 字符子串匹配。
    范围限定用于避免跨专业块串页码：同一门课在多个专业块都开设时，
    必须落在当前培养方案对应的块内。"""
    c = (content or "").strip()
    if not c:
        return None
    n = len(pdf_lines)
    if end is None:
        end = n
    start = max(0, min(start, n))
    end = max(start, min(end, n))
    for i in range(start, end):
        if pdf_lines[i][0].strip() == c:
            return pdf_lines[i][1]
    sub = c[:20]
    for i in range(start, end):
        if sub and sub in pdf_lines[i][0]:
            return pdf_lines[i][1]
    return None


def find_major_anchor_idx(pdf_lines, code, start=0):
    """在 pdf_lines 中从 start 起找『专业代码：<code>』标记行，返回行索引。
    找不到返回 None（调用方应降级，不能回退到 0 导致跨专业串码）。"""
    pat = re.compile(r"专业代码\s*[:：]\s*" + re.escape(code) + r"\b")
    for i in range(start, len(pdf_lines)):
        if pat.search(pdf_lines[i][0]):
            return i
    return None


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make_evidence(source_id, pdf_file, pdf_lines, txt_file, line_no, excerpt, lines,
                  start=0, end=None):
    """构造对齐 schema 的 evidence：PDF 路径/页码/摘录 + TXT 路径/行号。
    start/end 限定在当前专业块对应的 PDF 行范围内，避免跨专业串页码。"""
    page = find_page(pdf_lines, excerpt, start, end) if pdf_lines else None
    return {
        "source_id": source_id,
        "file": pdf_file,
        "page": page,
        "excerpt": (excerpt or "").strip(),
        "txt_file": txt_file,
        "txt_line": line_no,
    }


def process_file(txt_path: Path, dictionary):
    cohort = txt_path.parent.name  # "2024" / "2025"
    rel = txt_path.relative_to(TEXT_DIR).as_posix()
    pdf_rel = rel[:-4] + ".pdf"  # text/2024/xx.txt -> 2024/xx.pdf（去掉 text/ 前缀）
    # PDF 原件路径（相对 data/curriculum-source/）
    pdf_rel_source = rel.replace("text/", "", 1)[:-4] + ".pdf"
    pdf_path = TEXT_DIR.parent / pdf_rel_source
    lines = txt_path.read_text(encoding="utf-8").splitlines()

    pages = 0
    if pdf_path.exists():
        try:
            import pymupdf
            with pymupdf.open(pdf_path) as d:
                pages = d.page_count
        except Exception:
            pages = 0
    pdf_lines = build_page_index(pdf_path) if pdf_path.exists() else []
    source_id = f"eng-{cohort}"
    source_entry = {
        "source_id": source_id,
        "file": pdf_rel_source,
        "txt_file": rel,
        "pages": pages,
        "sha256": sha256_file(pdf_path) if pdf_path.exists() else None,
        "cohort": int(cohort),
    }

    dict_cohort = dictionary.get(str(cohort), {})
    blocks = split_major_blocks(lines)

    # 计算每个专业块在 PDF 行索引中的范围 [pdf_start, pdf_end)，用于限定证据搜索，
    # 避免同一门课在多个专业块都开设时串到首个出现页（修复跨专业证据串码）。
    spans = []
    prev_anchor = 0
    for code, name, b_start, b_end in blocks:
        if not code:
            spans.append((0, len(pdf_lines)))
            continue
        anchor = find_major_anchor_idx(pdf_lines, code, prev_anchor) if pdf_lines else None
        if anchor is None:
            anchor = prev_anchor  # 找不到锚点时用上一块起点，保守不回退
        spans.append((anchor, None))
        prev_anchor = anchor + 1
    # 每块的结束 = 下一块的起点；末块到 PDF 末尾
    for k in range(len(spans)):
        nxt = spans[k + 1][0] if k + 1 < len(spans) else len(pdf_lines)
        spans[k] = (spans[k][0], nxt)
    # 第一个块含公共前缀（专业代码行之前的内容），其证据应从 PDF 开头搜
    if spans:
        spans[0] = (0, spans[0][1])

    curricula = []
    for (code, name, start, end), (pdf_start, pdf_end) in zip(blocks, spans):
        if not code:
            continue
        info = dict_cohort.get(code, {"label": name or code, "tracks": ["none"]})
        tracks = info.get("tracks") or ["none"]
        track = tracks[0]  # 样例取首个 track；多方向拆分留待全量阶段
        curriculum_id = f"uibe-{cohort}-{code}-{track}"
        curriculum_key = {
            "cohort": int(cohort),
            "major_code": code,
            "program_track": track,
            "curriculum_id": curriculum_id,
            "curriculum_version": PROVISIONAL_VERSION,
        }
        courses = extract_courses_from_block(lines, start, end)
        pairs, none_codes, evidence = extract_prereq_from_block(lines, start, end)

        course_records = []
        prereq_rules = []
        cov = {"total": 0, "has_prereq": 0, "explicit_none": 0, "unmentioned": 0}
        for c in courses:
            code_c = c["course_code"]
            cov["total"] += 1
            # 目录证据（课程条目自身出处）：用代码行原文
            cat_line_no = c["source_line"]
            cat_excerpt = lines[cat_line_no - 1] if 1 <= cat_line_no <= len(lines) else c["course_code"]
            catalog_ev = make_evidence(source_id, pdf_rel_source, pdf_lines, rel, cat_line_no, cat_excerpt, lines,
                                       start=pdf_start, end=pdf_end)

            if code_c in none_codes and code_c not in pairs:
                status = "EXPLICIT_NONE"
                required = []
                pr_state = "VERIFIED"
                cov["explicit_none"] += 1
                ev = make_evidence(source_id, pdf_rel_source, pdf_lines, rel,
                                   evidence[code_c]["line"], evidence[code_c]["excerpt"], lines,
                                   start=pdf_start, end=pdf_end)
                rule_id = f"prereq-{cohort}-{code_c}"
                # 明确无先修也必须落成规则：空数组 + VERIFIED，否则消费方会把该课
                # 当成 UNMENTIONED，丢失「已核实无先修」这一确定的结论。
                prereq_rules.append({
                    "rule_id": rule_id,
                    "curriculum": curriculum_key,
                    "course_code": code_c,
                    "required_courses": [],
                    "evidence_state": pr_state,
                    "evidence": ev,
                })
            elif code_c in pairs:
                status = "HAS_PREREQ"
                required = pairs[code_c]
                pr_state = "VERIFIED"
                cov["has_prereq"] += 1
                ev = make_evidence(source_id, pdf_rel_source, pdf_lines, rel,
                                   evidence[code_c]["line"], evidence[code_c]["excerpt"], lines,
                                   start=pdf_start, end=pdf_end)
                rule_id = f"prereq-{cohort}-{code_c}"
                prereq_rules.append({
                    "rule_id": rule_id,
                    "curriculum": curriculum_key,
                    "course_code": code_c,
                    "required_courses": required,
                    "evidence_state": pr_state,
                    "evidence": ev,
                })
            else:
                status = "UNMENTIONED"
                required = None
                pr_state = "PENDING"
                cov["unmentioned"] += 1
                ev = None
                rule_id = None

            course_records.append({
                "course_code": code_c,
                "course_name": c["course_name"],
                "curriculum_id": curriculum_id,
                "curriculum_version": PROVISIONAL_VERSION,
                "credits": c["credits"],
                "hours": c["hours"],
                "suggested_term": c["suggested_term"],
                "course_group": c["course_group"],
                "course_note": c["course_note"],
                "is_simulated": False,
                "catalog_evidence_state": "VERIFIED",
                "catalog_evidence": catalog_ev,
                "prereq_status": status,
                "required_courses": required,
                "prereq_evidence_state": pr_state,
                "prereq_evidence": ev,
                "rule_id": rule_id,
            })

        gaps = [
            "curriculum_id=uibe-{cohort}-{major}-{track}、curriculum_version=1 已获组员3 确认（内部数据版本，非官方版本号）",
            "证据页码搜索限定在当前专业块（专业代码锚点划分），不跨专业串码；引用的是当前培养方案对应的课程记录",
            "培养方案未提及先修的课程保持 prereq_evidence_state=PENDING、required_courses=null，未冒充无先修",
            "公共大类培养课程块（首个专业代码行之前）已并入首个专业块",
            "第二外语课程（FRA/GER/JAP/ESP 系列）因 PDF 多语言行合并导致数据行提取缺失，本培养方案为 PARTIAL，不声明完整通过验收",
            "复杂先修 AND/OR 条件当前语料未出现；无法准确结构化时将保留原始规则并标 PENDING",
            "「实验课程列表」等表未列学时，对应课程 hours=null（不推测），学期与学分已按 开课学期|学分 正确解析",
        ]
        if len(tracks) > 1:
            gaps.append(f"专业 {code} 字典含多个方向 {tracks}，样例暂取首个 '{track}'，方向级拆分留待全量阶段")

        curricula.append({
            "key": curriculum_key,
            "major_name": info.get("label") or name or code,
            "coverage": "PARTIAL",
            "is_simulated": False,
            "course_count": cov["total"],
            "prereq_coverage": cov,
            "courses": course_records,
            "prerequisites": prereq_rules,
            "rules": [],
            "gaps": gaps,
        })

    return source_entry, curricula


def process_info_file(txt_path: Path):
    """复用目标学院分节解析器，转换为 Phase 1 信息学院样例。"""
    from extract_target_curricula import process_file as process_target_file

    source, curricula = process_target_file(txt_path, {})
    if source is None:
        raise FileNotFoundError(f"Missing source PDF for {txt_path}")
    cohort = int(txt_path.parent.name)
    txt_rel = txt_path.relative_to(TEXT_DIR).as_posix()
    source_id = f"info-{cohort}"
    source.update({"source_id": source_id, "txt_file": txt_rel, "cohort": cohort})

    converted = []
    for curriculum in curricula:
        course_records = []
        for course in curriculum["courses"]:
            catalog_evidence = {
                **course["evidence"], "source_id": source_id, "txt_file": txt_rel,
            }
            course_records.append({
                "course_code": course["code"],
                "course_name": course["name"],
                "curriculum_id": curriculum["key"]["curriculum_id"],
                "curriculum_version": curriculum["key"]["curriculum_version"],
                "credits": course["credits"],
                "hours": course.get("hours"),
                "suggested_term": course["suggested_term"],
                "course_group": course.get("category") or "未分类",
                "course_note": course.get("course_note"),
                "is_simulated": False,
                "catalog_evidence_state": (
                    "VERIFIED" if catalog_evidence["verification"] == "verified" else "PENDING"
                ),
                "catalog_evidence": catalog_evidence,
                "prereq_status": "UNMENTIONED",
                "required_courses": None,
                "prereq_evidence_state": "PENDING",
                "prereq_evidence": None,
                "rule_id": None,
            })
        total = len(course_records)
        gaps = list(curriculum["gaps"])
        gaps.append(
            "信息学院样例复用目标学院课程分类；hours/course_note 未结构化时保持 null，未推测补全"
        )
        converted.append({
            "key": curriculum["key"],
            "major_name": curriculum["major_name"],
            "track_name": curriculum.get("track_name"),
            "coverage": curriculum["coverage"],
            "is_simulated": False,
            "course_count": total,
            "prereq_coverage": {
                "total": total, "has_prereq": 0, "explicit_none": 0, "unmentioned": total,
            },
            "courses": course_records,
            "prerequisites": [],
            "rules": curriculum["rules"],
            "gaps": gaps,
        })
    return source, converted


def main():
    ap = argparse.ArgumentParser(description="提取课程目录与先修关系（默认信息学院样例）")
    ap.add_argument("--college", choices=("info", "english"), default="info",
                    help="info 为当前样例；english 仅用于历史回归")
    ap.add_argument("--out", help="输出 JSON 路径；缺省按 --college 选择对应文件")
    args = ap.parse_args()

    dictionary = load_dictionary()
    if args.college == "info":
        targets = [
            TEXT_DIR / "2024" / "09_信息学院本科培养方案.txt",
            TEXT_DIR / "2025" / "09_人工智能与数据科学学院本科培养方案.txt",
        ]
        processor = process_info_file
        default_out = OUT_PATH
        note = ("信息学院样例（2024）及人工智能与数据科学学院样例（2025）；"
                "复用目标学院教学计划分节解析，课程目录带官方 PDF 页码证据。"
                "原文未提及先修，全部课程保持 UNMENTIONED/PENDING，未冒充无先修；"
                "curriculum_version=1 为已确认的内部数据版本。")
    else:
        targets = [
            TEXT_DIR / "2024" / "07_英语学院本科培养方案.txt",
            TEXT_DIR / "2025" / "06_英语学院本科培养方案.txt",
        ]
        processor = process_file
        default_out = ENGLISH_OUT_PATH
        note = ("英语学院历史回归样例（2024/2025）；不再作为当前目标学院样例。"
                "先修跨行已拼接；课程目录带 credits/hours/term/group；"
                "证据含 PDF 路径+页码+摘录+TXT 行号，页码搜索限定在当前专业块范围内。")

    sources = []
    curricula = []
    for target in targets:
        if not target.exists():
            print(f"[WARN] missing: {target}", file=sys.stderr)
            continue
        src, curs = processor(target, dictionary) if args.college == "english" else processor(target)
        sources.append(src)
        curricula.extend(curs)
        print(f"[OK] {target.name}: {len(curs)} curricula, "
              f"courses={sum(c['course_count'] for c in curs)}, "
              f"prereq_rules={sum(len(c['prerequisites']) for c in curs)}")

    out = {
        "schema_version": SCHEMA_VERSION,
        "is_simulated": False,
        "generated_by": "scripts/extract_course_prereq.py",
        "note": note,
        "sources": sources,
        "curricula": curricula,
    }
    out_path = Path(args.out) if args.out else default_out
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(out_path)
    print(f"[DONE] wrote {out_path}  curricula={len(curricula)}")


if __name__ == "__main__":
    main()

"""把 data/curriculum-source 的培养方案文本清洗成专业/方向字典，并导入 SQLite。

用法（在仓库根目录执行）：
    python scripts/import_curriculum_dictionary.py
    python scripts/import_curriculum_dictionary.py --dry-run      # 只清洗和统计，不写库
    python scripts/import_curriculum_dictionary.py --db db/x.sqlite

数据来源：教务处 2024/2025 本科培养方案（已入库的提取文本）。
只解析各学院"本科培养方案"中的专业章节；双学士/联合学士/第二学士/辅修/双培属于项目或
教学计划，不含独立专业代码，不进入本字典。

解析口径：
    major_code    国标专业代码（6 位数字 + 可选 K/T 后缀），取自"专业代码"行，原文照录
    major_label   专业名，取自紧随其后的"专业名称"行
    program_track 培养方向，取自专业章节标题的括号内容；无方向固定为 "none"（契约哨兵值）
    cohort        培养方案年份，2024 / 2025
curriculum_id / curriculum_version 不在原文中，本脚本不生成，由方案目录方后续指定。

原文存在个别笔误（例如 2024/2025 日语专业代码均误写为西班牙语的 050205），已知笔误按
SOURCE_FIX 映射自动修正并在 review.json 的 source_fixes 中留痕；其余同码不同专业的冲突
不强行合并，写入 data/curriculum_dictionary.review.json 的 conflicts 供人工核对。
重复执行会按届清空重写，可安全重跑。
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXT_DIR = ROOT / "data" / "curriculum-source" / "text"
DICT_PATH = ROOT / "data" / "curriculum_dictionary.json"
REVIEW_PATH = ROOT / "data" / "curriculum_dictionary.review.json"
DEFAULT_DB = ROOT / "db" / "curriculum.sqlite"
SENTINEL = "none"
DOC_SUFFIX = "学院本科培养方案"

# 原文笔误修正：(原始代码, 专业名关键字) -> 正确代码。
# 仅用于已核实的"同码不同专业"笔误；修正过程会在 review.json 的 source_fixes 中留痕。
SOURCE_FIX: dict[tuple[str, str], str] = {
    ("050205", "日语"): "050207",  # 2024/2025 日语专业代码误写为西班牙语 050205
}

RX_CODE = re.compile(r"专业代码[：:]\s*([0-9]{6}[A-Z]{0,2})")
RX_NAME = re.compile(r"专业名称[：:]\s*(\S+)")
RX_TRACK = re.compile(r"[（(]([^（）()]*)[）)]")
RX_PAGE_HEADER = re.compile(r"^对外经济贸易大学\d{4}\s*级培养方案")

SCHEMA = """
CREATE TABLE IF NOT EXISTS curriculum_program (
    cohort        INTEGER NOT NULL,
    major_code    TEXT    NOT NULL,
    program_track TEXT    NOT NULL,
    major_label   TEXT    NOT NULL,
    track_label   TEXT,
    raw_title     TEXT    NOT NULL,
    source_file   TEXT    NOT NULL,
    PRIMARY KEY (cohort, major_code, program_track)
);
CREATE INDEX IF NOT EXISTS idx_curriculum_program_major
    ON curriculum_program (major_code, cohort);
"""


def _atomic_write(path: Path, text: str) -> None:
    """先写 .tmp 再 replace，避免重跑中断时留下半写文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def usable(line: str) -> bool:
    line = line.strip()
    return bool(line) and not line.isdigit() and not RX_PAGE_HEADER.match(line)


def section_title(lines: list[str], code_index: int) -> str:
    """专业章节标题。标题常被换行/页码截断，缺"专业"或括号不闭合时向上拼接一行。"""
    prev: list[str] = []
    title = ""
    for j in range(code_index - 1, max(code_index - 6, -1), -1):
        line = lines[j].strip()
        if not usable(line):
            continue
        if not title:
            if "培养方案" not in line:
                continue
            title = line
        else:
            title = line + title
        prev.append(line)
        if "专业" in title and title.count("（") == title.count("）"):
            break
        if len(prev) >= 3:
            break
    return re.sub(r"^\d+\s*", "", title)


def clean_label(raw_name: str) -> str:
    """专业名称行 -> 专业名（去掉括号方向、来华留学生前缀和"专业"后缀）。"""
    name = re.sub(r"\s+", "", raw_name)
    name = name.removeprefix("来华留学生")
    name = RX_TRACK.sub("", name)
    name = re.sub(r"[（(].*$", "", name)  # 括号未闭合的截断情况
    return name.removesuffix("专业")


def track_of(title: str, raw_name: str) -> str | None:
    tracks: list[str] = []
    if title.startswith("来华留学生") or raw_name.startswith("来华留学生") or "来华留学生" in title:
        tracks.append("来华留学生")
    bracket = RX_TRACK.search(title)
    if bracket:
        tracks.append(re.sub(r"\s+", "", bracket.group(1)))
    return " / ".join(tracks) if tracks else None


def extract_records() -> tuple[list[dict], list[dict], list[dict]]:
    """返回 (按 cohort+major_code+program_track 去重后的记录, 冲突记录, 原文笔误修正记录)。"""
    grouped: dict[tuple, list[dict]] = defaultdict(list)
    source_fixes: list[dict] = []
    for year_dir in sorted(TEXT_DIR.iterdir()):
        if not year_dir.is_dir():
            continue
        cohort = int(year_dir.name)
        for txt in sorted(year_dir.glob(f"*{DOC_SUFFIX}.txt")):
            lines = txt.read_text(encoding="utf-8").splitlines()
            for i, line in enumerate(lines):
                match = RX_CODE.search(line)
                if not match:
                    continue
                raw_name = ""
                for j in range(i + 1, min(i + 4, len(lines))):
                    name_match = RX_NAME.search(lines[j])
                    if name_match:
                        raw_name = name_match.group(1)
                        break
                if not raw_name:
                    continue
                title = section_title(lines, i)
                label = clean_label(raw_name)
                if not label:
                    continue
                major_code = match.group(1)
                for (bad_code, keyword), good_code in SOURCE_FIX.items():
                    if major_code == bad_code and keyword in label:
                        source_fixes.append(
                            {
                                "cohort": cohort,
                                "bad_code": bad_code,
                                "good_code": good_code,
                                "major_label": label,
                                "raw_title": title,
                                "source_file": f"{year_dir.name}/{txt.stem}",
                            }
                        )
                        major_code = good_code
                        break
                track = track_of(title, raw_name)
                grouped[(cohort, major_code, track if track else SENTINEL)].append(
                    {
                        "cohort": cohort,
                        "major_code": major_code,
                        "program_track": track if track else SENTINEL,
                        "major_label": label,
                        "track_label": track,
                        "raw_title": title,
                        "source_file": f"{year_dir.name}/{txt.stem}",
                    }
                )

    records, conflicts = [], []
    for key, items in grouped.items():
        labels = {it["major_label"] for it in items}
        records.append(items[0])
        if len(labels) > 1:
            conflicts.append({"key": list(key), "distinct_labels": sorted(labels), "occurrences": items})
    # source_fixes 去重：同一文件内同一条笔误可能被多页/多次命中，只保留一条留痕。
    seen: set[tuple] = set()
    unique_fixes: list[dict] = []
    for f in source_fixes:
        k = (f["cohort"], f["bad_code"], f["good_code"], f["major_label"], f["source_file"])
        if k in seen:
            continue
        seen.add(k)
        unique_fixes.append(f)
    return records, conflicts, unique_fixes


def build_dictionary(records: list[dict]) -> dict:
    cohorts: dict[str, dict] = {}
    for rec in records:
        cohort = cohorts.setdefault(str(rec["cohort"]), {})
        major = cohort.setdefault(
            rec["major_code"], {"major_code": rec["major_code"], "label": rec["major_label"], "tracks": []}
        )
        if rec["program_track"] not in major["tracks"]:
            major["tracks"].append(rec["program_track"])
    return {
        "version": "uibe-2024-2025",
        "source": "https://jiaowu.uibe.edu.cn/rcpy/2024j/index.htm 及 2025j/index.htm",
        "sentinel_track": SENTINEL,
        "cohorts": {year: sorted(m.values(), key=lambda m: m["major_code"]) for year, m in sorted(cohorts.items())},
    }


def import_db(records: list[dict], db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    cohorts = sorted({r["cohort"] for r in records})
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA)
        conn.executemany(
            "DELETE FROM curriculum_program WHERE cohort = ?", [(c,) for c in cohorts]
        )
        conn.executemany(
            """
            INSERT INTO curriculum_program
                (cohort, major_code, program_track, major_label, track_label, raw_title, source_file)
            VALUES (:cohort, :major_code, :program_track, :major_label, :track_label, :raw_title, :source_file)
            """,
            records,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="SQLite 输出路径")
    parser.add_argument("--dry-run", action="store_true", help="只清洗和统计，不写数据库")
    args = parser.parse_args()

    records, conflicts, source_fixes = extract_records()
    if not records:
        raise SystemExit(f"未提取到任何记录，请检查 {TEXT_DIR} 下是否有 *{DOC_SUFFIX}.txt")

    dictionary = build_dictionary(records)
    _atomic_write(DICT_PATH, json.dumps(dictionary, ensure_ascii=False, indent=2))
    review = {"conflicts": conflicts, "source_fixes": source_fixes}
    _atomic_write(REVIEW_PATH, json.dumps(review, ensure_ascii=False, indent=2))

    print(f"专业/方向记录 : {len(records)}（按 cohort+major_code+program_track 去重）")
    for year, majors in dictionary["cohorts"].items():
        tracks = sum(len(m["tracks"]) for m in majors)
        plain = sum(1 for m in majors if m["tracks"] == [SENTINEL])
        print(f"  {year} 届     : {len(majors)} 个专业代码，{tracks} 个组合，{plain} 个无方向")
    print(f"字典 JSON     : {DICT_PATH.relative_to(ROOT)}")
    print(f"原文笔误修正  : {len(source_fixes)} 条（见 review.json -> source_fixes）")
    print(f"待人工核对    : {len(conflicts)} 组同码不同专业 -> {REVIEW_PATH.relative_to(ROOT)}")

    if args.dry_run:
        print("dry-run，未写数据库")
    else:
        import_db(records, args.db)
        with sqlite3.connect(args.db) as conn:
            rows = conn.execute("SELECT COUNT(*) FROM curriculum_program").fetchone()[0]
        print(f"SQLite        : {args.db.relative_to(ROOT)}，curriculum_program 共 {rows} 行")

    print("\n样例（含方向）：")
    for rec in [r for r in records if r["program_track"] != SENTINEL][:6]:
        print(f"  {rec['cohort']} {rec['major_code']} {rec['major_label']} -> {rec['program_track']}")
    print("\n需人工核对的冲突：")
    for c in conflicts:
        print(f"  {c['key']} 专业名={c['distinct_labels']}")
    print("\n已自动修正的原文笔误：")
    for f in source_fixes:
        print(f"  {f['cohort']} {f['major_label']}: {f['bad_code']} -> {f['good_code']}（{f['source_file']}）")


if __name__ == "__main__":
    main()

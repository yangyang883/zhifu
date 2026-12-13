"""扫描目标学院培养方案，登记「是否规定课程先修」的核查证据。

必须按「专业代码」切分出的专业块限定扫描范围：一个 PDF 常收录多个学院/项目的方案，
全文扫描会把别的专业段的先修表述错算到本专业上。

阴性（关键词 0 命中）不代表教务系统没有先修约束，只说明该培养方案本专业块未作规定，
因此 status 记为 NOT_SPECIFIED，用于让审核门禁区分「尚未核查」与「已核查且官方未规定」。
"""
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from extract_course_prereq import build_page_index, sha256_file  # noqa: E402
from extract_target_curricula import make_evidence, split_major_blocks  # noqa: E402

DATA = REPO / "data"
TEXT_DIR = DATA / "curriculum-source" / "text"
OUT = DATA / "curriculum_prereq_policy.json"

KEYWORDS = ["先修", "预修", "前置课程", "修读条件", "先修课程"]


def main():
    bundle = json.loads((DATA / "curriculum_target.json").read_text(encoding="utf-8"))
    cache = {}
    rows = []
    for c in bundle["curricula"]:
        rel = c["evidence"]["file"]
        txt_rel = rel[:-4] + ".txt"
        txt = TEXT_DIR / txt_rel
        key = c["key"]
        if not txt.exists():
            rows.append({"curriculum": key, "status": "SOURCE_MISSING", "note": f"缺少文本 {txt_rel}"})
            continue
        if txt_rel not in cache:
            lines = txt.read_text(encoding="utf-8").splitlines()
            cache[txt_rel] = (lines, split_major_blocks(lines))
        lines, blocks = cache[txt_rel]

        targets = {part for part in str(key["major_code"]).replace(" ", "").split("+") if part}
        block = next((b for b in blocks if b[0] and targets <= set(b[0])), None)
        if block is None:
            start, end, scoped = 0, len(lines), False
        else:
            start, end, scoped = block[2], block[3], True

        hits = [{"line": i + 1, "text": lines[i].strip()[:120]}
                for i in range(start, end)
                if any(k in lines[i] for k in KEYWORDS)]
        pdf_path = DATA / "curriculum-source" / rel
        pdf_lines = build_page_index(pdf_path) if pdf_path.exists() else []
        anchor = next((i for i in range(start, end) if lines[i].strip()), start)
        ev = make_evidence(pdf_lines, rel, txt_rel, anchor + 1, lines[anchor].strip(), 0, len(pdf_lines))
        rows.append({
            "curriculum": key,
            "status": "NOT_SPECIFIED" if not hits else "HAS_STATED",
            "method": {
                "keywords": KEYWORDS,
                "scope": "本专业代码块内全文" if scoped else "整份文档（未定位到专业块）",
                "block_located": scoped,
                "block_lines": end - start,
                "hits": len(hits),
            },
            "sha256": sha256_file(pdf_path) if pdf_path.exists() else None,
            "evidence": ev,
            "hit_samples": hits[:5],
        })

    not_specified = [r for r in rows if r["status"] == "NOT_SPECIFIED"]
    out = {
        "schema_version": 1,
        "kind": "prerequisite-policy-evidence",
        "note": ("阴性证据：NOT_SPECIFIED 表示已在「本专业代码块」内按关键词全文核查、未出现先修类表述；"
                 "不代表教务系统或课程大纲没有先修约束，正式确认仍需人工核验依据"),
        "keywords": KEYWORDS,
        "curricula": rows,
        "summary": {
            "total": len(rows),
            "not_specified": len(not_specified),
            "has_stated": len([r for r in rows if r["status"] == "HAS_STATED"]),
            "block_not_located": len([r for r in rows if not r.get("method", {}).get("block_located")]),
        },
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE] {OUT} total={len(rows)} NOT_SPECIFIED={len(not_specified)} "
          f"HAS_STATED={out['summary']['has_stated']}")
    for r in rows:
        k = r["curriculum"]
        m = r.get("method", {})
        print(f"  {k['cohort']} {k['major_code']:<16} {k.get('program_track', ''):<24} "
              f"{r['status']:<14} scoped={m.get('block_located')} lines={m.get('block_lines')} "
              f"hits={m.get('hits')}")


if __name__ == "__main__":
    main()

"""扫描目标学院培养方案全文，登记「是否规定课程先修」的核查证据。

阴性（关键词 0 命中）不代表教务系统没有先修约束，只说明该文件未作规定。
因此 status 记为 NOT_SPECIFIED，用于让审核门禁区分「尚未核查」与「已核查且官方未规定」，
不把「没查到」包装成「官方声明无先修」。
"""
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from extract_course_prereq import build_page_index, sha256_file  # noqa: E402
from extract_target_curricula import make_evidence  # noqa: E402

DATA = REPO / "data"
TEXT_DIR = DATA / "curriculum-source" / "text"
OUT = DATA / "curriculum_prereq_policy.json"

KEYWORDS = ["先修", "预修", "前置课程", "修读条件", "先修课程"]


def main():
    bundle = json.loads((DATA / "curriculum_target.json").read_text(encoding="utf-8"))
    rows = []
    for c in bundle["curricula"]:
        rel = c["evidence"]["file"]
        txt_rel = rel[:-4] + ".txt"
        txt = TEXT_DIR / txt_rel
        key = c["key"]
        if not txt.exists():
            rows.append({"curriculum": key, "status": "SOURCE_MISSING",
                         "note": f"缺少文本 {txt_rel}"})
            continue
        lines = txt.read_text(encoding="utf-8").splitlines()
        hits = [{"line": i, "text": line.strip()[:120]}
                for i, line in enumerate(lines, 1)
                if any(k in line for k in KEYWORDS)]
        pdf_path = DATA / "curriculum-source" / rel
        pdf_lines = build_page_index(pdf_path) if pdf_path.exists() else []
        ev = make_evidence(pdf_lines, rel, txt_rel, 1, lines[0].strip() if lines else rel,
                           0, len(pdf_lines))
        rows.append({
            "curriculum": key,
            "status": "NOT_SPECIFIED" if not hits else "HAS_STATED",
            "method": {
                "keywords": KEYWORDS,
                "scope": "培养方案全文",
                "lines_scanned": len(lines),
                "pages_covered": len(pdf_lines),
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
        "note": ("阴性证据：NOT_SPECIFIED 表示已按关键词全文核查、该培养方案未出现先修类表述；"
                 "不代表教务系统或课程大纲没有先修约束，正式确认仍需人工核验依据"),
        "keywords": KEYWORDS,
        "curricula": rows,
        "summary": {
            "total": len(rows),
            "not_specified": len(not_specified),
            "has_stated": len([r for r in rows if r["status"] == "HAS_STATED"]),
        },
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE] {OUT} total={len(rows)} NOT_SPECIFIED={len(not_specified)}")
    for r in rows:
        k = r["curriculum"]
        print(f"  {k['cohort']} {k['major_code']:<16} {k.get('program_track', ''):<24} "
              f"{r['status']:<14} hits={r.get('method', {}).get('hits', '-')} "
              f"pages={r.get('method', {}).get('pages_covered', '-')}")


if __name__ == "__main__":
    main()

"""抽取 2025 级培养方案合订本中的三份附件性规定：培养方案修订说明、
本科生（非英语专业）部分英语课程分级修读办法、本科生体质健康规定。

三份内容位于 data/curriculum-source/2025/02_非专业部分.pdf 第 4–6 页，属于培养方案
合订本的组成部分，不是独立发文，没有单独文号；适用范围限定 2025 级，不适用于其他年级。
"""
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from extract_course_prereq import build_page_index, sha256_file  # noqa: E402
from extract_target_curricula import make_evidence  # noqa: E402

TEXT_DIR = REPO / "data" / "curriculum-source" / "text"
SOURCE_TXT = TEXT_DIR / "2025" / "02_非专业部分.txt"
OUT_PATH = REPO / "data" / "curriculum_notes.json"


def build_documents(lines, ev):
    revision_facts = [
        ("new_majors", "增设新专业", ["智能科学与技术"], 434),
        ("new_double_degree_programs", "新增双学士学位项目",
         ["保险学+法学", "德语+财务管理", "越南语+财务管理"], 435),
        ("new_sino_foreign_program", "新增中外合作办学项目",
         "对外经济贸易大学与美国乔治梅森大学数据科学与大数据技术专业本科学位教育中外合作办学项目", 437),
        ("new_second_degree_programs", "新增第二学士学位",
         ["海关管理", "数字经济", "财政学", "金融学"], 439),
        ("new_course_review", "新开课评审",
         {"review_date": "2025-04-10", "applied": 39, "approved": 36,
          "public_platform_courses": 11, "major_courses": 25}, 441),
        ("participating_units", "参与修订的教学单位数", 15, 443),
        ("general_education_change", "核心通识板块变化",
         "“科技进步与科学精神”板块增加“人工智能素养与实践”全校通识必修课，由人工智能与数据科学学院统一开设", 444),
        ("english_module_change", "英语公选模块变化",
         "原“其他”模块调整为“人文素养”模块", 446),
        ("international_students", "本科留学生培养方案归属",
         "自 2025 级起本科留学生培养方案由国际学院管理与制定，本培养方案不含本科留学生培养方案", 448),
    ]
    revision = {
        "id": "revision-2025",
        "title": "2025 级本科生培养方案修订说明",
        "scope": "仅适用于 2025 级本科培养方案；其他年级不适用",
        "printed_page": 4,
        "evidence": ev(428, lines[427].strip()),
        "facts": [
            {"key": key, "label": label, "value": value, "evidence": ev(line, lines[line - 1].strip())}
            for key, label, value, line in revision_facts
        ],
    }

    english = {
        "id": "english-placement-2025",
        "title": "对外经济贸易大学本科生（非英语专业）部分英语课程分级修读办法",
        "scope": "2025 级非英语专业本科生；按新生入学“英语水平考试”成绩分级修读",
        "printed_page": 5,
        "evidence": ev(453, lines[452].strip()),
        "rules": [
            {"band": "85 分及以上",
             "required": ["ENG654 大学商务英语（二）4 学分", "ENG852 理解当代中国：大学综合英语 2 学分"],
             "forbidden": ["ENG595 大学基础英语", "ENG653 大学商务英语（一）"],
             "evidence": ev(460, lines[459].strip())},
            {"band": "60 分（含）–84 分（含）",
             "required": ["ENG653 大学商务英语（一）4 学分", "ENG654 大学商务英语（二）4 学分"],
             "forbidden": ["ENG595 大学基础英语"],
             "evidence": ev(466, lines[465].strip())},
            {"band": "60 分以下",
             "required": ["ENG595 大学基础英语 4 学分", "ENG653 大学商务英语（一）4 学分",
                          "ENG654 大学商务英语（二）4 学分"],
             "forbidden": [],
             "note": "ENG654《大学商务英语（二）》需在第四学期完成",
             "evidence": ev(470, lines[469].strip())},
        ],
    }

    pe = {
        "id": "pe-requirement-2025",
        "title": "对外经济贸易大学本科生体质健康规定",
        "scope": "全校本科生毕业要求（收录于 2025 级培养方案合订本）",
        "printed_page": 6,
        "evidence": ev(481, lines[480].strip()),
        "rules": [
            {"key": "required_credits",
             "value": "“4”指 4 个体育必修学分，安排在前 6 个学期完成，每学期只能修一门体育课",
             "evidence": ev(483, lines[482].strip())},
            {"key": "fitness_test",
             "value": "“2”指学生每年必须参加一次学校组织的体质健康测试，每年 0.5 学分，4 年共 2 学分",
             "evidence": ev(484, lines[483].strip())},
            {"key": "elective",
             "value": "“X”指完成 4 个必修学分后，其他学期亦可自主选修体育学分",
             "evidence": ev(485, lines[484].strip())},
            {"key": "graduation",
             "value": "《国家学生体质健康标准》4 年综合评定成绩达不到 50 分者，按结业或肄业处理",
             "evidence": ev(489, lines[488].strip())},
            {"key": "exemption",
             "value": "因病或残疾学生可申请免予执行《标准》，经医疗单位证明、学院及体育教学部核准后存入学生档案",
             "evidence": ev(489, lines[488].strip())},
        ],
    }
    return [revision, english, pe]


def main():
    rel = SOURCE_TXT.relative_to(TEXT_DIR).as_posix()
    pdf_rel = rel.replace("text/", "", 1)[:-4] + ".pdf"
    pdf_path = TEXT_DIR.parent / pdf_rel
    lines = SOURCE_TXT.read_text(encoding="utf-8").splitlines()
    pdf_lines = build_page_index(pdf_path) if pdf_path.exists() else []

    def ev(line_no, excerpt):
        return make_evidence(pdf_lines, pdf_rel, rel, line_no, excerpt, 0, len(pdf_lines))

    pages = 0
    if pdf_path.exists():
        try:
            import pymupdf
            with pymupdf.open(pdf_path) as doc:
                pages = doc.page_count
        except Exception:
            pages = 0

    documents = build_documents(lines, ev)
    pending = [d["id"] for d in documents if d["evidence"]["verification"] != "verified"]
    out = {
        "schema_version": 1,
        "kind": "official-supplement",
        "note": "培养方案合订本附件性规定补充件，不属于 ImportBundle；无独立文号，适用范围限 2025 级",
        "cohort": 2025,
        "source": {
            "file": pdf_rel,
            "sha256": sha256_file(pdf_path) if pdf_path.exists() else "0" * 64,
            "pages": pages,
        },
        "documents": documents,
        "gaps": [
            "三份内容为培养方案合订本组成部分，无独立发文文号；evidence.page 为 PDF 物理页，"
            "printed_page 为文档内印刷页码，两者相差 10 页",
            "仓库内 2025/02_非专业部分.pdf 为 16 页节选（总目录+修订说明+英语分级+体质健康），"
            "不包含各专业培养方案正文",
            "通行性以 2025 级培养方案收录版本为准；2024 级对应文本需回 2024 合订本单独核对",
        ] + ([f"以下文档页码未能定位，标记待核验：{', '.join(pending)}"] if pending else []),
    }
    OUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE] wrote {OUT_PATH} documents={len(documents)} pending={len(pending)}")


if __name__ == "__main__":
    main()

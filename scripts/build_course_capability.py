#!/usr/bin/env python3
"""Build analytical course-capability knowledge for target-college core courses.

Design constraints (do not violate):
- This is ANALYTICAL semantic association derived ONLY from official course names/codes.
  It is NOT official teaching content, syllabus or assessment fact.
- Every generated record carries `basis` (which name keyword drove the mapping) and
  `evidence_nature = ANALYTICAL_INFERENCE`, so it can never be mistaken for a
  verified official teaching fact by the recommendation/answering layer.
- No career-specific hardcoding (e.g. "Java backend"): application domains are
  generic academic/professional fields, not job titles.
- Scope: target college (School of AI & Data Science) core professional courses —
  course codes with prefix BDT/CMP/AIT/EBU in the official curriculum_target.json.

The script is deterministic and auditable: re-running reproduces the same file.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "data" / "course_capability.json"
SOURCE = ROOT / "data" / "curriculum_target.json"
CORE_PREFIXES = ("BDT", "CMP", "AIT", "EBU")

# (keyword pattern, discipline, topics, capabilities, domains, theory_practice)
# Ordered from most specific to most general; first match wins.
RULES = [
    (r"知识图谱|知识表示|知识推理", "人工智能", ["知识图谱", "知识表示与推理"],
     ["知识建模", "关系推理"], ["智能问答", "语义网络"], "理论与实践结合"),
    (r"自然语言处理|自然语言理解|文本分析|文本挖掘|文本处理", "人工智能", ["自然语言处理", "文本挖掘"],
     ["语言建模", "文本分析"], ["智能问答", "舆情分析"], "理论与实践结合"),
    (r"机器视觉|图像处理|图像运算|数字图像", "人工智能", ["计算机视觉", "数字图像处理"],
     ["视觉感知", "图像分析"], ["智能识别", "视觉系统"], "理论与实践结合"),
    (r"深度学习|机器学习|强化学习|统计学习", "人工智能", ["机器学习", "统计学习"],
     ["模型训练", "预测建模"], ["智能系统", "数据建模"], "理论与实践结合"),
    (r"推荐系统", "人工智能", ["推荐系统", "信息检索"],
     ["用户建模", "排序与评估"], ["个性化服务", "电子商务"], "理论与实践结合"),
    (r"机器人|信号与系统", "人工智能", ["智能控制", "信号处理"],
     ["系统建模", "控制编程"], ["智能系统", "自动化"], "理论与实践结合"),
    (r"人工智能伦理|科技伦理|伦理与数据治理", "人工智能", ["科技伦理", "数据治理"],
     ["伦理分析", "合规判断"], ["智能治理", "社会影响评估"], "偏理论"),
    (r"人工智能|计算社会|社会网络|人群建模|计算思维", "人工智能", ["人工智能导论", "计算社会科学"],
     ["跨学科建模", "计算思维"], ["社会计算", "智能应用"], "偏理论"),
    # A database-system course name names a specific professional concept beyond a
    # generic "data" association. Give it database-system capability terms so the
    # core skill 数据库系统原理 can match it as more than a broad data-science field.
    # Still an analytical name-based inference, never official teaching content.
    (r"数据库系统|数据库原理|数据库技术|数据库应用", "数据科学",
     ["数据库系统", "事务与索引", "数据建模"], ["数据库设计", "查询优化", "事务管理"],
     ["数据库系统开发", "数据工程"], "理论与实践结合"),
    (r"数据库|数据科学|数据挖掘|数据分析|大数据|数据处理|数据可视|科学信息", "数据科学",
     ["数据库系统", "数据处理与分析"], ["数据建模", "数据治理", "可视化分析"],
     ["数据工程", "商业分析"], "理论与实践结合"),
    (r"数据结构|算法|离散数学|数理逻辑|计算科学|最优化|运筹|应用工程数学|建模与仿真|高性能计算", "计算机科学",
     ["数据结构与算法", "数学基础"], ["算法设计", "抽象建模", "逻辑推理"],
     ["软件开发", "科学计算"], "偏理论"),
    (r"操作系统|计算机组成|计算机系统|计算机网络|网络实用|物联网|云计算|计算机基础", "计算机科学",
     ["计算机组成与系统", "计算机网络"], ["系统思维", "网络工程"],
     ["系统开发", "基础设施"], "理论与实践结合"),
    (r"软件体系结构|设计模式|系统分析与设计|软件开发工具|程序设计|编程|Python|JAVA|R 语言|Web|小程序|云开发", "软件工程",
     ["程序设计", "软件工程"], ["编程实现", "模块设计", "工程开发"],
     ["软件开发", "应用系统"], "偏实践"),
    (r"供应链管理|项目管理|运营管理|客户关系|电子商务|数字贸易|网络营销|跨境|数字经济学|数字政务|数字素养|ERP|物流", "数字经济",
     ["电子商务", "运营与供应链"], ["商业分析", "项目组织"],
     ["数字贸易", "企业运营"], "理论与实践结合"),
    (r"区块链", "新兴技术", ["区块链技术", "分布式账本"],
     ["系统理解", "技术评估"], ["金融科技", "可信系统"], "理论与实践结合"),
    (r"质性方法|社会科学|信息管理|管理决策|会计信息|管理信息|IT 战略|咨询|现代服务|质性", "信息管理与信息系统",
     ["信息管理与决策", "研究方法"], ["需求分析", "管理决策"],
     ["信息管理", "服务管理"], "偏理论"),
    (r"导论|专业导论|认知", "专业导论", ["学科导论"], ["学科认知", "专业规划"],
     ["专业学习"], "偏理论"),
]
PREFIX_DISCIPLINE = {
    "BDT": "数据科学", "CMP": "计算机科学", "AIT": "人工智能", "EBU": "数字经济",
}
GENERIC = {
    "discipline": "", "topics": ["专业课程"], "capabilities": ["专业学习"],
    "domains": ["学科应用"], "tp": "理论与实践结合",
}


def study_stage(code, name):
    if re.search(r"实践|实训|项目|实验|综合实训|创新项目", name):
        return "综合实践"
    if re.search(r"导论|概论|基础|入门", name):
        return "入门基础"
    m = re.search(r"[A-Z]+(\d)", code)
    level = m.group(1) if m else "2"
    return {"1": "入门基础", "2": "专业基础", "3": "专业核心", "4": "综合实践"}.get(level, "专业基础")


def capability_for(code, name):
    discipline, topics, caps, domains, tp, basis = None, None, None, None, None, None
    for pattern, disc, tps, abilities, doms, tendency in RULES:
        m = re.search(pattern, name)
        if m:
            discipline, topics, caps, domains, tp = disc, tps, abilities, doms, tendency
            basis = f"由官方课程名称《{name}》中的关键词“{m.group(0)}”作通用学科语义归类；非教学大纲内容"
            break
    if discipline is None:
        discipline = PREFIX_DISCIPLINE.get(code[:3], "专业课程")
        topics, caps, domains, tp = GENERIC["topics"], GENERIC["capabilities"], GENERIC["domains"], GENERIC["tp"]
        basis = f"由课程代码前缀“{code[:3]}”与课程名称《{name}》作保守的通用学科归类；无关键词命中，未推断教学内容"
    # Practice-bearing names lean practice unless the name itself is an explicit
    # theory term. This is a name-based semantic hint, never a teaching-content claim.
    if re.search(r"实践|实训|项目|实验|创新项目|案例分析", name) and not re.search(r"原理|理论|导论|数学|逻辑", name):
        tp = "偏实践"
    return {
        "discipline": discipline,
        "knowledge_topics": topics,
        "capabilities": caps,
        "application_domains": domains,
        "study_stage": study_stage(code, name),
        "theory_practice": tp,
        "basis": basis,
        "evidence_nature": "ANALYTICAL_INFERENCE",
    }


def main():
    data = json.loads(SOURCE.read_bytes())
    courses = {}
    for cur in data["curricula"]:
        for row in cur["courses"]:
            code, name = row["code"], row["name"]
            if not code.startswith(CORE_PREFIXES):
                continue
            if code in courses and courses[code]["name"] == name:
                continue
            courses[code] = {"name": name, "capability": capability_for(code, name)}
    payload = {
        "schema_version": 1,
        "kind": "analytical-course-capability",
        "note": (
            "目标学院核心专业课程的通用语义关联补充件，不属于 ImportBundle。"
            "所有关联均为基于官方课程名称/代码的 ANALYTICAL_INFERENCE（分析性推断），"
            "不是官方教学大纲、教学内容或考核事实；与经核验的课程事实严格分开。"
            "每条记录 basis 标明归类依据；应用领域为通用学科/行业领域，不绑定特定职业。"
        ),
        "evidence_nature": "ANALYTICAL_INFERENCE",
        "scope": {"core_code_prefixes": list(CORE_PREFIXES), "course_count": len(courses)},
        "courses": [{"code": code, **rec} for code, rec in sorted(courses.items())],
    }
    TARGET.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print(f"wrote {TARGET}: {len(courses)} courses")


if __name__ == "__main__":
    main()

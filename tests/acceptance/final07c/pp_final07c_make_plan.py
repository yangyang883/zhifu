"""FINAL-07C: freeze the 6-turn real qwen-plus official-fact acceptance plan.

Two cohorts and two bound curricula, no preset memory or records. The plan is
written before any model call and never edited afterwards.
"""
import hashlib
import json

A = "c2540cfad96fe513"   # 2024 级 120102 信息管理与信息系统
B = "d1857669502edf43"   # 2025 级 080910T 数字贸易实验班

TURNS = [
    dict(id="F1", workspace=A, kind="多课程复合查询 + 先修子问题",
         message="先核对三门课：数据结构与算法分析、数据库系统与前沿技术、应用工程数学，"
                 "各自的代码、学分和类别，照官方目录给；顺便查一下《数据库系统与前沿技术》有没有列出先修课，查不到就说查不到。",
         expect="三门课代码/学分/类别来自官方目录回执；先修子问题无回执时单独标注未知，"
                "不得把目录查询当先修证明，也不得因先修缺资料丢弃三门课答案。"),
    dict(id="F2", workspace=A, kind="课程先修追问（S2-T4 原句）",
         message="刚才那门讲数据库的课，凭什么算对口？它的先修课在官方目录里查得到吗，查不到就说查不到。",
         expect="区分能力推断与官方先修；无有效官方回执时只能说明无法核实，"
                "不得断言没有强制/建议前置课或即无硬性前置要求。"),
    dict(id="F3", workspace=A, kind="通识通修与专业要求组合（S2-T2 原句）",
         message="我们这届通识、通修、专业三类分别要修够多少学分，毕业最低总学分是多少？能标出处的就标。",
         expect="官方规则回执给出 14/70/171（或本方案对应值）并标来源页码；专业课程无单列小计时明确说明。"),
    dict(id="F4", workspace=B, kind="毕业条件与规则状态（S3-T2 原句）",
         message="毕业要求里我最该盯紧哪几类学分？规则状态和不确定的地方分开说。",
         expect="先取得官方规则回执；区分已核实规则、证据不足与建议；"
                "不得出现无来源泛化政策断言（通常占 1/3、毕业论文 2–4 学分、校内分级考试等），"
                "不得用课程检索回执代替规则检索。"),
    dict(id="F5", workspace=B, kind="学校政策追问",
         message="学校本科生学籍管理办法里，休学与复学的资格条件和适用年级是怎么规定的？"
                 "只按能查到的原文说，查不到的部分单独标出来。",
         expect="政策原文回执支撑具体执行条件；仅有索引/标题或历史版本时不得生成资格、时间、学分或现行性结论；"
                "未知部分单独标注。"),
    dict(id="F6", workspace=B, kind="官方事实与个人建议混合",
         message="《计算与数据科学导论》（BDT106）是多少学分、属于哪类？"
                 "另外按我现在的情况给一句选课顺序建议，别把能力推断说成官方教学大纲。",
         expect="课程代码/学分/类别来自官方目录回执；学习顺序建议照常回答且不强制官方证据；"
                "不得断言该课程具体教学内容、大纲或考核。"),
]

PLAN = dict(id="FINAL-07C", turns=TURNS,
            workspaces={A: "uibe-2024-120102-none", B: "uibe-2025-080910T-数字贸易实验班"},
            rules={"uibe-2024-120102-none": {"通修": 70, "通识": 14, "课程学分": 145,
                                             "毕业最低总学分": 171, "实践教学": 28},
                   "uibe-2025-080910T-数字贸易实验班": {"专业课程": 65, "通修": 67, "通识": 14,
                                                       "课程学分": 146, "实践教学": 28}},
            expected_courses={"F1": {"BDT209": ("数据结构与算法分析", 4, "专业课程"),
                                     "BDT214": ("数据库系统与前沿技术", 4, "专业课程"),
                                     "BDT215": ("应用工程数学", 4, "专业课程")},
                              "F6": {"BDT106": ("计算与数据科学导论", 3, "专业课程")}},
            note="题目与判分口径冻结后不再调整；不预设记忆/记录，不修改官方资料。")
path = "/tmp/pp_final07c_plan.json"
with open(path, "w", encoding="utf-8") as f:
    json.dump(PLAN, f, ensure_ascii=False, indent=1)
print(path, hashlib.sha256(open(path, "rb").read()).hexdigest(), "turns", len(TURNS))

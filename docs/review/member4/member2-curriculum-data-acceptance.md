# 组员 2 培养方案数据交付验收（组员 4）

## 1. 验收范围

- **验收角色**：组员 4（规划求解工程师，负责 `planning/` 模块）
- **被验收分支与提交**：
  1. `origin/data/curriculum-dictionary`：`968ec86a8adbab2ea6858503414b3644ac9f88e7`（简写 `968ec86`，提交时间 `2026-12-06 01:07:00 +0800`，新增 `data/curriculum_dictionary.json`、`data/curriculum_dictionary.review.json`、`scripts/import_curriculum_dictionary.py`）
  2. `origin/data/curriculum-typo-fix`：`b1fa4f0349f089d23f9ebcb9143ae72d475dded5`（简写 `b1fa4f0`，提交时间 `2026-12-06 01:25:44 +0800`，修正日语专业代码笔误 `050205 -> 050207`）
  3. `origin/main` / `origin/docs/curriculum-delivery`：`25f5185ce9d8d30595cbc452b2bdaa233cdfd9e3`（简写 `25f5185`，提交时间 `2026-12-06 01:31:36 +0800`，新增 `docs/curriculum-dictionary-delivery.md`）
  4. `origin/data/course-prereq-sample`：`5e9879019f3f749825f600b5f15ba015c3855ad8`（简写 `5e98790`，父提交 `1cdbe9b`，提交时间 `2026-12-06 02:37:44 +0800`，新增 `data/course_prereq.sample.json`、`scripts/extract_course_prereq.py`，修改 `requirements.txt` 加入 `pymupdf>=1.24,<3`）
- **原始语料基线**：`c6e918b`（`2026-12-05 15:14:24 +0800`），`data/curriculum-source/` 下 45 份对外经济贸易大学教务处 2024/2025 级培养方案 PDF 原件及提取文本（来源见 `data/curriculum-source/SOURCE.json`）。

---

## 2. 需求逐条对照表（对照 D1 评审第 5 节数据需求）

| 序号 | 规划侧数据需求 | 验收结论 | 证据（文件路径与真实记录样例） |
| --- | --- | --- | --- |
| 1 | **五字段培养方案键**：`cohort`（2024/2025）、`major_code`、`program_track`（无方向填 `none`）、`curriculum_id`、`curriculum_version`；覆盖全部专业/方向且无冲突 | **部分达标** | **已满足部分**：`data/curriculum_dictionary.json`（`b1fa4f0`）已提供 `cohort`、`major_code`、`program_track` 三字段，且 `sentinel_track` 为 `"none"`，覆盖全部 29 份学院本科培养方案文本（2024 届 14 份、2025 届 15 份），共 136 组记录（2024 届 50 个专业代码/68 组；2025 届 53 个专业代码/68 组）。经 `b1fa4f0` 修正日语专业代码笔误（`050205 -> 050207`）后，`data/curriculum_dictionary.review.json` 中 `"conflicts": []`（冲突清零），`source_fixes` 保留 2 条修正留痕。<br>**样例（`data/curriculum_dictionary.json`）**：<br>`{"major_code": "080910T", "label": "数据科学与大数据技术", "tracks": ["none", "数字贸易实验班"]}`；`{"major_code": "050207", "label": "日语", "tracks": ["none"]}`。<br>**缺口**：缺失 `curriculum_id` 与 `curriculum_version` 两字段（`docs/curriculum-dictionary-delivery.md` 第三、八节已注明未生成），尚不能直接构成契约五字段 `CurriculumKey`。 |
| 2 | **课程目录**：`course_code`、`course_name`、`credits`、`course_group`、`curriculum_id`、`evidence_state`（`VERIFIED`/`PARTIAL`/`PENDING`）、`source_ref`（精确到文件与页码）、`is_simulated` | **部分达标** | **已满足部分**：`data/course_prereq.sample.json`（`5e98790`）抽取了 2024 届英语学院 176 门、2025 届英语学院 114 门真实课程的 `course_code` 与 `course_name`（无空课程名），且为 12 条 `HAS_PREREQ` 记录定位了 PDF 页码（无 `page: null`）。<br>**样例（`data/course_prereq.sample.json` 2024 届）**：<br>`{"course_code": "ENG183", "course_name": "综合商务英语（一）", "prereq_status": "UNMENTIONED", "required_courses": null, "evidence_state": "PENDING", "evidence": null}`<br>**缺口**：<br>1. 缺少 `credits`（学分，规划求解硬/软学分计算强依赖）；<br>2. 缺少 `course_group`（课程组/模块）；<br>3. 缺少 `curriculum_id`（样例按学院汇总，未拆分到具体专业/方向方案）；<br>4. 缺少 `is_simulated` 显式字段；<br>5. 278 条 `UNMENTIONED` 课程的 `evidence` 为 `null`（缺少课程目录条目自身的文件+页码 `source_ref`），且 `evidence_state` 仅表达先修状态，未区分“课程目录本身已核实”与“先修关系待核实”。 |
| 3 | **先修规则**：`rule_id`、`course_code`、`required_courses`、`curriculum_id`、`evidence_state`、`source_ref`；明确无先修须有 `required_courses=[]` + `VERIFIED`，未核实须标 `PARTIAL`/`PENDING` 不冒充无先修 | **部分达标** | **已满足部分**：`data/course_prereq.sample.json` 严格避免了将未提及课程冒充无先修——170 条（2024）+ 108 条（2025）未提及先修的课程均标记为 `prereq_status="UNMENTIONED"`、`required_courses=null`、`evidence_state="PENDING"`，未错误生成 `[] + VERIFIED`；已提取的 6+6 条有先修记录标记为 `HAS_PREREQ` + `VERIFIED` 并带 PDF 页码与文本行号。<br>**样例（`data/course_prereq.sample.json` 2024 届）**：<br>`{"course_code": "ENG184", "course_name": "综合商务英语（二）", "prereq_status": "HAS_PREREQ", "required_courses": ["ENG183"], "evidence_state": "VERIFIED", "evidence": {"source_file": "2024/07_英语学院本科培养方案.txt", "page": 6, "line": 254}}`<br>**缺口与缺陷**：<br>1. **数据准确性缺陷（跨行截断）**：`scripts/extract_course_prereq.py` 仅按单行正则匹配 `RX_PREREQ`，导致跨行书写的 `ENG186《综合商务英语（四）》` 在 2024 届（`L970-L971`）与 2025 届（`L803-L804`）均漏抽了次行的 `ENG185《综合商务英语（三）》`，错误输出 `"required_courses": ["ENG183", "ENG184"]` 且仍标记 `"evidence_state": "VERIFIED"`；<br>2. 缺少 `rule_id` 与 `curriculum_id`（以及完整五字段 `curriculum` 键）；<br>3. 证据结构 `evidence.source_file` 指向 `.txt` 而非 PDF 原件，且缺少原文摘录 `excerpt`，与组员 3 `StagedCurriculumRepository` / `prerequisite_input` 所需的 `evidence.file` + `evidence.page` + `evidence.excerpt` 字段尚未对齐；<br>4. `EXPLICIT_NONE`（明确无先修 -> `required_courses=[]` 且 `evidence_state="VERIFIED"`）在当前语料为 0 条，脚本仅在注释和统计字段中预留，尚未编写识别与输出逻辑。 |
| 4 | **教学班上课时间**：是否提供（未提供属预期内，允许为空） | **未提供（符合预期）** | 已核查上述四个交付分支全部数据与脚本文件，均未包含教学班（`Offering`）或上课时间（`TimeSlot`）数据。此项允许为空；规划侧对无上课时间数据的课程按既定规则标为 `UNKNOWN`，不虚构排课。 |
| 5 | **已修课程三态**：数据侧是否有承载修读状态（`PASSED`/`FAILED`/`IN_PROGRESS`）的结构或约定 | **不达标** | 核查 `scripts/import_curriculum_dictionary.py`（SQLite 表 `curriculum_program`）、`data/curriculum_dictionary.json`、`docs/curriculum-dictionary-delivery.md`、`scripts/extract_course_prereq.py`、`data/course_prereq.sample.json`，均未包含学生已修课程记录或修读状态三态（`PASSED`/`FAILED`/`IN_PROGRESS`）的数据结构与字段约定。（注：当前 `CompletedCourseRecord` 与数据库 `course_records` 表由组员 3 在 `contracts-v3.0-rc3` 中定义；需组员 2 与组员 3 书面明确课程代码口径一致性及职责边界。） |

---

## 3. 数据真实性与脚本实跑验证

### 3.1 数据来源真实性核查

- **结论**：**真实官方来源（非模拟数据）**。
- **依据**：`data/curriculum-source/SOURCE.json` 记录了 2024 级与 2025 级对外经济贸易大学教务处官网培养方案来源页（45 份文本型 PDF 及提取文本，合计 47.8 MB）；`data/curriculum_dictionary.json` 与 `data/course_prereq.sample.json` 均由脚本直接从 `data/curriculum-source/text/` 抽取生成。但数据文件本身尚未补充 `is_simulated: false` 字段以便下游统一判别。

### 3.2 导入与抽取脚本实跑结果

1. **`scripts/import_curriculum_dictionary.py --dry-run`（仅依赖 Python 标准库，已实跑）**：
   - 执行命令：`D:\anaconda3\python.exe scripts/import_curriculum_dictionary.py --dry-run`
   - 运行结果：退出码 `0`，与入库文件完全一致（`git status` 无任何变更）。
   - 真实输出摘录：
     ```text
     专业/方向记录 : 136（按 cohort+major_code+program_track 去重）
       2024 届     : 50 个专业代码，68 个组合，29 个无方向
       2025 届     : 53 个专业代码，68 个组合，34 个无方向
     字典 JSON     : data\curriculum_dictionary.json
     原文笔误修正  : 2 条（见 review.json -> source_fixes）
     待人工核对    : 0 组同码不同专业 -> data\curriculum_dictionary.review.json
     dry-run，未写数据库
     ```
2. **`scripts/extract_course_prereq.py`（未运行）**：
   - 未运行原因：该脚本依赖 `pymupdf`（`requirements.txt` 新增 `pymupdf>=1.24,<3`），经检查本机 `D:\anaconda3\python.exe` 未安装 `pymupdf`/`fitz`，且本次验收禁止安装新依赖，故未执行，仅完成代码静态审查与对已提交产物 `data/course_prereq.sample.json` 及源文本的交叉核验。

---

## 4. 样例覆盖范围与全量覆盖缺口

1. **当前样例覆盖范围**：
   - 专业/方向字典已覆盖全部 29 份学院本科培养方案（含 2024 届信息学院 `09_信息学院本科培养方案.txt` 与 2025 届人工智能与数据科学学院 `09_人工智能与数据科学学院本科培养方案.txt` 的专业条目，如 `071203T 数据科学`、`080717T 人工智能`、`080910T 数据科学与大数据技术`）。
   - 课程目录与先修抽取样例（`data/course_prereq.sample.json`）**仅覆盖 2 份英语学院文件**（`2024/07_英语学院本科培养方案.txt`、`2025/06_英语学院本科培养方案.txt`），且未按英语学院下属 3 个专业（`050201 英语`、`050261 翻译`、`050262 商务英语`）拆分方案归属。
2. **距智数学院（人工智能与数据科学学院）等全量覆盖还差什么**：
   - **学院覆盖缺口**：除英语学院外，尚有 **27 份**学院本科培养方案（含 2024 届信息学院 500 行课程代码、2025 届人工智能与数据科学学院 611 行课程代码、国际经济贸易学院、中国金融学院等）及通识通修培养方案未抽取课程目录。
   - **先修表达差异缺口**：对全部 29 份学院本科培养方案文本做关键词扫描，仅 **4 份文件**正文出现“先修/前置/先行”字样（`2024/07_英语学院` 59 行、`2025/06_英语学院` 47 行、`2024/13_中国语言文学学院` 2 行、`2025/11_国际关系学院` 1 行），其余 **25 份文件（含 2024 信息学院与 2025 人工智能与数据科学学院）正文完全未出现上述关键词**。这意味着全量推进时，绝大多数课程的先修关系在培养方案文本中均属“未提及（`PENDING`）”，需要组员 2 与教务/规则口径明确：哪些课程可凭官方来源人工确认并标注 `EXPLICIT_NONE`（`required_courses=[]` + `VERIFIED`），哪些必须保持 `PENDING`。
   - **字段与 Schema 缺口**：尚缺 `curriculum_id`/`curriculum_version`、`credits`、`course_group`、`rule_id`、`is_simulated`、课程条目级 `source_ref` 与原文摘录 `excerpt`，且尚未对接组员 3 `backend/app/db/importer.py` 要求的正式暂存包（`curricula[].courses` + `curricula[].prerequisites`）格式。

---

## 5. 给组员 2 的整改/补齐清单（可直接转发）

### P0（阻断规划联调，须优先修复）

1. **修复 `ENG186` 先修跨行截断缺陷**：`scripts/extract_course_prereq.py` 需支持多行句子拼接至句号 `。` 再正则抽取，避免 `2024/07_英语学院`（`L970-L971`）与 `2025/06_英语学院`（`L803-L804`）中 `ENG186` 漏抽 `ENG185` 却仍标 `VERIFIED`。
2. **补齐课程学分 `credits` 与课程组 `course_group`**：规划求解器校验学分上下限与软约束打分强依赖 `credits`，且课程目录须按具体专业/方向方案拆分并携带完整五字段键（或至少 `curriculum_id`），不能只按学院合并。
3. **协同组员 3 分配并回填 `curriculum_id` 与 `curriculum_version`**：在 `data/curriculum_dictionary.json` 及后续课程/先修产物中形成完整的五字段 `CurriculumKey`（`cohort`、`major_code`、`program_track`、`curriculum_id`、`curriculum_version`）。

### P1（对齐公共契约 `contracts-v3.0-rc3` 与规划适配层）

4. **先修规则结构对齐暂存包契约**：为每条先修规则补齐 `rule_id`、`curriculum`（五字段键）、`source_ref`/PDF 原件名（`.pdf` 而非 `.txt`）、`page`、`excerpt`（原文摘录），并明确 `UNMENTIONED`/`PENDING` 记录在导入暂存库时的表示规范（避免 `required_courses: null` 与规划模型列表类型冲突）。
5. **落实 `EXPLICIT_NONE` 识别与输出路径**：在抽取脚本和人工核验流程中实现“官方明确表述无先修 -> `required_courses: []` 且 `evidence_state: "VERIFIED"`”的生成逻辑；对未提及先修的 25 个学院（含智数学院）继续严格保持 `PENDING`，不得冒充无先修。
6. **区分课程目录与先修规则的 `evidence_state` 并补 `is_simulated`**：为课程目录条目单独记录出处页码 `source_ref`、目录自身的 `evidence_state` 以及显式 `is_simulated: false`。

### P2（全量扩展与接口边界明确）

7. **优先扩展智数学院（2025 人工智能与数据科学学院 / 2024 信息学院）等核心演示学院**：将课程目录与先修抽取从英语学院样例推广至智数学院及金融/经贸等重点学院，并输出符合组员 3 `import_bundle` 规范的 JSON 交付包。
8. **明确已修课程三态的跨组边界**：与组员 3 书面确认学生已修课程三态（`PASSED`/`FAILED`/`IN_PROGRESS`）由数据库层承载，同时保证培养方案课程目录的 `course_code` 编码规范与修读记录表完全一致。

---

## 6. 总体结论

**总体结论：有条件通过（专业/方向字典达标可用，课程与先修交付尚不满足规划联调条件）**

- **专业/方向字典（`968ec86` -> `b1fa4f0` -> `25f5185`）**：**有条件通过**。来源真实、136 组覆盖全部 29 份学院本科培养方案、日语代码笔误已修正且冲突清零、`--dry-run` 复现一致；待与组员 3 补齐 `curriculum_id` 与 `curriculum_version` 后即可用于完整五字段键匹配。
- **课程目录与先修样例（`5e98790`）**：**不通过（仅原型验证态）**。虽已落实“未提及标 `PENDING` 不冒充无先修”与 PDF 页码定位思路，但仅覆盖英语学院、缺失规划必需字段（`credits`、`course_group`、`curriculum_id`、`rule_id`、`is_simulated`），且存在 `ENG186` 跨行漏抽 `ENG185` 却标 `VERIFIED` 的准确性缺陷，须按第 5 节 P0/P1 清单整改后再行联调验收。

# 组员 2 先修数据 Phase 1 修复验收结论（组员 4）

## 1. 验收范围与依据

- **验收角色**：组员 4（规划求解模块 `planning/` 负责人）
- **被验收对象**：
  - 分支：`origin/fix/course-prereq-p0`
  - 顶端提交：`4ad6fde555f115810cbb1176dc06f3ed0c4ab76d`（简写 `4ad6fde`，作者 `Pawprint-Lee`，提交时间 `2026-12-06 19:14:09 +0800`，提交信息：`fix(课程先修): 修复 ENG186 先修污染与 2025 学分学时错位 (Phase 1)`）
  - 父提交：`5e9879019f3f749825f600b5f15ba015c3855ad8`（简写 `5e98790`，`origin/data/course-prereq-sample`，提交时间 `2026-12-06 02:37:44 +0800`）
  - 改动范围：仅 2 个文件（`git diff --stat 5e98790 4ad6fde`）：
    - `data/course_prereq.sample.json`（扩充至 6 个英语学院培养方案、641 门课程、34 条先修规则）
    - `scripts/extract_course_prereq.py`（约 500 行重构，总计 `+15740 / -1366`）
- **验收依据**：
  1. 前次验收文档：`origin/review/member4-acceptance:docs/review/member4/member2-curriculum-data-acceptance.md`
  2. D01 契约评审第 5 节对组员 2 数据需求：`origin/review/member4-acceptance:docs/handoff/d01/member4-d01-contracts.md`
  3. 我方契约与规划求解基线：主工作树 `feature/member4-planning`（`c08a503`）中的 `backend/app/contracts/v3.py`、`planning/contracts.py`、`planning/adapter.py`、`planning/hard_rules.py`、`planning/solver.py`（经比对，`4ad6fde` 与 `c08a503` 的 `backend/` 目录无差异）
  4. 同分支 RC3 暂存导入模型：`4ad6fde` 树中的 `backend/app/db/import_validation.py`（`ImportBundle`）
  5. 官方源文本基线（因 `4ad6fde` 分支树不含 `data/curriculum-source/`，通过 `git show origin/data/uibe-curriculum-2024-2025:<路径>` 只读提取）：
     - `data/curriculum-source/text/2024/07_英语学院本科培养方案.txt`（6373 行）
     - `data/curriculum-source/text/2025/06_英语学院本科培养方案.txt`（4941 行）
- **验收环境与边界**：
  - Windows PowerShell 7，`D:\anaconda3\python.exe`（Python 3.13.5），运行前显式执行 `$env:PYTHONNOUSERSITE=''`，不安装任何新依赖。
  - 主工作树全程只读；所有叠加测试与兼容性实测均在独立临时工作树（`..\zhifu-m2-phase1`，分离头指针 `4ad6fde`）完成并在验后清理。
  - 经检查本机环境 `{'pymupdf': False, 'fitz': False, 'ruff': False}`，且 `4ad6fde` 树不含 PDF 原件，故 `scripts/extract_course_prereq.py` **未实际运行**，仅执行静态代码走查与产物/源文本交叉核验。

---

## 2. 逐项核验结论

### 2.1 P0 修复核验：`ENG186` 跨行漏抽 `ENG185` 与分页吞表污染

**结论：通过（已修复，6/6 个英语学院方案均与官方源 TXT 一致）**

1. **产物核查（`data/course_prereq.sample.json`）**：
   - 本次将英语学院拆分到 2024/2025 两届共 6 个专业方案：`050201`（英语）、`050261`（翻译）、`050262`（商务英语）。
   - 全部 6 个方案中 `courses[]` 与 `prerequisites[]` 的 `ENG186` 条目均统一为：
     - `required_courses`: `["ENG183", "ENG184", "ENG185"]`
     - `prereq_evidence_state` / `prerequisites[].evidence_state`: `"VERIFIED"`
     - 证据对象同时包含 PDF 路径（`file`）、PDF 页码（`page`，均非空）、完整拼接摘录（`excerpt`）、TXT 路径（`txt_file`）与 TXT 行号（`txt_line`）。
2. **源 TXT 交叉核对**：

| 培养方案（`curriculum_id`） | JSON `required_courses` | JSON `prereq_evidence`（PDF 页码 / TXT 行号） | 源 TXT 原文（`origin/data/uibe-curriculum-2024-2025`） | 核对结论 |
| --- | --- | --- | --- | --- |
| `uibe-2024-050201-none`（英语） | `["ENG183", "ENG184", "ENG185"]` | `2024/07_英语学院本科培养方案.pdf#page=13` / `L970` | `L970`: `52 修读ENG186《综合商务英语（四）》需先修ENG183《综合商务英语（一）》、ENG184《综合商务英语（二）》和`<br>`L971`: `ENG185《综合商务英语（三）》。 ` | **一致，无多余污染** |
| `uibe-2025-050201-none`（英语） | `["ENG183", "ENG184", "ENG185"]` | `2025/06_英语学院本科培养方案.pdf#page=13` / `L803` | `L803`: `43 修读ENG186《综合商务英语（四）》需先修ENG183《综合商务英语（一）》、ENG184《综合商务英语（二）》和`<br>`L804`: `ENG185《综合商务英语（三）》。` | **一致，无多余污染** |
| `uibe-2024-050261-none`（翻译） | `["ENG183", "ENG184", "ENG185"]` | `2024/07_英语学院本科培养方案.pdf#page=24` / `L2695` | `L2695-L2696`：`72 修读ENG186《综合商务英语（四）》需先修ENG183…、ENG184…和` + `ENG185《综合商务英语（三）》。` | **一致，无多余污染** |
| `uibe-2024-050262-none`（商务英语） | `["ENG183", "ENG184", "ENG185"]` | `2024/07_英语学院本科培养方案.pdf#page=35` / `L4132` | `L4132-L4133`：`89 修读ENG186《综合商务英语（四）》需先修ENG183…、ENG184…和` + `ENG185《综合商务英语（三）》。` | **一致，无多余污染** |
| `uibe-2025-050261-none`（翻译） | `["ENG183", "ENG184", "ENG185"]` | `2025/06_英语学院本科培养方案.pdf#page=24` / `L2451` | `L2451-L2452`：`63 修读ENG186《综合商务英语（四）》需先修ENG183…、ENG184…和` + `ENG185《综合商务英语（三）》。` | **一致，无多余污染** |
| `uibe-2025-050262-none`（商务英语） | `["ENG183", "ENG184", "ENG185"]` | `2025/06_英语学院本科培养方案.pdf#page=35` / `L3851` | `L3851-L3852`：`80 修读ENG186《综合商务英语（四）》需先修ENG183…、ENG184…和` + `ENG185《综合商务英语（三）》。` | **一致，无多余污染** |

3. **边界拦截复核**：2024 原文 `L1768` 存在分页断行（`66 修读ENG186...和` 后接空行、`354`、`类别`），脚本通过 `_is_prereq_boundary` 及时终止拼接，未把后续课程表吞入 `ENG186` 先修列表；全部 34 条先修规则页码均非空，全部 607 条 `UNMENTIONED` 课程维持 `required_courses=null`、`prereq_evidence_state="PENDING"`，未冒充无先修。

---

### 2.2 “2025 学分学时错位”修复核验（含全量抽检发现）

**结论：主课程表学分学时错位修复通过；但抽检暴露实验课程表（2 列数字）`hours`/`suggested_term` 错位等 3 项次生质量缺陷**

从 2025 届 3 个英语学院方案抽取 8 门代表性课程（含 `ENG186`、带泄漏脚注序号行、普通 3 列数字行及实验课程表 2 列数字行）与 `2025/06_英语学院本科培养方案.txt` 逐行核对：

| 方案 | 课程代码 / 名称 | JSON 抽取（`credits` / `hours` / `suggested_term`） | 源 TXT 对应行（`2025/06_英语学院本科培养方案.txt`） | 核对结论 |
| --- | --- | --- | --- | --- |
| `2025-050201` | `ENG186` 综合商务英语（四） | `6.0` / `96` / `4` | `L707:ENG186` `L708:名称` `L709:43`(脚注序号) `L710:96`(学时) `L711:6`(学分) `L712:4`(学期) | **一致**（已修复旧版 `credits=96, hours=43` 错位） |
| `2025-050201` | `ENG778` 商务英语听说（二） | `2.0` / `32` / `2` | `L184:ENG778` `L185:名称` `L186:32`(脚注序号) `L187:32`(学时) `L188:2`(学分) `L189:2`(学期) | **一致**（前置脚注序号正确丢弃） |
| `2025-050201` | `ENG183` 综合商务英语（一） | `6.0` / `96` / `1` | `L153:ENG183` `L154:名称` `L155:96`(学时) `L156:6`(学分) `L157:1`(学期) | **一致** |
| `2025-050201` | `ENG773` 媒介经营与管理（英） | `2.0` / `32` / `6` | `L2022:ENG773` `L2023:名称` `L2024:32`(学时) `L2025:2`(学分) `L2026:6`(学期) | **一致** |
| `2025-050261` | `ENG184` 综合商务英语（二） | `6.0` / `96` / `2` | `L2396:ENG184` `L2397:名称` `L2398:61`(脚注序号) `L2399:96` `L2400:6` `L2401:2` | **一致**（前置脚注序号正确丢弃） |
| `2025-050261` | `HON423` 英汉对比与商务翻译 | `3.0` / `48` / `5` | `L3121:HON423` `L3122:名称` `L3123:48` `L3124:3` `L3125:5` | **一致** |
| `2025-050262` | `ENG784` 商学导论（英） | `2.0` / `32` / `4` | `L3823:ENG784` `L3824:名称` `L3825:32` `L3826:2` `L3827:4` | **一致** |
| `2025-050261` | `ENG549` 英语语音与会话 | `2.0` / `1` / `null` | `L2733-2739` 表头为 `开课学院/课程号/课程名/开课学期/学分（实验学分）`（无学时列）；`L2741:ENG549` `L2742:名称` `L2743:1`(开课学期) `L2744:2`(学分) | **不一致（次生错位）**：学分 `2.0` 碰巧正确，但“开课学期 `1`”被误填入 `hours=1`，`suggested_term=null` |

全量自动化扫描 641 门课程（0 条空/负/超 25 学分，0 条原文不存在课程，0 条空页码），同时发现以下 **3 项次生质量缺陷**：

1. **实验课程表（2 列数字）`hours`/`suggested_term` 错位（共 42 条：2024 届 21 条、2025 届 21 条）**：凡“2. 实验课程列表”中仅含“开课学期 + 学分”两列数字的课程（如 `ENG549`/`ENG847`/`ENG838`/`ENG839`/`ENG495`/`ENG531`/`ENG598`/`ENG740`/`ENG855`），均因脚本 `elif len(ints) == 2: hours_raw, credits_raw, term_val = ints[0], ints[1], None` 将开课学期 `1/2/5/6/7` 误记为 `hours` 且 `suggested_term` 为 `null`。
2. **`course_group` 大面积被断行表注残片污染**：641 门课程中存在大量截断文本作为课程组，例如 `'1 门课程）'`（102 条）、`'选修课'`（89 条）、`'修1 门课程）'`（73 条）、`'课程）'`（68 条）、`'门课程）'`（42 条）、`'必修课'`（25 条）、`'（实验学分）'`（12 条）、`'选修4 学分90'`（4 条）等。这会直接影响规划侧 D5 软约束 `preferred_course_groups` 偏好匹配。
3. **非首专业 `catalog_evidence.page` 跨专业串页（共 187 组）**：因 `find_page(pdf_lines, excerpt)` 每次都从 PDF 首页检索单行课程代码（如 `"ENG186"`），导致翻译（`050261`）和商务英语（`050262`）中的同名课程目录页码全部回指首专业英语（`050201`）所在页（例如 `uibe-2025-050262-none` 的 `ENG186` 位于 `txt_line=3809`，其 `prereq_evidence.page=35`，但 `catalog_evidence.page` 却为 `13`）。

---

### 2.3 与我方规划契约的兼容性实测

在临时工作树覆盖主工作树 `planning/`、`tests/planning/`、`tests/test_contracts_rc3.py`、`eval/` 后，运行一次性脚本 `_tmp_compat_check.py` 逐项验证：

1. **五字段 `CurriculumKey` 逐字段匹配**：
   - 6/6 个方案的 `cur["key"]` 全部通过 `backend.app.contracts.v3.CurriculumKey.model_validate`（`extra="forbid"`）。
   - 字段集合精确匹配 `['cohort', 'major_code', 'program_track', 'curriculum_id', 'curriculum_version']`，类型与取值合法（`cohort` 为整数 `2024`/`2025`，`program_track` 为 `"none"`）。
2. **`curriculum_id` / `curriculum_version` 为 provisional 的实际影响**：
   - 结构校验阶段可以通过；但规划模块 `planning/validators.py::validate_plan_input` 与 `planning/adapter.py::verify_result_ownership` 对五字段键执行**全等强校验**。
   - 实测将外层可信上下文的 `curriculum_version` 设为 `'2025-v1'`（而产物为 `'1'`）时，`verify_result_ownership` 立即抛出 `OwnershipMismatchError` 拒绝导出。因此，在组员 2 与组员 3 冻结最终 `curriculum_id`/`curriculum_version` 并同步至字典前，**不能直接进入正式跨模块联调**。
3. **`evidence_state` 词表一致性**：
   - **完全一致**。产物中出现的 `curricula[].coverage`（`['PARTIAL']`）、`courses[].catalog_evidence_state`（`['VERIFIED']`）、`courses[].prereq_evidence_state`（`['PENDING', 'VERIFIED']`）、`prerequisites[].evidence_state`（`['VERIFIED']`）全部是我方 `EvidenceState` / `CoverageStatus`（`Literal["VERIFIED", "PARTIAL", "PENDING"]`）的子集，且已区分目录与先修两层证据状态。
4. **字段级差异清单（不可直接反序列化，须经桥接/转换）**：
   - **直接传入 `planning.contracts.Course`（`extra="forbid"`）**：失败。
     - 缺失必填字段：`curriculum_id`（位于父级 `curricula[].key`，未下沉到单条课程）；
     - 字段名差异：`catalog_evidence_state` vs `evidence_state`、`catalog_evidence` 对象 vs `source_ref: str | None`；
     - 额外禁止字段（10 个）：`hours`、`suggested_term`、`course_note`、`catalog_evidence_state`、`catalog_evidence`、`prereq_status`、`required_courses`、`prereq_evidence_state`、`prereq_evidence`、`rule_id`。
   - **直接传入 `planning.contracts.PrerequisiteRule`（`extra="forbid"`）**：失败。
     - 缺失必填字段：`curriculum_id`（位于父级 `curricula[].key`）；
     - 额外禁止字段：`evidence` 对象（需拼装为 `source_ref = "{file}#page={page}"`）。
   - **直接传入 `planning.adapter.prerequisite_input`**：单条 `prerequisites[]` 记录缺少 `curriculum: CurriculumKey` 属性，需附挂父级 `cur["key"]` 才可通过归属校验。
   - **直接传入同分支 RC3 `backend.app.db.import_validation.ImportBundle`**：失败（共 `10495` 处错误），主要结构差异如下：
     - 顶层：`schema_version` 为 `"contracts-v3.0-rc3-candidate"` 而非 `Literal[1]`；缺 `kind`（`"official"`/`"synthetic"`）；多 `is_simulated`、`generated_by`、`note`；
     - `sources[]`：多 `source_id`、`txt_file`、`cohort`；
     - `curricula[]`：缺方案级 `evidence`；多 `course_count`、`is_simulated`、`prereq_coverage`；
     - `curricula[].courses[]`：字段名为 `course_code`/`course_name`/`course_group` 而非 `code`/`name`/`category`；缺 `evidence`，多 11 个扩展字段；
     - `curricula[].prerequisites[]`：缺每条规则上的 `curriculum` 五字段键；`evidence` 缺 `extraction`/`verification`，多 `source_id`/`txt_file`/`txt_line`。
   - **跨方案 `rule_id` 重复**：12 个 `rule_id`（如 `prereq-2024-ENG186`、`prereq-2025-ENG186`）在同届 3 个专业间完全相同（因格式未含 `major_code`/`program_track`），在统一先修规则表或跨方案调试中存在 ID 冲突风险。
5. **桥接映射与 `planning.solver.solve` 端到端实测**：
   - 引用完整性：全部 6 个方案的 34 条 `prerequisites[]` 规则所涉 `course_code` 与 `required_courses` 均存在于对应方案的 `courses[]` 中（`missing_course_refs=[]`）。
   - 经薄桥接层补全 `curriculum_id`/`curriculum` 与 `source_ref` 后，全部 641 门课程与 34 条先修规则无损映射并通过 `planning.adapter.prerequisite_input`，且在 `uibe-2025-050201-none` 上成功跑通 `planning.solver.solve` 与 `v3.PlanningResultPayload` 导出：
     - **Case A（P0 回归验证）**：已修 `ENG183` + `ENG184`（缺 `ENG185`），必选 `ENG186` → 求解器正确判定 `PREREQUISITE_MET=FAIL`、`solve.status=UNSAT`，明确报错缺 `ENG185` 并溯源至 `2025/06_英语学院本科培养方案.pdf#page=13`。
     - **Case B（正常求解与诚实 `UNKNOWN`）**：已修 `ENG183`/`ENG184`/`ENG185`（`VERIFIED`/`PASSED`），待选 `["ENG186", "ENG775", "ENG777"]`、目标 8.0 学分 → `solve.status=OK`，返回 2 个 8.0 学分有效方案（`['ENG186', 'ENG775']`、`['ENG186', 'ENG777']`），`ENG186` 先修通过，未提及先修的 `ENG775`/`ENG777` 与缺失教学班均如实标为 `UNKNOWN`（`has_unknown=True, unknown_count=2`），并顺利导出 `PlanningResultPayload(planning_status='OK', is_simulated=False)`。
6. **我方全量测试在组员 2 分支环境的兼容性**：
   - 在临时工作树复跑 `tests/planning` + `tests/test_contracts_rc3.py`：**`94 passed in 18.23s`**；`eval/run_planner_eval.py`：**`14/14` 全部通过**。

---

### 2.4 遗留缺口逐项复核表

对照前次验收文档（`member2-curriculum-data-acceptance.md`）与 D01 评审第 5 节：

| 序号 | 遗留缺口项 | 当前状态 | 核验依据与证据 |
| --- | --- | --- | --- |
| 1 | 专业/方向字典补齐 `curriculum_id` 与 `curriculum_version` | **未解决** | `git diff --stat 5e98790 4ad6fde` 仅改动 `data/course_prereq.sample.json` 与 `scripts/extract_course_prereq.py`，未修改 `data/curriculum_dictionary.json`（`origin/data/curriculum-typo-fix` 中检索 `curriculum_id` / `curriculum_version` 均为 `False`）；`sample.json` 中的 `uibe-{cohort}-{major}-{track}` / `"1"` 为 provisional 占位，尚未与组员 3 冻结。 |
| 2 | 智数学院（2025 人工智能与数据科学学院 / 2024 信息学院）等非英语学院覆盖 | **未解决** | 对 `data/course_prereq.sample.json` 全文检索 `智数`、`人工智能`、`数据科学`、`信息学院`、`080910T`、`080717T`、`071203T`，计数全部为 `0`；`sources` 仍仅含英语学院 2 份文档（2024/2025）。 |
| 3 | 已修课程三态结构（`PASSED`/`FAILED`/`IN_PROGRESS`） | **未解决（边界待书面确认）** | 对 `data/course_prereq.sample.json` 检索 `PASSED`/`FAILED`/`IN_PROGRESS`/`completion_status` 计数均为 `0`，脚本亦未涉及。按 RC3 契约该结构由组员 3 `CompletedCourseRecord` 承载，但仍缺组员 2 与组员 3 关于课程代码口径一致性的书面确认。 |
| 4 | 教学班与上课时间（`Offering`/`TimeSlot`） | **未提供（允许缺失，符合预期）** | 检索 `offering`/`time_slot`/`day_of_week` 计数均为 `0`。按 D01 约定允许缺失，规划模块已实测按 `UNKNOWN` 诚实处理。 |
| 5 | `EXPLICIT_NONE`（明确无先修 -> `[]` + `VERIFIED`）识别与输出 | **部分解决** | 脚本已新增 `RX_NONE` 正则并在 `courses[]` 分支设置 `required=[]`、`prereq_evidence_state="VERIFIED"`，但代码走查发现 `scripts/extract_course_prereq.py` L399-406 **漏写了 `prereq_rules.append(...)`**，一旦后续学院语料命中明确无先修，将无法进入 `prerequisites[]`。 |
| 6 | 对齐组员 3 `ImportBundle` 正式暂存包 schema | **部分解决** | 外层已改为 `sources + curricula[]`，并补充 PDF 页码与 `excerpt`；但实测直通同分支 `ImportBundle.model_validate` 仍报 `10495` 处字段级不兼容（见 2.3 节）。 |

---

### 2.5 抽取脚本 `scripts/extract_course_prereq.py` 依赖检查与代码走查

- **运行状态**：**未运行**。原因：脚本声明依赖 `pymupdf`（L297/L358 `import pymupdf`），本机 `D:\anaconda3\python.exe` 检查结果 `{'pymupdf': False, 'fitz': False, 'ruff': False}`，且本次验收禁止安装新依赖、`4ad6fde` 树亦不含 PDF/TXT 原件。
- **代码走查结论**：
  - **有效修复**：
    1. L224-240 `_is_prereq_boundary` + L261-271 跨行拼接（至句号 `。` 停止、最多续拼 2 行、遇表头/裸课程代码/裸页码/新编号先修句即停），确已从机制上修复旧版单行正则漏抽与跨页吞表两类缺陷；
    2. L162-182 动态收集课程名后连续裸整数并取末尾 3 个为 `(hours, credits, term)`，准确规避了 2025 主课程表中 PDF 泄漏的脚注序号列导致的错位。
  - **待修代码缺陷（4 处）**：
    1. **L399-406**：`EXPLICIT_NONE` 分支未调用 `prereq_rules.append(...)`，导致明确无先修规则不会写入 `curricula[].prerequisites`；
    2. **L183-184**：`elif len(ints) == 2:` 硬编码为 `(hours_raw, credits_raw, None)`，未识别“实验课程列表”表头（列序为 `开课学期 / 学分`，无学时），造成 42 条记录 `hours`/`suggested_term` 错位；
    3. **L309-322 & L335**：`find_page(pdf_lines, excerpt)` 未向 `start` 传入当前专业块的起始页/行索引，导致非首专业 `catalog_evidence.page` 全部回指首专业页码（187 组）；
    4. **L406/L414 & L126-137**：`rule_id = f"prereq-{cohort}-{code_c}"` 未包含专业/方向，造成跨专业 `rule_id` 重复；`is_group_header` 匹配规则过宽，将表注断行残片（如 `'1 门课程）'`、`'选修课'`）误判为 `course_group`。

---

## 3. 测试与脚本实跑输出原文

### 3.1 一次性兼容性实测脚本（`_tmp_compat_check.py`，临时工作树运行后删除，未提交）

```python
"""一次性兼容性实测脚本（临时工作树运行，不提交）。

校验组员2 Phase 1 交付产物 data/course_prereq.sample.json 与我方规划契约
（backend/app/contracts/v3.py、planning/contracts.py、planning/adapter.py、
planning/solver.py）及同分支 RC3 ImportBundle schema 的兼容性。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import get_args

from pydantic import ValidationError

from backend.app.contracts.v3 import CoverageStatus, CurriculumKey
from backend.app.db.import_validation import ImportBundle
from planning.adapter import (
    OwnershipMismatchError,
    build_v3_planning_payload,
    export_plan_result,
    prerequisite_input,
    verify_result_ownership,
)
from planning.contracts import (
    CompletedCourse,
    Course,
    CurriculumContext,
    EvidenceState,
    HardConstraints,
    PlanRequest,
    PrerequisiteRule,
    SoftPreferences,
)
from planning.hard_rules import check_hard_constraints
from planning.solver import solve

SAMPLE_PATH = Path("data/course_prereq.sample.json")
data = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))

print("=== 1. CurriculumKey 五字段逐方案校验 ===")
expected_key_fields = list(CurriculumKey.model_fields.keys())
print(f"我方 CurriculumKey 字段: {expected_key_fields}")
validated_keys: dict[str, CurriculumKey] = {}
for idx, cur in enumerate(data["curricula"]):
    raw_key = cur.get("key")
    raw_fields = list(raw_key.keys()) if isinstance(raw_key, dict) else []
    try:
        ck = CurriculumKey.model_validate(raw_key)
        validated_keys[ck.curriculum_id] = ck
        print(
            f"  [{idx}] PASS | fields={raw_fields} == expected={raw_fields == expected_key_fields} | "
            f"cohort={ck.cohort} major_code={ck.major_code} program_track={ck.program_track} "
            f"curriculum_id={ck.curriculum_id} curriculum_version={ck.curriculum_version}"
        )
    except ValidationError as exc:
        print(f"  [{idx}] FAIL | {exc}")

print("\n=== 2. evidence_state 词表一致性核对 ===")
allowed_evidence = set(get_args(EvidenceState))
allowed_coverage = set(get_args(CoverageStatus))
cov_vals = {cur.get("coverage") for cur in data["curricula"]}
cat_states = {c.get("catalog_evidence_state") for cur in data["curricula"] for c in cur["courses"]}
pr_course_states = {c.get("prereq_evidence_state") for cur in data["curricula"] for c in cur["courses"]}
pr_rule_states = {p.get("evidence_state") for cur in data["curricula"] for p in cur["prerequisites"]}
print(f"我方 EvidenceState 允许词表: {sorted(allowed_evidence)}")
print(f"我方 CoverageStatus 允许词表: {sorted(allowed_coverage)}")
print(f"sample curricula[].coverage: {sorted(cov_vals)} -> subset={cov_vals <= allowed_coverage}")
print(f"sample courses[].catalog_evidence_state: {sorted(cat_states)} -> subset={cat_states <= allowed_evidence}")
print(f"sample courses[].prereq_evidence_state: {sorted(pr_course_states)} -> subset={pr_course_states <= allowed_evidence}")
print(f"sample prerequisites[].evidence_state: {sorted(pr_rule_states)} -> subset={pr_rule_states <= allowed_evidence}")

print("\n=== 3. 直接反序列化字段级差异（不经过桥接映射） ===")
sample_cur = data["curricula"][3]  # uibe-2025-050201-none
sample_course = next(c for c in sample_cur["courses"] if c["course_code"] == "ENG186")
sample_prereq = next(p for p in sample_cur["prerequisites"] if p["course_code"] == "ENG186")

print("--- 3a. 直接传入 planning.contracts.Course ---")
try:
    Course.model_validate(sample_course)
    print("  DIRECT PASS")
except ValidationError as exc:
    missing = [e["loc"][0] for e in exc.errors() if e["type"] == "missing"]
    extra = [e["loc"][0] for e in exc.errors() if e["type"] == "extra_forbidden"]
    other = [(e["loc"], e["type"], e["msg"]) for e in exc.errors() if e["type"] not in ("missing", "extra_forbidden")]
    print(f"  DIRECT FAIL | missing={missing} | extra_forbidden={extra} | other={other}")

print("--- 3b. 直接传入 planning.contracts.PrerequisiteRule ---")
try:
    PrerequisiteRule.model_validate(sample_prereq)
    print("  DIRECT PASS")
except ValidationError as exc:
    missing = [e["loc"][0] for e in exc.errors() if e["type"] == "missing"]
    extra = [e["loc"][0] for e in exc.errors() if e["type"] == "extra_forbidden"]
    other = [(e["loc"], e["type"], e["msg"]) for e in exc.errors() if e["type"] not in ("missing", "extra_forbidden")]
    print(f"  DIRECT FAIL | missing={missing} | extra_forbidden={extra} | other={other}")

print("--- 3c. 直接传入同分支 RC3 backend.app.db.import_validation.ImportBundle ---")
try:
    ImportBundle.model_validate(data)
    print("  DIRECT PASS")
except ValidationError as exc:
    print(f"  DIRECT FAIL | total_errors={exc.error_count()}")
    patterns = {}
    for err in exc.errors():
        norm_loc = tuple("*" if isinstance(x, int) else x for x in err["loc"])
        key = (norm_loc, err["type"], err["msg"])
        patterns[key] = patterns.get(key, 0) + 1
    for (loc, etype, msg), cnt in sorted(patterns.items()):
        print(f"    [{cnt}x] loc={'.'.join(map(str, loc))} | type={etype} | msg={msg}")

print("\n=== 4. 逐方案引用完整性与桥接映射（含 prerequisite_input） ===")
rule_id_owners: dict[str, list[str]] = {}
for cur in data["curricula"]:
    ck = CurriculumKey.model_validate(cur["key"])
    codes_in_catalog = {c["course_code"] for c in cur["courses"]}
    missing_refs = []
    mapped_courses = []
    for c in cur["courses"]:
        cat_ev = c.get("catalog_evidence") or {}
        src_ref = f"{cat_ev['file']}#page={cat_ev['page']}" if cat_ev.get("file") and cat_ev.get("page") else None
        mapped_courses.append(
            Course(
                course_code=c["course_code"],
                course_name=c["course_name"],
                credits=c["credits"],
                course_group=c["course_group"],
                curriculum_id=ck.curriculum_id,
                evidence_state=c["catalog_evidence_state"],
                source_ref=src_ref,
                is_simulated=c["is_simulated"],
            )
        )
    ctx_shell = CurriculumContext(
        curriculum=ck,
        catalog_evidence_state="VERIFIED" if all(c.evidence_state == "VERIFIED" for c in mapped_courses) else cur["coverage"],
        courses=mapped_courses,
        prerequisites=[],
        offerings=[],
        is_simulated=cur["is_simulated"],
    )
    staged_records = []
    for p in cur["prerequisites"]:
        rule_id_owners.setdefault(p["rule_id"], []).append(ck.curriculum_id)
        for ref_code in [p["course_code"], *p["required_courses"]]:
            if ref_code not in codes_in_catalog:
                missing_refs.append((p["rule_id"], ref_code))
        ev = p["evidence"]
        staged_records.append(
            SimpleNamespace(
                rule_id=p["rule_id"],
                curriculum=ck,
                course_code=p["course_code"],
                required_courses=p["required_courses"],
                evidence_state=p["evidence_state"],
                evidence=SimpleNamespace(file=ev["file"], page=ev["page"]),
            )
        )
    mapped_rules = prerequisite_input(staged_records, ctx_shell)
    unmentioned_nulls = sum(1 for c in cur["courses"] if c["prereq_status"] == "UNMENTIONED" and c["required_courses"] is None)
    print(
        f"  {ck.curriculum_id}: courses_mapped={len(mapped_courses)} | prereqs_mapped_via_adapter={len(mapped_rules)} | "
        f"unmentioned_null_count={unmentioned_nulls} | missing_course_refs={missing_refs}"
    )

dup_rule_ids = {rid: owners for rid, owners in rule_id_owners.items() if len(owners) > 1}
print(f"跨方案重复的 rule_id 数量: {len(dup_rule_ids)}")
for rid, owners in list(dup_rule_ids.items())[:6]:
    print(f"  {rid}: {owners}")

print("\n=== 5. 端到端规划求解实测（2025 英语专业 uibe-2025-050201-none） ===")
cur_2025_eng = data["curricula"][3]
ck_2025_eng = CurriculumKey.model_validate(cur_2025_eng["key"])
courses_2025 = [
    Course(
        course_code=c["course_code"],
        course_name=c["course_name"],
        credits=c["credits"],
        course_group=c["course_group"],
        curriculum_id=ck_2025_eng.curriculum_id,
        evidence_state=c["catalog_evidence_state"],
        source_ref=f"{c['catalog_evidence']['file']}#page={c['catalog_evidence']['page']}",
        is_simulated=c["is_simulated"],
    )
    for c in cur_2025_eng["courses"]
]
ctx_2025 = CurriculumContext(
    curriculum=ck_2025_eng,
    catalog_evidence_state="VERIFIED",
    courses=courses_2025,
    prerequisites=[],
    offerings=[],
    is_simulated=False,
)
staged_2025 = [
    SimpleNamespace(
        rule_id=p["rule_id"],
        curriculum=ck_2025_eng,
        course_code=p["course_code"],
        required_courses=p["required_courses"],
        evidence_state=p["evidence_state"],
        evidence=SimpleNamespace(file=p["evidence"]["file"], page=p["evidence"]["page"]),
    )
    for p in cur_2025_eng["prerequisites"]
]
ctx_2025 = ctx_2025.model_copy(update={"prerequisites": prerequisite_input(staged_2025, ctx_2025)})

req_a = PlanRequest(
    request_id="req-m2-phase1-case-a",
    student_id="stu-eng-001",
    curriculum=ck_2025_eng,
    completed_courses=[
        CompletedCourse(course_code="ENG183", source_type="VERIFIED", confirmed=True, completion_status="PASSED", curriculum_id=ck_2025_eng.curriculum_id),
        CompletedCourse(course_code="ENG184", source_type="VERIFIED", confirmed=True, completion_status="PASSED", curriculum_id=ck_2025_eng.curriculum_id),
    ],
    candidate_courses=["ENG186"],
    hard_constraints=HardConstraints(required_courses=["ENG186"]),
    is_simulated=False,
)
issues_a = check_hard_constraints(["ENG186"], req_a, ctx_2025)
res_a = solve(req_a, ctx_2025)
prereq_issue_a = next(i for i in issues_a if i.code == "PREREQUISITE_MET")
print(
    f"[Case A 缺 ENG185 尝试选 ENG186] solve.status={res_a.status} | valid_candidates={res_a.valid_candidate_count} | "
    f"PREREQUISITE_MET={prereq_issue_a.status} | source_ref={prereq_issue_a.source_ref} | msg={prereq_issue_a.message}"
)

req_b = PlanRequest(
    request_id="req-m2-phase1-case-b",
    student_id="stu-eng-001",
    curriculum=ck_2025_eng,
    completed_courses=[
        CompletedCourse(course_code="ENG183", source_type="VERIFIED", confirmed=True, completion_status="PASSED", curriculum_id=ck_2025_eng.curriculum_id),
        CompletedCourse(course_code="ENG184", source_type="VERIFIED", confirmed=True, completion_status="PASSED", curriculum_id=ck_2025_eng.curriculum_id),
        CompletedCourse(course_code="ENG185", source_type="VERIFIED", confirmed=True, completion_status="PASSED", curriculum_id=ck_2025_eng.curriculum_id),
    ],
    candidate_courses=["ENG186", "ENG775", "ENG777"],
    hard_constraints=HardConstraints(min_credits=6.0, max_credits=8.0, credit_bounds_is_hard=True, required_courses=["ENG186"]),
    soft_preferences=SoftPreferences(target_credits=8.0, preferred_course_groups=["学科基础"]),
    is_simulated=False,
)
res_b = solve(req_b, ctx_2025)
print(f"[Case B 修齐 ENG183/184/185 求解] solve.status={res_b.status} | valid_candidates={res_b.valid_candidate_count} | returned={len(res_b.candidates)}")
for cand in res_b.candidates:
    issue_summary = [(i.code, i.status, i.source_ref) for i in cand.hard_issues]
    print(
        f"  {cand.candidate_id}: courses={cand.course_codes} | credits={cand.total_credits} | "
        f"valid={cand.valid} | has_unknown={cand.has_unknown} (count={cand.unknown_count}) | "
        f"score={cand.soft_score_detail.total_score if cand.soft_score_detail else None} | issues={issue_summary}"
    )

exported_b = export_plan_result(res_b, expected_student_id="stu-eng-001", expected_curriculum=ck_2025_eng)
payload_b = build_v3_planning_payload(exported_b, expected_student_id="stu-eng-001", expected_curriculum=ck_2025_eng)
print(
    f"[Case B v3 契约导出] PlanningResultPayload.planning_status={payload_b.planning_status} | "
    f"is_simulated={payload_b.is_simulated} | candidates={len(payload_b.plan_candidates)} | "
    f"curriculum={payload_b.curriculum.model_dump()}"
)

outer_final_key = ck_2025_eng.model_copy(update={"curriculum_version": "2025-v1"})
try:
    verify_result_ownership(res_b, expected_student_id="stu-eng-001", expected_curriculum=outer_final_key)
    print("[Provisional 版本冲突检测] UNEXPECTED PASS")
except OwnershipMismatchError as exc:
    print(f"[Provisional 版本冲突检测] REJECTED as expected: {exc}")
```

#### 脚本实跑输出原文

命令：`Push-Location ..\zhifu-m2-phase1; $env:PYTHONNOUSERSITE=''; D:\anaconda3\python.exe _tmp_compat_check.py; Pop-Location`（退出码 `0`）

```text
=== 1. CurriculumKey 五字段逐方案校验 ===
我方 CurriculumKey 字段: ['cohort', 'major_code', 'program_track', 'curriculum_id', 'curriculum_version']
  [0] PASS | fields=['cohort', 'major_code', 'program_track', 'curriculum_id', 'curriculum_version'] == expected=True | cohort=2024 major_code=050201 program_track=none curriculum_id=uibe-2024-050201-none curriculum_version=1
  [1] PASS | fields=['cohort', 'major_code', 'program_track', 'curriculum_id', 'curriculum_version'] == expected=True | cohort=2024 major_code=050261 program_track=none curriculum_id=uibe-2024-050261-none curriculum_version=1
  [2] PASS | fields=['cohort', 'major_code', 'program_track', 'curriculum_id', 'curriculum_version'] == expected=True | cohort=2024 major_code=050262 program_track=none curriculum_id=uibe-2024-050262-none curriculum_version=1
  [3] PASS | fields=['cohort', 'major_code', 'program_track', 'curriculum_id', 'curriculum_version'] == expected=True | cohort=2025 major_code=050201 program_track=none curriculum_id=uibe-2025-050201-none curriculum_version=1
  [4] PASS | fields=['cohort', 'major_code', 'program_track', 'curriculum_id', 'curriculum_version'] == expected=True | cohort=2025 major_code=050261 program_track=none curriculum_id=uibe-2025-050261-none curriculum_version=1
  [5] PASS | fields=['cohort', 'major_code', 'program_track', 'curriculum_id', 'curriculum_version'] == expected=True | cohort=2025 major_code=050262 program_track=none curriculum_id=uibe-2025-050262-none curriculum_version=1

=== 2. evidence_state 词表一致性核对 ===
我方 EvidenceState 允许词表: ['PARTIAL', 'PENDING', 'VERIFIED']
我方 CoverageStatus 允许词表: ['PARTIAL', 'PENDING', 'VERIFIED']
sample curricula[].coverage: ['PARTIAL'] -> subset=True
sample courses[].catalog_evidence_state: ['VERIFIED'] -> subset=True
sample courses[].prereq_evidence_state: ['PENDING', 'VERIFIED'] -> subset=True
sample prerequisites[].evidence_state: ['VERIFIED'] -> subset=True

=== 3. 直接反序列化字段级差异（不经过桥接映射） ===
--- 3a. 直接传入 planning.contracts.Course ---
  DIRECT FAIL | missing=['curriculum_id'] | extra_forbidden=['hours', 'suggested_term', 'course_note', 'catalog_evidence_state', 'catalog_evidence', 'prereq_status', 'required_courses', 'prereq_evidence_state', 'prereq_evidence', 'rule_id'] | other=[]
--- 3b. 直接传入 planning.contracts.PrerequisiteRule ---
  DIRECT FAIL | missing=['curriculum_id'] | extra_forbidden=['evidence'] | other=[]
--- 3c. 直接传入同分支 RC3 backend.app.db.import_validation.ImportBundle ---
  DIRECT FAIL | total_errors=10495
    [6x] loc=curricula.*.course_count | type=extra_forbidden | msg=Extra inputs are not permitted
    [641x] loc=curricula.*.courses.*.catalog_evidence | type=extra_forbidden | msg=Extra inputs are not permitted
    [641x] loc=curricula.*.courses.*.catalog_evidence_state | type=extra_forbidden | msg=Extra inputs are not permitted
    [641x] loc=curricula.*.courses.*.code | type=missing | msg=Field required
    [641x] loc=curricula.*.courses.*.course_code | type=extra_forbidden | msg=Extra inputs are not permitted
    [641x] loc=curricula.*.courses.*.course_group | type=extra_forbidden | msg=Extra inputs are not permitted
    [641x] loc=curricula.*.courses.*.course_name | type=extra_forbidden | msg=Extra inputs are not permitted
    [641x] loc=curricula.*.courses.*.course_note | type=extra_forbidden | msg=Extra inputs are not permitted
    [641x] loc=curricula.*.courses.*.evidence | type=missing | msg=Field required
    [641x] loc=curricula.*.courses.*.hours | type=extra_forbidden | msg=Extra inputs are not permitted
    [641x] loc=curricula.*.courses.*.is_simulated | type=extra_forbidden | msg=Extra inputs are not permitted
    [641x] loc=curricula.*.courses.*.name | type=missing | msg=Field required
    [641x] loc=curricula.*.courses.*.prereq_evidence | type=extra_forbidden | msg=Extra inputs are not permitted
    [641x] loc=curricula.*.courses.*.prereq_evidence_state | type=extra_forbidden | msg=Extra inputs are not permitted
    [641x] loc=curricula.*.courses.*.prereq_status | type=extra_forbidden | msg=Extra inputs are not permitted
    [641x] loc=curricula.*.courses.*.required_courses | type=extra_forbidden | msg=Extra inputs are not permitted
    [641x] loc=curricula.*.courses.*.rule_id | type=extra_forbidden | msg=Extra inputs are not permitted
    [6x] loc=curricula.*.evidence | type=missing | msg=Field required
    [6x] loc=curricula.*.is_simulated | type=extra_forbidden | msg=Extra inputs are not permitted
    [6x] loc=curricula.*.prereq_coverage | type=extra_forbidden | msg=Extra inputs are not permitted
    [34x] loc=curricula.*.prerequisites.*.curriculum | type=missing | msg=Field required
    [34x] loc=curricula.*.prerequisites.*.evidence.extraction | type=missing | msg=Field required
    [34x] loc=curricula.*.prerequisites.*.evidence.source_id | type=extra_forbidden | msg=Extra inputs are not permitted
    [34x] loc=curricula.*.prerequisites.*.evidence.txt_file | type=extra_forbidden | msg=Extra inputs are not permitted
    [34x] loc=curricula.*.prerequisites.*.evidence.txt_line | type=extra_forbidden | msg=Extra inputs are not permitted
    [34x] loc=curricula.*.prerequisites.*.evidence.verification | type=missing | msg=Field required
    [1x] loc=generated_by | type=extra_forbidden | msg=Extra inputs are not permitted
    [1x] loc=is_simulated | type=extra_forbidden | msg=Extra inputs are not permitted
    [1x] loc=kind | type=missing | msg=Field required
    [1x] loc=note | type=extra_forbidden | msg=Extra inputs are not permitted
    [1x] loc=schema_version | type=literal_error | msg=Input should be 1
    [2x] loc=sources.*.cohort | type=extra_forbidden | msg=Extra inputs are not permitted
    [2x] loc=sources.*.source_id | type=extra_forbidden | msg=Extra inputs are not permitted
    [2x] loc=sources.*.txt_file | type=extra_forbidden | msg=Extra inputs are not permitted

=== 4. 逐方案引用完整性与桥接映射（含 prerequisite_input） ===
  uibe-2024-050201-none: courses_mapped=102 | prereqs_mapped_via_adapter=6 | unmentioned_null_count=96 | missing_course_refs=[]
  uibe-2024-050261-none: courses_mapped=99 | prereqs_mapped_via_adapter=6 | unmentioned_null_count=93 | missing_course_refs=[]
  uibe-2024-050262-none: courses_mapped=154 | prereqs_mapped_via_adapter=5 | unmentioned_null_count=149 | missing_course_refs=[]
  uibe-2025-050201-none: courses_mapped=98 | prereqs_mapped_via_adapter=6 | unmentioned_null_count=92 | missing_course_refs=[]
  uibe-2025-050261-none: courses_mapped=96 | prereqs_mapped_via_adapter=6 | unmentioned_null_count=90 | missing_course_refs=[]
  uibe-2025-050262-none: courses_mapped=92 | prereqs_mapped_via_adapter=5 | unmentioned_null_count=87 | missing_course_refs=[]
跨方案重复的 rule_id 数量: 12
  prereq-2024-ENG184: ['uibe-2024-050201-none', 'uibe-2024-050261-none', 'uibe-2024-050262-none']
  prereq-2024-ENG778: ['uibe-2024-050201-none', 'uibe-2024-050261-none', 'uibe-2024-050262-none']
  prereq-2024-ENG185: ['uibe-2024-050201-none', 'uibe-2024-050261-none', 'uibe-2024-050262-none']
  prereq-2024-ENG781: ['uibe-2024-050201-none', 'uibe-2024-050261-none', 'uibe-2024-050262-none']
  prereq-2024-ENG186: ['uibe-2024-050201-none', 'uibe-2024-050261-none', 'uibe-2024-050262-none']
  prereq-2024-ENG628: ['uibe-2024-050201-none', 'uibe-2024-050261-none']

=== 5. 端到端规划求解实测（2025 英语专业 uibe-2025-050201-none） ===
[Case A 缺 ENG185 尝试选 ENG186] solve.status=UNSAT | valid_candidates=0 | PREREQUISITE_MET=FAIL | source_ref=2025/06_英语学院本科培养方案.pdf#page=13 | msg=已核实先修约束未满足：ENG186 缺少已通过的已核实先修课：ENG185（规则 prereq-2025-ENG186）。
[Case B 修齐 ENG183/184/185 求解] solve.status=OK | valid_candidates=3 | returned=2
  req-m2-phase1-case-b-PLAN-A: courses=['ENG186', 'ENG775'] | credits=8.0 | valid=True | has_unknown=True (count=2) | score=100.0 | issues=[('COURSE_EXISTS', 'PASS', '2025/06_英语学院本科培养方案.pdf#page=13; 2025/06_英语学院本科培养方案.pdf#page=6'), ('ALREADY_COMPLETED', 'PASS', 'completed_courses:stu-eng-001'), ('PREREQUISITE_MET', 'UNKNOWN', '2025/06_英语学院本科培养方案.pdf#page=13'), ('TIME_CONFLICT', 'UNKNOWN', None), ('CREDIT_BOUNDS', 'PASS', 'request:req-m2-phase1-case-b#hard_constraints')]
  req-m2-phase1-case-b-PLAN-B: courses=['ENG186', 'ENG777'] | credits=8.0 | valid=True | has_unknown=True (count=2) | score=100.0 | issues=[('COURSE_EXISTS', 'PASS', '2025/06_英语学院本科培养方案.pdf#page=13; 2025/06_英语学院本科培养方案.pdf#page=6'), ('ALREADY_COMPLETED', 'PASS', 'completed_courses:stu-eng-001'), ('PREREQUISITE_MET', 'UNKNOWN', '2025/06_英语学院本科培养方案.pdf#page=13'), ('TIME_CONFLICT', 'UNKNOWN', None), ('CREDIT_BOUNDS', 'PASS', 'request:req-m2-phase1-case-b#hard_constraints')]
[Case B v3 契约导出] PlanningResultPayload.planning_status=OK | is_simulated=False | candidates=2 | curriculum={'cohort': 2025, 'major_code': '050201', 'program_track': 'none', 'curriculum_id': 'uibe-2025-050201-none', 'curriculum_version': '1'}
[Provisional 版本冲突检测] REJECTED as expected: 规划结果与外层上下文的培养方案键不一致：curriculum_version（结果='1'，外层='2025-v1'），已拒绝导出。
```

### 3.2 临时工作树（`4ad6fde` 叠加我方 `planning/`、`tests/`、`eval/`）测试输出原文

命令：`Push-Location ..\zhifu-m2-phase1; $env:PYTHONNOUSERSITE=''; D:\anaconda3\python.exe -m pytest tests/planning tests/test_contracts_rc3.py -q; D:\anaconda3\python.exe eval/run_planner_eval.py; Pop-Location`（退出码 `0`）

```text
........................................................................ [ 76%]
......................                                                   [100%]
94 passed in 18.23s
评测完成：共 14 条，通过 14 条，失败 0 条。
结果已写入：eval\results\solver_eval.csv
  - EVAL-01 (sim-cs-2024): PASS | status=OK, candidates=[['SIM-CS201', 'SIM-CS202'], ['SIM-CS202', 'SIM-CS203']]
  - EVAL-02 (sim-cs-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-CS201']]
  - EVAL-03 (sim-cs-2024): PASS | status=UNSAT, candidates=[]
  - EVAL-04 (sim-cs-2024): PASS | status=UNSAT, candidates=[]
  - EVAL-05 (sim-fin-2024): PASS | status=OK, candidates=[['SIM-FIN201', 'SIM-FIN202'], ['SIM-FIN201']]
  - EVAL-06 (sim-cs-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-CS201', 'SIM-CS202']]
  - EVAL-07 (sim-cs-2024): PASS | label=SCENARIO, persisted=False, sim_status=UNSAT, credit_delta=-7.0
  - EVAL-08 (sim-cs-2024): PASS | status=INVALID, candidates=[]
  - EVAL-09 (sim-fin-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-FIN201']]
  - EVAL-10 (sim-fair-2025): PASS | status=OK, candidates=[['SIM-F2'], ['SIM-F1']]
  - EVAL-11 (sim-fair-2025): PASS | status=OK, candidates=[['SIM-F1'], ['SIM-F2']]
  - EVAL-12 (sim-cs-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-CS101']]
  - EVAL-13 (sim-cs-2024): PASS | status=OK, candidates=[['SIM-CS201'], ['SIM-CS101', 'SIM-CS201']]
  - EVAL-14 (sim-two-2024): PASS | initial=UNSAT, suggestions=2, step=2
```

### 3.3 主工作树只读基线复跑输出原文（`feature/member4-planning`，`c08a503`）

命令：`$env:PYTHONNOUSERSITE=''; D:\anaconda3\python.exe -m pytest tests/planning -q; D:\anaconda3\python.exe -m pytest tests/test_contracts_rc3.py -q; D:\anaconda3\python.exe eval/run_planner_eval.py`（退出码 `0`）

```text
........................................................................ [ 93%]
.....                                                                    [100%]
77 passed in 13.68s
.................                                                        [100%]
17 passed in 6.92s
评测完成：共 14 条，通过 14 条，失败 0 条。
结果已写入：eval\results\solver_eval.csv
  - EVAL-01 (sim-cs-2024): PASS | status=OK, candidates=[['SIM-CS201', 'SIM-CS202'], ['SIM-CS202', 'SIM-CS203']]
  - EVAL-02 (sim-cs-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-CS201']]
  - EVAL-03 (sim-cs-2024): PASS | status=UNSAT, candidates=[]
  - EVAL-04 (sim-cs-2024): PASS | status=UNSAT, candidates=[]
  - EVAL-05 (sim-fin-2024): PASS | status=OK, candidates=[['SIM-FIN201', 'SIM-FIN202'], ['SIM-FIN201']]
  - EVAL-06 (sim-cs-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-CS201', 'SIM-CS202']]
  - EVAL-07 (sim-cs-2024): PASS | label=SCENARIO, persisted=False, sim_status=UNSAT, credit_delta=-7.0
  - EVAL-08 (sim-cs-2024): PASS | status=INVALID, candidates=[]
  - EVAL-09 (sim-fin-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-FIN201']]
  - EVAL-10 (sim-fair-2025): PASS | status=OK, candidates=[['SIM-F2'], ['SIM-F1']]
  - EVAL-11 (sim-fair-2025): PASS | status=OK, candidates=[['SIM-F1'], ['SIM-F2']]
  - EVAL-12 (sim-cs-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-CS101']]
  - EVAL-13 (sim-cs-2024): PASS | status=OK, candidates=[['SIM-CS201'], ['SIM-CS101', 'SIM-CS201']]
  - EVAL-14 (sim-two-2024): PASS | initial=UNSAT, suggestions=2, step=2
```

### 3.4 未运行项如实声明

- `scripts/extract_course_prereq.py`：**未运行**（本机 `D:\anaconda3\python.exe` 未安装 `pymupdf`/`fitz`，且 `4ad6fde` 树中无源 PDF/TXT；禁止安装新依赖）。
- `ruff` 静态检查：**未运行**（本机未安装 `ruff`）。

---

## 4. 总体结论与放行前提条件

**总体结论：有条件通过（Phase 1 专项修复通过；暂不放行正式联调与全量合入）**

- **予以肯定的 Phase 1 成果**：
  1. 前次验收点名的 P0 缺陷（`ENG186` 跨行漏抽 `ENG185` 仍标 `VERIFIED`，及分页断行吞表污染）已在全部 6 个英语学院方案中彻底修复，且经我方求解器实测可正确拦截缺 `ENG185` 的选课请求；
  2. 2025 主课程表因 PDF 泄漏序号列导致的学分/学时错位已有效修复（如 `ENG186` 恢复为 `credits=6.0, hours=96, suggested_term=4`）；
  3. 课程目录已按专业拆分为 6 个培养方案并补齐 `credits`、`is_simulated=false`、五字段 `CurriculumKey`、双层 `evidence_state`（`VERIFIED`/`PARTIAL`/`PENDING` 词表与我方一致）及 PDF+TXT 双证据；经薄桥接层可端到端跑通 `planning.solver.solve` 与 `v3.PlanningResultPayload` 导出，我方 94 条单测与 14/14 评测在组员 2 分支环境下全绿。
- **正式联调放行前提条件（未满足前不放行正式合入）**：
  1. **冻结五字段键并回填字典**：与组员 3 确认正式 `curriculum_id` 与 `curriculum_version` 规则，消除 provisional 状态，并同步更新 `data/curriculum_dictionary.json`（否则外层上下文版本/ID 稍有不同即被我方 `verify_result_ownership` 拒绝）；
  2. **对齐正式导入 Schema 与 `rule_id` 唯一性**：对齐组员 3 `ImportBundle`（`schema_version=1`、`kind`、课程 `code`/`name`/`category`、`prerequisites[].curriculum`、`evidence.extraction`/`verification` 等）或冻结由组员 3 消费的正式中间格式；同时为 `rule_id` 加入专业/方向标识以消除跨方案重复，并补全 `EXPLICIT_NONE` 分支向 `prerequisites[]` 的写入；
  3. **修复本次抽检发现的 3 项数据次生缺陷**：实验课程表 2 列数字 `hours`/`suggested_term` 错位（42 条）、`course_group` 断行残片污染、非首专业 `catalog_evidence.page` 串页（187 组）；
  4. **补齐核心演示学院覆盖与跨组边界书面确认**：扩展抽取至智数学院（2025 人工智能与数据科学学院 / 2024 信息学院）等重点演示学院，并与组员 3 书面确认学生已修课程三态（`PASSED`/`FAILED`/`IN_PROGRESS`）由数据库层承载及 `course_code` 编码一致性。

> **跟进（2026-12-07）**：组员 3 已就前提条件 1、2 给出决定层面的明确口径（键规则与版本 `"1"` 被接受、数据适配器由组员 3 承接、`rule_id` 按完整方案键隔离），见第 6 节；落地仍待字典回填与适配器提交，总体结论维持不变。

---

## 5. 需组员 2 答复或跟进的问题清单

> **跟进（2026-12-07）**：问题 1、2 已获组员 3 决定层面回应（键规则接受、适配器由组员 3 承接、`rule_id` 跨专业重复被允许），问题 5 获组员 3 独立印证；详见第 6 节。其余问题仍待组员 2 答复。

1. **【P0 / 联调阻断】`curriculum_id` 与 `curriculum_version` 何时与组员 3 冻结并回填 `data/curriculum_dictionary.json`？** 当前 `uibe-{cohort}-{major}-{track}` / `"1"` 为 provisional，我方归属校验对五字段键要求严格全等，未冻结前联调会直接触发 `OwnershipMismatchError`。
2. **【P0 / Schema 对齐】`data/course_prereq.sample.json` 拟直接对齐组员 3 `backend/app/db/import_validation.py::ImportBundle`（当前直通校验有 10495 处差异），还是由组员 2/3 另行提供独立转换脚本？** 请明确权威导入格式及 `prerequisites[].curriculum`、`rule_id` 跨专业唯一性（当前 12 个 `rule_id` 在同届 3 专业间重复）的落地方案。
3. **【P1 / 数据准确性】实验课程表（2 列数字：`开课学期` + `学分`）被误解析为 `hours` 与 `suggested_term=null`（共 42 条，如 2025 `050261` `ENG549` 出现 `hours=1, suggested_term=null`）**，计划在 Phase 2 如何按表头区分 2 列/3 列结构并修正？
4. **【P1 / 数据质量】`course_group` 大面积出现断行表注残片（如 `'1 门课程）'` 102 条、`'修1 门课程）'` 73 条、`'课程）'` 68 条）**，是否计划收紧 `is_group_header` 并在全量抽取前清洗？这直接关系我方 D5 软约束 `preferred_course_groups` 评分可用性。
5. **【P1 / 证据准确性】非首专业（`050261` 翻译、`050262` 商务英语）有 187 组同名课程的 `catalog_evidence.page` 串页到首专业 `050201` 所在页**，能否在 `find_page` 中按专业块起始页/行偏移分段定位，保证目录出处页码真实？
6. **【P1 / 脚本缺陷】`scripts/extract_course_prereq.py` L399-406 `EXPLICIT_NONE` 分支漏写了 `prereq_rules.append(...)`**，请确认补齐，以免后续学院出现明确无先修表述时漏进 `prerequisites[]`。
7. **【P2 / 覆盖与边界】智数学院（2025 人工智能与数据科学学院 / 2024 信息学院）的课程目录抽取时间表如何安排？** 以及请与组员 3 书面确认学生已修课程三态（`PASSED`/`FAILED`/`IN_PROGRESS`）的跨组职责边界与课程代码一致口径。

---

## 6. 组员 3 决定跟进（2026-12-07）

**来源**：组员 3 于 2026-12-07 上午在群内对 Phase 1（`4ad6fde`）的反馈（组员 4 转述记录）。截至本节更新，仓库中组员 3 尚无新提交（`origin/codex/contracts-v3-rc4` 头仍为 `d0a0d4f`），以下决定以群内文本为准，落地以她后续提交与统一冻结 SHA 通知为准。

### 6.1 八条决定摘录

1. 接受 `curriculum_id` 采用 `uibe-{cohort}-{major}-{track}` 生成规则。
2. 接受 `curriculum_version="1"` 作为首个内部数据版本；明确该版本不代表学校官方版本号；正式激活后数据发生变化时应建立新版本，不静默覆盖历史版本。
3. `major_code` 必须保留字符串；`none` 仅表示经过确认的无培养方向。
4. 保留 `course_name`、`credits`、`hours`、`suggested_term`、`course_group`、`course_note`、`catalog_evidence` 及 `prereq_evidence`。
5. 先修三态口径保持不变，`UNMENTIONED` 必须继续保留 `null + PENDING`。
6. 原始样例与正式导入 Schema 的字段结构差异（`course_code`/`course_name`/`catalog_evidence` vs `code`/`name`/`evidence`）由组员 3 通过明确的数据适配器解决，不要求组员 2 重新修改全部提取格式。
7. 不同专业可能存在相同 `rule_id`，后端将按完整培养方案键及 `rule_id` 进行隔离。
8. 请组员 2 额外检查证据定位是否存在跨专业匹配到同一课程首次出现页码的问题，确保引用的是当前培养方案对应的课程记录。

### 6.2 对本文问题清单与放行前提的影响

| 本文问题 / 前提 | 对应决定 | 状态更新 |
| --- | --- | --- |
| 问题 1 / 前提 1（provisional 键冻结与字典回填） | 决定 1、2、3 | **决定层面解决**：键规则与版本 `"1"` 被接受，与样例现状及我方实测键完全一致；剩余动作为回填 `data/curriculum_dictionary.json` 并保证外层上下文使用同一五字段键。我方 `verify_result_ownership` 全等校验无需改动，字典回填后 `OwnershipMismatchError` 阻断即消除。 |
| 问题 2 / 前提 2（ImportBundle 10495 处差异） | 决定 6 | **归属确定**：数据适配器由组员 3 承接，组员 2 不改提取格式；与我方"薄桥接端到端走通"实测结论一致。适配器实现待组员 3 提交后另行核验。 |
| 问题 2 / 前提 2（`rule_id` 跨专业重复） | 决定 7 | **不再视为缺陷**：允许跨专业重复，后端按完整方案键 + `rule_id` 隔离；我方 planning 本就按 `CurriculumKey` 隔离，零影响。原"为 `rule_id` 加入专业/方向标识"的要求撤回。 |
| 问题 5（非首专业 187 组页码串页） | 决定 8 | **互相印证**：组员 3 独立指出同一问题，仍待组员 2 修复。 |
| 问题 3、4、6（实验表 42 条错位、`course_group` 残片、`EXPLICIT_NONE` 漏 append） | 未覆盖 | 仍待组员 2 在 Phase 2 修复。 |
| 问题 7（智数学院覆盖与三态口径） | 她明确组员 2 可立即开始 Phase 2（信息学院、智数学院及相关双学士项目）的格式分析与提取准备，不必等待公共契约正式冻结 | 覆盖缺口有明确启动口径；三态口径与决定 5 及 RC3 一致，跨组书面确认仍建议留档。 |

### 6.3 其他关键信息

- **第二外语课程缺失**按已知 `PARTIAL` 缺口处理：不阻塞样例暂存导入，但不能据此声明完整培养方案已通过验收。
- 组员 3 将基于 `4ad6fde` 做**实际导入验收**，优先验证：6 套方案 / 641 条课程 / 34 条先修规则、6 套方案的 `ENG186` 先修条件、2025 级 `ENG186` 学分学时学期、Schema 适配 / 事务 / 幂等 / 数据库读取、专业与年级数据隔离、来源哈希 / PDF 页码 / 文本证据、`PENDING` 数据及已知缺口的保留。其中事务 / 幂等 / 数据库读取为我方本机未覆盖项，由她的验收补齐。
- **正式合入 main 以本轮实际导入验收结果为准**；最新冻结 SHA 由组员 3 在完成全组增量验收后统一通知。
- 本轮优先真实数据接入，不再重复 D1 契约审查。

### 6.4 对我方模块的影响与未决项

- **我方代码零改动**：决定 1–5、7 均与我方现有实现一致（五字段键强校验、证据词表、`UNKNOWN` 诚实处理、`CurriculumKey` 隔离）。
- **总体结论维持"有条件通过"**：放行仍待 (a) 字典回填与组员 3 数据适配器落地；(b) 组员 2 修复 3 项次生缺陷与 `EXPLICIT_NONE` 漏写；(c) 组员 3 实际导入验收通过并发出冻结 SHA 通知；(d) 智数学院覆盖（Phase 2 已可启动）。
- **我方 rc4 契约验收的 5 项未决问题不在本次反馈覆盖范围**：Q1 来源映射、Q2 十二个辅助/情景字段、Q3 adapter 测试接口归属、`0278d48` 澄清、核验基线更新至 `c08a503`（见 `member3-contracts-rc4-acceptance.md` 第 7 节），待冻结 SHA 通知时逐条对账。

---

## 7. 增量验收：11872a9 串页修复复核（2026-12-08）

### 7.1 增量范围与谱系

- **远端分支校验（`git ls-remote origin`）**：
  - `refs/heads/fix/course-prereq-p0` -> `11872a91943541a1bf6fa5642ea7d5b6d17412d9`
  - `refs/heads/review/member4-acceptance` -> `d3db6c485ef73e3154845a50252b52edb5cff891`
  - `refs/heads/data/uibe-curriculum-2024-2025` -> `c6e918b13664cbc208829839ad5c03077c6a7aeb`
- **增量提交清单（`git log --oneline 4ad6fde..11872a9`）**：共 **1** 个提交，父提交严格为前次验收基线 `4ad6fde555f115810cbb1176dc06f3ed0c4ab76d`：
  - `11872a91943541a1bf6fa5642ea7d5b6d17412d9`（`2026-12-07 23:59:12 +0800`，作者 `Pawprint-Lee <l19311908668@qq.com>`）：`fix(课程先修): 限定证据搜索到专业块范围，修复跨专业页码串码 (Phase 1)`
- **改动范围（`git diff --stat 4ad6fde 11872a9`）**：仅涉及 2 个文件（`backend/app/contracts/`、`backend/` 其余代码、`planning/`、`tests/` 均为**零改动**）：
  ```text
   data/course_prereq.sample.json   | 774 ++++++++++++++++++++-------------------
   scripts/extract_course_prereq.py |  88 ++++-
   2 files changed, 461 insertions(+), 401 deletions(-)
  ```
- **JSON 叶子级精确差异统计（`4ad6fde` vs `11872a9`）**：共 **381** 处叶子差异，完全聚焦于页码修复与说明更新，课程总数（641）、先修规则数（34）、学分/学时/学期/课程名/先修课程列表等核心业务字段**零变动**：
  - `curricula[*].courses[*].catalog_evidence.page`：**374** 处（全部集中在非首专业 `050261` 翻译与 `050262` 商务英语）
  - `curricula[*].gaps`：**6** 处（补充已获组员 3 确认的键口径、证据块范围限定说明及第二外语 `PARTIAL` 缺口说明）
  - 顶层 `note`：**1** 处
- **脚本改动静态走查（`scripts/extract_course_prereq.py`）**：
  - 新增 `find_major_anchor_idx(pdf_lines, code, start=0)`（L334-341），以正则 `r"专业代码\s*[:：]\s*" + re.escape(code) + r"\b"` 定位各专业块在 PDF 行序列中的起点；未命中时保守沿用 `prev_anchor` 不回退至 `0`，并保留首块公共前缀范围 `spans[0] = (0, spans[0][1])`（L400-417）。
  - `find_page(pdf_lines, content, start=0, end=None)`（L311-331）与 `make_evidence(..., start=0, end=None)`（L352-364）新增 `[start, end)` 上界约束；`catalog_ev`（L439-440）、`EXPLICIT_NONE` 分支 `ev`（L447-449）与 `HAS_PREREQ` 分支 `ev`（L456-458）三处调用均已透传 `start=pdf_start, end=pdf_end`。
  - 注：当前两届英语学院 PDF 每专业代码锚点唯一；后续 Phase 2 扩展至其他学院时，若存在目录页提前出现"专业代码：xxxx"等版式差异，仍需按学院抽检锚点命中。
- **验收环境与未运行项声明**：
  - 主工作树位于 `feature/member4-planning`（`c08a503`），全程只读未改动；所有实跑在分离头指针临时工作树 `..\zhifu-m2-increment`（`11872a9`，`sparse-checkout` 排除 `data/curriculum-source/2024/` 与 `2025/`）完成并于验后清理。
  - 解释器为 `D:\anaconda3\python.exe`（每条命令前均执行 `$env:PYTHONNOUSERSITE=''`），未安装任何新依赖。
  - 经核查本机 Python 环境 `{'pymupdf': False, 'fitz': False, 'pypdf': False, 'PyPDF2': False, 'pdfplumber': False, 'pdfminer': False, 'pypdfium2': False, 'pikepdf': False}`，故 `scripts/extract_course_prereq.py` **未实际运行重抽**（`ruff` 亦未安装未运行）；源 PDF 逐页文本核对使用本机既有 CLI 工具 `D:\texlive\2025\bin\windows\pdfinfo.exe` 与 `pdftotext.exe` 完成全量实测。

---

### 7.2 跨专业页码串页修复全量复核

#### 7.2.1 源文件提取与 SHA256 校验

从 `origin/data/uibe-curriculum-2024-2025` 通过 `git show` 只读提取两届英语学院源 PDF 与源 TXT 到临时目录（验后已清理），SHA256 与 `data/course_prereq.sample.json` 中 `sources[].sha256` **100% 字节一致**：

| 源文件路径（`origin/data/uibe-curriculum-2024-2025`） | 字节数 | SHA256 | JSON `sources[].sha256` 一致性 |
| --- | ---: | --- | --- |
| `data/curriculum-source/2024/07_英语学院本科培养方案.pdf` | 660477 | `b9794cef9d97efdd190ed3ee7342ae183d0f29bac0da5460cbd00275f7ab89a9` | 一致（总页数 50） |
| `data/curriculum-source/2025/06_英语学院本科培养方案.pdf` | 1166019 | `4662e95a476b7926eab6c93c17be5c3d985e233fee3250d32a97cd2d3d5e7d51` | 一致（总页数 42） |
| `data/curriculum-source/text/2024/07_英语学院本科培养方案.txt` | 102574 | `ace4c2656cbf5717abbe84dfd7405cfe5fcf0a6fb5538d3961a935c7b1290420` | — |
| `data/curriculum-source/text/2025/06_英语学院本科培养方案.txt` | 81565 | `3f164e076e55dd0676c0353e986cd0b5873f9e88624aed0c34e901c2b1b6cfea` | — |

经 `pdftotext` 逐页扫描 `专业代码：<code>`，两届 PDF 各专业块真实互不相交页码区间如下（均精确单页锚定）：
- **2024（50 页）**：`050201` 英语 `p.1–20`（含公共前缀 p.1–8，锚点 `p.9`）；`050261` 翻译 `p.21–31`（锚点 `p.21`）；`050262` 商务英语 `p.32–50`（锚点 `p.32`）。
- **2025（42 页）**：`050201` 英语 `p.1–20`（含公共前缀 p.1–8，锚点 `p.9`）；`050261` 翻译 `p.21–31`（锚点 `p.21`）；`050262` 商务英语 `p.32–42`（锚点 `p.32`）。

#### 7.2.2 全量重算结果（修复前 `4ad6fde` vs 修复后 `11872a9`）

本次执行**全量 641 条课程 + 34 条先修规则**重算（非抽样），精确还原 Phase 1 原始 187 组口径并同步执行块边界与 PDF 原文双校验：

| 核验口径（全量 6 套方案 / 641 条课程 / 34 条先修规则） | 修复前 (`4ad6fde`) | 修复后 (`11872a9`) | 结论 |
| --- | ---: | ---: | --- |
| **【原始口径】同届跨专业同名课 ≥2 专业共享同一 `catalog_evidence.page` 的 `(届, 课程)` 组数** | **187**（2024: 95，2025: 92） | **0**（2024: 0，2025: 0） | **彻底清零** |
| 同届 3 专业共有课三专业 `catalog_evidence.page` 全相同组数 | 187（2024: 95，2025: 92） | **0**（2024: 0，2025: 0） | **彻底清零** |
| 非首专业（`050261`/`050262`）`catalog_evidence.page` 等于首专业 `050201` 页码条数 | 374 | **0** | **彻底清零** |
| `catalog_evidence.page` 落在所属专业块真实 PDF 页段外的课程条数 | 374 | **0** | **全量合规** |
| `prereq_evidence.page` / `prerequisites[].evidence.page` 落在所属专业块页段外条数 | 0 / 0 | **0 / 0** | **全量合规** |
| `catalog_evidence.page` 对应源 PDF 页文本中未命中 `course_code` 条数 | 0 | **0** | **641/641 命中** |
| `catalog_evidence.page` 对应源 PDF 页文本中同时命中 `course_code` 与 `course_name` 前 4 字缺失数 | — | **0** | **641/641 命中** |

各方案页码变更分布与修复后页码区间：
- `uibe-2024-050201-none`：共 102 门，变更 0 门，页码区间 `[6, 20]`（所属块 `[1, 20]`）
- `uibe-2024-050261-none`：共 99 门，变更 95 门，页码区间 `[24, 31]`（所属块 `[21, 31]`）
- `uibe-2024-050262-none`：共 154 门，变更 95 门，页码区间 `[35, 48]`（所属块 `[32, 50]`）
- `uibe-2025-050201-none`：共 98 门，变更 0 门，页码区间 `[6, 20]`（所属块 `[1, 20]`）
- `uibe-2025-050261-none`：共 96 门，变更 92 门，页码区间 `[24, 31]`（所属块 `[21, 31]`）
- `uibe-2025-050262-none`：共 92 门，变更 92 门，页码区间 `[35, 41]`（所属块 `[32, 42]`）

#### 7.2.3 修复前后对照样例与源 PDF 逐字摘录（7 组，覆盖两届及两非首专业）

| 培养方案（专业） | 课程代码 / 名称 | TXT 行号 | `catalog_evidence.page` 旧值 → 新值 | 修复前旧页源 PDF 原文摘录（串至 `050201` 块） | 修复后新页源 PDF 原文摘录（归属当前专业块） |
| --- | --- | ---: | :---: | --- | --- |
| `uibe-2024-050261-none`（翻译） | `ENG186` 综合商务英语（四） | `L2648` | `13` → **`24`** | `p.13`: `备注 \| ENG186 \| 综合商务英语（四）52 \| 96 \| 6`（脚注 52 属英语专业） | `p.24`: `必修课 \| ENG186 \| 综合商务英语（四）72 \| 96 \| 6`（脚注 72 与 `L2695` 先修句一致） |
| `uibe-2024-050262-none`（商务英语） | `ENG186` 综合商务英语（四） | `L4084` | `13` → **`35`** | `p.13`: `备注 \| ENG186 \| 综合商务英语（四）52 \| 96 \| 6`（脚注 52 属英语专业） | `p.35`: `必修课 \| ENG186 \| 综合商务英语（四）89 \| 96 \| 6`（脚注 89 与 `L4132` 先修句一致） |
| `uibe-2024-050261-none`（翻译） | `ENG778` 商务英语听说（二） | `L3061` | `6` → **`27`** | `p.6`: `必修课 \| ENG778 \| 商务英语听说（二）41 \| 32 \| 2`（脚注 41 属英语专业） | `p.27`: `必修课 \| ENG778 \| 商务英语听说（二）75 \| 32 \| 2`（脚注 75 属翻译专业） |
| `uibe-2025-050261-none`（翻译） | `ENG186` 综合商务英语（四） | `L2410` | `13` → **`24`** | `p.13`: `综合商务英语（三） \| ENG186 \| 综合商务英语（四） \| 96 \| 6` | `p.24`: `必修课 \| ENG186 \| 综合商务英语（四） \| 63 \| 96`（脚注 63 与 `L2451` 一致） |
| `uibe-2025-050262-none`（商务英语） | `ENG186` 综合商务英语（四） | `L3809` | `13` → **`35`** | `p.13`: `综合商务英语（三） \| ENG186 \| 综合商务英语（四） \| 96 \| 6` | `p.35`: `必修课 \| ENG186 \| 80 \| 综合商务英语（四） \| 96`（脚注 80 与 `L3851` 一致） |
| `uibe-2025-050262-none`（商务英语） | `ENG784` 商学导论（英） | `L3823` | `19` → **`35`** | `p.19`: `6 \| ENG784 \| 商学导论（英） \| 32 \| 2` | `p.35`: `必修课 \| ENG784 \| 商学导论（英） \| 32 \| 2` |
| `uibe-2025-050261-none`（翻译） | `ENG549` 英语语音与会话 | `L2741` | `7` → **`26`** | `p.7`: `第二外语（日）（一） \| ENG549 \| 英语语音与会话 \| 学时 \| 学分` | `p.26`: `英语学院 \| ENG549 \| 英语语音与会话 \| 1 \| 2`（落入 `050261` 实验课程表页） |

#### 7.2.4 规划求解器端到端 `source_ref` 复核（全部 6 套方案）

在临时工作树叠加我方 `c08a503` `planning/` 后，对全部 6 套方案输入"已修 `ENG183`/`ENG184`、必选 `ENG186`"运行 `planning.hard_rules.check_hard_constraints` + `planning.solver.solve`，所有方案的 `COURSE_EXISTS` 与 `PREREQUISITE_MET` 的 `source_ref` 页码均精确一致且归属当前专业块：

```text
uibe-2024-050201-none: solve=UNSAT | COURSE_EXISTS=(PASS, 2024/07_英语学院本科培养方案.pdf#page=13) | PREREQUISITE_MET=(FAIL, 2024/07_英语学院本科培养方案.pdf#page=13)
uibe-2024-050261-none: solve=UNSAT | COURSE_EXISTS=(PASS, 2024/07_英语学院本科培养方案.pdf#page=24) | PREREQUISITE_MET=(FAIL, 2024/07_英语学院本科培养方案.pdf#page=24)
uibe-2024-050262-none: solve=UNSAT | COURSE_EXISTS=(PASS, 2024/07_英语学院本科培养方案.pdf#page=35) | PREREQUISITE_MET=(FAIL, 2024/07_英语学院本科培养方案.pdf#page=35)
uibe-2025-050201-none: solve=UNSAT | COURSE_EXISTS=(PASS, 2025/06_英语学院本科培养方案.pdf#page=13) | PREREQUISITE_MET=(FAIL, 2025/06_英语学院本科培养方案.pdf#page=13)
uibe-2025-050261-none: solve=UNSAT | COURSE_EXISTS=(PASS, 2025/06_英语学院本科培养方案.pdf#page=24) | PREREQUISITE_MET=(FAIL, 2025/06_英语学院本科培养方案.pdf#page=24)
uibe-2025-050262-none: solve=UNSAT | COURSE_EXISTS=(PASS, 2025/06_英语学院本科培养方案.pdf#page=35) | PREREQUISITE_MET=(FAIL, 2025/06_英语学院本科培养方案.pdf#page=35)
```

---

### 7.3 已知四项遗留缺陷现状确认

本次仅确认现状（不要求在 `11872a9` 修复），全部四项均实测仍在，与预期一致：

| 编号 | 遗留缺陷项 | `11872a9` 实测现状 | 实测证据 |
| :---: | --- | --- | --- |
| ① | 实验课程表 42 条 `hours`/`suggested_term` 错位 | **仍在（42 条：2024 届 21 条、2025 届 21 条）** | 全量 `suggested_term is None` 且 `hours <= 8` 共 42 条。抽检 8 条确认仍在：`2024-050201` `ENG495`(credits=2.0, hours=5, term=None)、`ENG838`(2.0, 5, None)、`ENG839`(2.0, 6, None)、`ENG846`(2.0, 5, None)；`2025-050201` `ENG838`(2.0, 5, None)、`ENG839`(2.0, 6, None)、`ENG846`(2.0, 5, None)；`2025-050261` `ENG549`(2.0, 1, None，注：其 `catalog_evidence.page` 已正确修正为 26)。 |
| ② | `course_group` 断行表注残片污染 | **仍在（641 条共 33 个去重值，分布与 `4ad6fde` 完全一致）** | 实测高频残片计数：`'1 门课程）'` **102 条**、`'选修课'` **89 条**、`'修1 门课程）'` **73 条**、`'课程）'` **68 条**、`'门课程）'` **42 条**、`'必修课'` **25 条**、`'（实验学分）'` **12 条**、`'选2 门课程）'` **9 条**、`'选修4 学分90'` **4 条**、`'必修课二选一97'` **4 条**等。 |
| ③ | `scripts/extract_course_prereq.py` `EXPLICIT_NONE` 分支漏 `prereq_rules.append` | **仍在（行号顺延至现行 L442-450）** | 实读 `11872a9` 树 `scripts/extract_course_prereq.py` L442-450：`if code_c in none_codes and code_c not in pairs:` 分支仅补透传 `start=pdf_start, end=pdf_end`，仍未调用 `prereq_rules.append(...)`（对照 `elif code_c in pairs:` L460-466）。 |
| ④ | `data/curriculum_dictionary.json` 的 `curriculum_id`/`curriculum_version` 未回填 | **仍未回填（计数均为 `0`）** | `11872a9` 分支树中不存在 `data/curriculum_dictionary.json`；检索 `origin/data/curriculum-typo-fix` 与 `origin/main` 中的 `data/curriculum_dictionary.json`（均 13572 字节），`curriculum_id` 出现 `0` 次、`curriculum_version` 出现 `0` 次。`11872a9` 仅在 `sample.json` `note`/`gaps` 中更新了组员 3 确认口径，字典回填待后续落实。 |

---

### 7.4 回归测试与规划评估输出留档

均在临时工作树 `..\zhifu-m2-increment`（`11872a9`）下以 `$env:PYTHONNOUSERSITE=''; D:\anaconda3\python.exe` 执行：

1. **原生 `11872a9` 临时工作树（稀疏检出，无任何代码叠加）**：
   - `pytest tests --ignore=tests/test_qwen_provider.py -q`：**`254 passed in 15.81s`**（退出码 `0`；未因稀疏检出缺源文件出现任何失败，无需额外补提文件重跑）。
   - `pytest tests/planning -q`：**`55 passed in 3.69s`**（退出码 `0`）。
2. **叠加主工作树 `feature/member4-planning`（`c08a503`）`planning/`、`tests/planning/`、`tests/test_contracts_rc3.py`、`eval/` 后的 `11872a9` 临时工作树**（因 `11872a9` 树未包含 `eval/` 且其 `planning/` 落后于 `c08a503`）：
   - `pytest tests --ignore=tests/test_qwen_provider.py -q`：**`276 passed in 12.85s`**（退出码 `0`）。
   - `pytest tests/planning -q`：**`77 passed in 4.77s`**（退出码 `0`）。
   - `eval/run_planner_eval.py`：**`14/14` 全部通过（失败 `0` 条）**（退出码 `0`）。

```text
=== 原生 11872a9 临时工作树 ===
254 passed in 15.81s   (pytest tests --ignore=tests/test_qwen_provider.py -q)
55 passed in 3.69s     (pytest tests/planning -q)

=== 叠加 c08a503 planning/ + tests/planning/ + test_contracts_rc3.py + eval/ ===
276 passed in 12.85s   (pytest tests --ignore=tests/test_qwen_provider.py -q)
77 passed in 4.77s     (pytest tests/planning -q)
评测完成：共 14 条，通过 14 条，失败 0 条。
结果已写入：eval\results\solver_eval.csv
  - EVAL-01 (sim-cs-2024): PASS | status=OK, candidates=[['SIM-CS201', 'SIM-CS202'], ['SIM-CS202', 'SIM-CS203']]
  - EVAL-02 (sim-cs-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-CS201']]
  - EVAL-03 (sim-cs-2024): PASS | status=UNSAT, candidates=[]
  - EVAL-04 (sim-cs-2024): PASS | status=UNSAT, candidates=[]
  - EVAL-05 (sim-fin-2024): PASS | status=OK, candidates=[['SIM-FIN201', 'SIM-FIN202'], ['SIM-FIN201']]
  - EVAL-06 (sim-cs-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-CS201', 'SIM-CS202']]
  - EVAL-07 (sim-cs-2024): PASS | label=SCENARIO, persisted=False, sim_status=UNSAT, credit_delta=-7.0
  - EVAL-08 (sim-cs-2024): PASS | status=INVALID, candidates=[]
  - EVAL-09 (sim-fin-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-FIN201']]
  - EVAL-10 (sim-fair-2025): PASS | status=OK, candidates=[['SIM-F2'], ['SIM-F1']]
  - EVAL-11 (sim-fair-2025): PASS | status=OK, candidates=[['SIM-F1'], ['SIM-F2']]
  - EVAL-12 (sim-cs-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-CS101']]
  - EVAL-13 (sim-cs-2024): PASS | status=OK, candidates=[['SIM-CS201'], ['SIM-CS101', 'SIM-CS201']]
  - EVAL-14 (sim-two-2024): PASS | initial=UNSAT, suggestions=2, step=2
```

---

### 7.5 增量验收结论与缺陷项关闭状态

- **本次增量验收结论（`11872a9` 跨专业页码串码修复）**：**通过**。
  - 修复前 187 组跨专业同名课页码串页（涉及非首专业 `050261`/`050262` 共 374 条越界课程记录）已**彻底清零（187 → 0，越界条数 374 → 0）**；全量 641 条课程 `catalog_evidence.page` 与 34 条先修规则 `evidence.page` 全部落入所属专业块真实 PDF 页段且 100% 命中对应页课程代码与课程名；规划求解器 6 方案端到端 `source_ref` 已全部对齐真实专业页码；改动严格收敛在 2 个数据/脚本文件，无契约或规划回归。
- **Phase 1 文档缺陷项关闭状态**：
  - **已关闭**：第 2.2 节次生缺陷 3、第 2.5 节待修代码缺陷 3、第 4 节放行前提 3 中的"非首专业 `catalog_evidence.page` 串页（187 组）"、第 5 节问题 5（及第 6.2 节对应组员 3 决定 8 的跨专业串页核查项）。
- **Phase 1 总体放行结论与更新后遗留清单**：
  - **总体结论维持"有条件通过"**（本增量完成专项闭环，正式合入与跨模块联调仍待以下未关闭项推进）：
    1. **组员 2 Phase 2 待修数据/脚本缺陷（3 项）**：实验课程表 42 条 `hours`/`suggested_term` 错位（问题 3）、`course_group` 断行表注残片污染（问题 4）、`scripts/extract_course_prereq.py` L442-450 `EXPLICIT_NONE` 分支漏写 `prereq_rules.append(...)`（问题 6）。
    2. **字典回填与覆盖扩展（2 项）**：`data/curriculum_dictionary.json` 回填 `curriculum_id`/`curriculum_version`（问题 1 剩余落地动作）；智数学院（2025 人工智能与数据科学学院 / 2024 信息学院）等 Phase 2 覆盖及已修三态跨组书面口径（问题 7）。
    3. **组员 3 侧前置项**：数据适配器提交、基于最新提交的实际导入验收通过及统一冻结 SHA 通知。

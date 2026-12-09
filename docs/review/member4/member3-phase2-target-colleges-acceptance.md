# 目标学院 Phase 2 数据与审核模块消费侧验收报告（组员 4）

## 1. 验收范围与依据

### 1.1 验收角色与责任边界声明

- **验收角色**：组员 4（规划求解模块 `planning/` 负责人）。
- **本次定位**：
  1. **消费侧验收**：验证目标学院 Phase 2 结构化数据与审核输出能否被规划求解模块 `planning/` 正确桥接、求解、诚实表达 `UNKNOWN` 并导出为 `contracts-v3` 契约载荷；
  2. **交叉冒烟核验**：应组员 3 请求，代为交叉核验两项冒烟检查——① `data/curriculum_target.json` 通过 `ImportBundle` 校验与 SQLite 暂存入库；② `data/curriculum_target.audit.json`（及补充件）`schema_version`/`kind`/`note` 元数据与消费路径识别。
- **责任边界声明**：数据库迁移、事务隔离、并发冲突与幂等性的**正式验收责任**，以及 `contracts-v3` **契约冻结 SHA 的正式公告责任**，仍归组员 3（后端与数据集成负责人）所有；本报告中的导入实跑仅作为消费侧交叉冒烟证据，不替代组员 3 的正式数据库验收与冻结签发。

### 1.2 被验收对象与基线复核

- **被验收分支与提交**：`origin/feature/phase2-target-colleges` 顶端提交 `a4f0a734e660198116d58bdbd472b65982112261`（简写 `a4f0a73`，提交信息：`fix(数据格式): audit.json 补充 schema_version/kind/note 元数据`）。
- **关键父链**：
  - `a4f0a73`：`fix(数据格式): audit.json 补充 schema_version/kind/note 元数据`
  - `933f0f4f`：`feat(课程数据): 目标学院 Phase 2 结构化数据与 CreditAudit 审核模块`
  - `2a4632e`：`Merge remote-tracking branch 'origin/codex/contracts-v3-rc4' into feature/phase2-target-colleges`（双父提交：`11872a9` 与 `d0a0d4f`）
  - `11872a9`：`fix(课程先修): 限定证据搜索到专业块范围，修复跨专业页码串码 (Phase 1)`
- **已复核基线事实**：
  1. `933f0f4f..a4f0a73` 增量仅 2 个文件、`+10 / -1` 行（`data/curriculum_target.audit.json` `+3`，`scripts/extract_target_curricula.py` `+7/-1`）。
  2. `backend/app/contracts/v3.py` 与 `backend/app/db/` 相对 `origin/codex/contracts-v3-rc4`（`d0a0d4f4df621ac7dc316fc961d460660d08c86b`）**零漂移**（`git diff --stat` 为空）。
  3. `requirements.txt` 相对 `d0a0d4f` 仅新增 1 行 `pymupdf>=1.24,<3`（用于离线 PDF 提取脚本 `scripts/extract_target_curricula.py`）。
- **关于 `2a4632e` 合并方向的口径澄清**：
  - 组员 3 此前反馈称「`2a4632e` 已合入 `codex/contracts-v3-rc4`」，经 `git log` 与 `git rev-list --parents -n 1 2a4632e` 核实，**实际方向恰好相反**：
    - `origin/codex/contracts-v3-rc4` 分支头仍是 `d0a0d4f`（未前进，也不包含 `2a4632e` / `933f0f4f` / `a4f0a73`）；
    - `2a4632e` 是将 `origin/codex/contracts-v3-rc4`（`d0a0d4f`）合入 `feature/phase2-target-colleges`（在 `11872a9` 之上）的合并提交。

### 1.3 运行环境与隔离方式

- **解释器与锁定依赖**：`D:\anaconda3\python.exe`（Python 3.13.5），执行前显式置空 `$env:PYTHONNOUSERSITE=''`，复用已按仓库根 `constraints-contracts.txt` 锁定的用户目录依赖（`fastapi 0.120.1`、`starlette 0.49.3`、`pydantic 2.12.3`、`pytest 8.4.2`）。验收全程**未安装任何新依赖**。
- **未运行项诚实声明**：本机未安装 `pymupdf`（`import fitz` 返回 `ModuleNotFoundError`，退出码 1）与 `ruff`（`No module named ruff`，退出码 1），因此未运行 PDF 提取脚本 `scripts/extract_target_curricula.py` 与 `ruff` 静态检查；联网/密钥相关用例 `tests/test_qwen_provider.py` 亦按约束排除未运行。
- **隔离工作树**：主工作树（`feature/member4-planning`，`c08a503bcb6891d6508be5d9cf35b0143fbcc238`）全程只读；所有 Phase 2 实测均在独立分离头指针工作树 `..\zhifu-m3-phase2`（`a4f0a73`，配置 `sparse-checkout` 排除 `data/curriculum-source/2024/**` 与 `2025/**`）及系统临时目录中完成，验后清理。

---

## 2. 逐项核验结论

### 2.1 对组员 3 三项核心关切的逐条答复摘要

| 序号 | 组员 3 关切 / 请求 | 实测结论 |
| --- | --- | --- |
| **1** | **ImportBundle 导入冒烟**：`data/curriculum_target.json` 能否通过 `ImportBundle` 校验并经 `importer.py` 入库 | **通过（暂存层）**。全量 14 个培养方案 / 985 门课程 / 78 条规则 / 0 条先修通过 `ImportBundle.model_validate`；从 `origin/data/uibe-curriculum-2024-2025` 提取 4 份源 PDF（SHA256 全部精确匹配）后，`import_bundle` 在临时 SQLite 库中完成 `dry-run`（14 `would_stage`，不建表）→ `apply=True`（14 `staged` 入 `curriculum_import_stage`，未自动激活正式 `curricula` 表）→ 14/14 读回核验 → 二次 `apply=True` 幂等复跑（14 `unchanged`，暂存表仍 14 行）。 |
| **2** | **`audit.json` 元数据识别**：`a4f0a73` 补充 `schema_version`/`kind`/`note` 后结构与消费情况 | **元数据格式达标，但本基线内无消费方（见问题 P1-1）**。`data/curriculum_target.audit.json` 与 `data/general_requirements.json` 均具备 `schema_version=1`、`kind="official-supplement"` 与 `note`；`audit.json` 中 14 个方案键与主文件完全一致。但全树 `git grep` 证实除提取脚本与交付说明文档外，**无任何校验器或业务模块读取 `audit.json` 或识别 `official-supplement`**，`audit_credit` 亦不读取该文件。 |
| **3** | **契约版本对齐与分支基线确认**（含 `2a4632e` 方向澄清） | **契约文件逐字一致，但合并方向与冻结状态需澄清**。`a4f0a73` 中的 `backend/app/contracts/v3.py` 与 `backend/app/db/` 与 `origin/codex/contracts-v3-rc4`（`d0a0d4f`）零漂移；但 `2a4632e` 是将 `rc4` 合入 `feature/phase2-target-colleges`，`rc4` 分支头仍停留在 `d0a0d4f`，契约冻结 SHA 正式公告仍须由组员 3 确认并发出。 |

### 2.2 Check B：`ImportBundle` 校验与 SQLite 实际入库

1. **Pydantic 模型全量校验**：在临时工作树中调用 `backend.app.db.import_validation.ImportBundle.model_validate` 解析 `data/curriculum_target.json` 通过：
   - `schema_version=1`、`kind="official"`、`sources=4`、`curricula=14`、`courses=985`、`rules=78`、`prerequisites=0`；全部 14 个方案 `coverage="PARTIAL"`。
   - 14 个培养方案五字段键如下：

| # | cohort | major_code | program_track | curriculum_id | version | 课程数 | 规则数 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 01 | 2024 | `080910T` | `none` | `uibe-2024-080910T-none` | `1` | 34 | 6 |
| 02 | 2024 | `080910T` | `数字贸易实验班` | `uibe-2024-080910T-数字贸易实验班` | `1` | 120 | 5 |
| 03 | 2024 | `080717T` | `none` | `uibe-2024-080717T-none` | `1` | 37 | 6 |
| 04 | 2024 | `110209W` | `none` | `uibe-2024-110209W-none` | `1` | 53 | 5 |
| 05 | 2024 | `120102` | `none` | `uibe-2024-120102-none` | `1` | 141 | 5 |
| 06 | 2025 | `120102` | `none` | `uibe-2025-120102-none` | `1` | 48 | 6 |
| 07 | 2025 | `080910T` | `none` | `uibe-2025-080910T-none` | `1` | 47 | 6 |
| 08 | 2025 | `080910T` | `数字贸易实验班` | `uibe-2025-080910T-数字贸易实验班` | `1` | 155 | 5 |
| 09 | 2025 | `080717T` | `none` | `uibe-2025-080717T-none` | `1` | 34 | 6 |
| 10 | 2025 | `080907T` | `none` | `uibe-2025-080907T-none` | `1` | 34 | 6 |
| 11 | 2024 | `030101T+080910T` | `none` | `uibe-2024-030101T+080910T-none` | `1` | 93 | 6 |
| 12 | 2024 | `080910T+020303` | `none` | `uibe-2024-080910T+020303-none` | `1` | 28 | 5 |
| 13 | 2025 | `080910T+020303` | `none` | `uibe-2025-080910T+020303-none` | `1` | 68 | 5 |
| 14 | 2025 | `030101T+080910T` | `none` | `uibe-2025-030101T+080910T-none` | `1` | 93 | 6 |

2. **源文件哈希准备**：因 `a4f0a73` 树中不含 PDF 原件，按约束通过 `git show` 从 `origin/data/uibe-curriculum-2024-2025` 仅提取所需的 4 份 PDF 至临时目录 `source_root`（未进入任何工作树），全部 SHA256 与 `curriculum_target.json` 中 `sources` 逐字节一致：
   - `data/curriculum-source/2024/09_信息学院本科培养方案.pdf`（745,501 字节，`4a22225275f0a5d5...`）
   - `data/curriculum-source/2025/09_人工智能与数据科学学院本科培养方案.pdf`（1,292,251 字节，`b331fd5678401a20...`）
   - `data/curriculum-source/2024/19_双学士学位项目教学计划.pdf`（1,893,572 字节，`5382764499ec22e6...`）
   - `data/curriculum-source/2025/20_双学士学位项目培养方案.pdf`（2,045,233 字节，`b966719dc659b6ca...`）
3. **SQLite 入库与幂等实测**：使用 `backend.app.db.connection.connect` + `backend.app.db.migration_runner.migrate(conn, demo=True)`（应用迁移 `[1, 2, 3]`）后调用 `backend.app.db.importer.import_bundle`：
   - **Dry-run（`apply=False`）**：返回 14 条 `result="would_stage"`，`curriculum_import_stage` 表未创建（零写入）。
   - **首次落盘（`apply=True`）**：返回 14 条 `result="staged"`，`curriculum_import_stage` 表落盘 14 行；正式 `curricula` 表保持 0 行（符合 `importer.py` 「暂存而不自动激活」的设计语义）。
   - **读回核验**：逐条查询 `curriculum_import_stage` 解析载荷，14/14 个方案的五字段键与课程数量完全一致；调用 `StagedCurriculumRepository(conn).prerequisites(key, kind="official")` 全部返回 `[]`；调用 `CurriculumRepository(conn).find(key)` 全部返回 `None`（未误激活）。
   - **重复导入幂等（二次 `apply=True`）**：返回 14 条 `result="unchanged"`，暂存表总行数仍为 14，无重复行、无报错。注：按 `importer.py` 实现，若相同 `(kind, curriculum_key)` 的规范化载荷发生变更，则会抛出 `ConflictError` 并回滚整个事务。

### 2.3 Check C：`audit.json` 与补充件元数据及消费方核验

1. **元数据核验**：
   - `data/curriculum_target.audit.json` 顶层字段为 `['schema_version', 'kind', 'note', 'curricula']`，其中 `schema_version=1`、`kind="official-supplement"`、`note="审核用数值扩展，不属于 ImportBundle；课程目录与规则见 curriculum_target.json"`。
   - `audit["curricula"]` 为长度 14 的**列表**（每项包含 `key` 五字段对象与 `audit` 数值对象），其 `curriculum_id` 与完整五字段键集合及顺序与 `data/curriculum_target.json` 完全一致。（注：`docs/member2/phase2-target-colleges.md` 第 12 行写为「按 curriculum_id 索引」，与实际列表结构存在轻微文档偏差，已记入 P2-2。）
   - `data/general_requirements.json` 顶层同样具备 `schema_version=1`、`kind="official-supplement"`、`note="通识通修课程清单与要求补充件，不属于 ImportBundle；各专业通识/通修学分要求见 curriculum_target.json 的 rules"`，包含 2024 级 330 门、2025 级 305 门课程。
2. **消费方全树检索（`git grep`）**：
   - 在 `a4f0a73` 全树搜索 `audit\.json`、`official-supplement`、`general_requirements\.json`，结果证实：**除生成它们的 `scripts/extract_target_curricula.py` 与说明文档 `docs/member2/phase2-target-colleges.md` 外，仓库内没有任何校验器、入库程序或业务模块消费 `curriculum_target.audit.json`、`general_requirements.json` 或识别 `official-supplement`**。
   - 核查 `backend/app/audit/credit_audit.py` 源码：`audit_credit()` 的学分要求数值完全通过正则 `RX_CREDIT` 从 `curriculum_target.json` 的 `rules[].description` 文本中解析，配合调用方传入的 `practice_credits` / `external_credits` / `category_credits` 参数计算，**不读取 `curriculum_target.audit.json`**。

### 2.4 Check D：审核模块冒烟与语义核验

1. **CLI 实跑与契约往返**：执行 `scripts/run_credit_audit.py --curriculum uibe-2025-080910T-none --all --practice-credits 28` 退出码 0，输出 JSON 经 `backend.app.contracts.v3.CreditAuditResult.model_validate_json` 往返反序列化通过（`coverage="PARTIAL"`、`simulated=False`、`issues=6`、`evidence_refs=['2025/09_人工智能与数据科学学院本科培养方案.pdf']`）：
   - 课程学分 `134 < 142`（`FAIL`，尚差 8）、最低总学分 `162 < 170`（`FAIL`，尚差 8）、实践学分 `28/28`（`PASS`）、专业课程 `108/64`（`PASS`）、通识/通修课程目录不完整（`UNKNOWN`）。
2. **直调 `audit_credit` 关键语义核验**：
   - **缺 `practice_credits`**：`grad-practice_credits` 与 `grad-min_total_credits` 均返回 `UNKNOWN`，总体 `coverage="PARTIAL"`。
   - **传入无法归类课程代码（`["NOT_A_COURSE_999"]`）**：返回 `audit-completed-courses`（`status="UNKNOWN"`, `code="UNKNOWN_COURSE"`）并将 `grad-min_total_credits` 置为 `UNKNOWN`。但实测同时暴露两处边角缺陷（见问题 P2-1）：① `grad-course_credits` 未因存在未映射课程而判 `UNKNOWN`，仍判 `FAIL`；② `cat-专业课程` 因已修列表为空，误判为 `UNKNOWN（"专业课程课程目录不完整"）`（实际目录专业课学分 108 ≥ 64）。
   - **`PARTIAL` 方案不升 `VERIFIED`**：对 `uibe-2025-080910T-none` 补足外部学分与分类学分使全部 6 条规则均 `PASS` 后，结论仍保持 `coverage="PARTIAL"`（`unknown_reason="培养方案覆盖状态为 PARTIAL，审核结论不升为 VERIFIED"`）。
   - **`--simulated` / `simulated=True`**：CLI 与直调均正确输出 `simulated=True`；对构造的 `VERIFIED` 方案且全部规则 `PASS` 调用 `simulated=True`，结论仍被封顶为 `coverage="PARTIAL"`（`unknown_reason="模拟数据"`）。
   - **重要实测缺陷（P1-2）**：`backend/app/audit/credit_audit.py::_audit_prereq` 读取 `p.get("target_course")["code"]` 与 `[c.get("code") for c in p.get("required_courses")]`，使用的是 Phase 1 `course_prereq.sample.json` 结构，与 `ImportBundle`（`backend/app/db/import_validation.py::Prerequisite` 的 `course_code: str`、`required_courses: list[str]`）字段不兼容。实测将符合 `ImportBundle` 口径的 `VERIFIED` 先修规则传入 `audit_credit`，先修规则被**静默跳过**，返回 `coverage="PENDING", unknown_reason="该培养方案没有可审核的规则"`。
3. **单元测试实跑**：`tests/test_credit_audit.py` **7 passed**；`tests/test_contracts_rc4.py` **4 passed**。

### 2.5 Check E：数据规范与原件学分抽检

- **键格式与版本号**：全部 14 个方案 `curriculum_id` 严格满足 `uibe-{cohort}-{major_code}-{program_track}`（0 违规），全部 `curriculum_version="1"`（0 违规）。
- **方向（`program_track`）取值核实**：
  - 实验班（2 个）：`2024/2025` `080910T` 的 `program_track="数字贸易实验班"`、`track_name="数字贸易实验班"`；
  - 双学士学位（4 个）：`2024/2025` `030101T+080910T` 与 `080910T+020303` 的 `program_track="none"`、`track_name=None`（以复合 `major_code` 区分双学士项目）；
  - 其余普通单专业（8 个）：`program_track="none"`、`track_name=None`。
- **证据页码与覆盖状态**：方案（14）、课程（985）、规则（78）证据页码均为正整数（**0 空值**）；全部 14 个方案 `coverage="PARTIAL"`。
- **先修三态诚实性**：全部 14 个方案 `prerequisites` 为空列表（0 条），全部 `gaps` 均明确写明「先修关系为 `UNMENTIONED/PENDING`，未声明无先修」，**0 处冒充 `EXPLICIT_NONE`**。
- **原件 TXT 学分抽检（5 门，全部一致）**：从 `origin/data/uibe-curriculum-2024-2025` 提取 2024 信息学院与 2025 智数学院源 TXT 核对 5 门课程学分：

| 培养方案 | 课程代码 | 课程名称 | JSON 学分 | 源 TXT 位置与原文摘要 | 核对结果 |
| --- | --- | --- | --- | --- | --- |
| `uibe-2024-080910T-none` | `CMP330` | 程序设计基础 | `4.0` | `text/2024/09_信息学院本科培养方案.txt` L867：`CMP330 \| 程序设计基础 \| 64 \| 4 \| 1` | 一致 |
| `uibe-2024-080717T-none` | `BDT214` | 数据库系统与前沿技术 | `4.0` | `text/2024/09_信息学院本科培养方案.txt` L447：`BDT214 \| 数据库系统与前沿技术 \| 64 \| 4 \| 4` | 一致 |
| `uibe-2024-120102-none` | `CMP206` | 概率论与数理统计 | `4.0` | `text/2024/09_信息学院本科培养方案.txt` L379：`CMP206 \| 概率论与数理统计 \| 64 \| 4 \| 3` | 一致 |
| `uibe-2025-080910T-none` | `CMP330` | 程序设计基础 | `4.0` | `text/2025/09_人工智能与数据科学学院本科培养方案.txt` L169：`CMP330 \| 程序设计基础 \| 64 \| 4 \| 1` | 一致 |
| `uibe-2025-080907T-none` | `AIT207` | 信号与系统 | `3.0` | `text/2025/09_人工智能与数据科学学院本科培养方案.txt` L6362：`AIT207 \| 信号与系统 \| 48 \| 3 \| 4` | 一致 |

### 2.6 Check F & G：我方规划求解模块兼容性与主工作树基线

1. **端到端桥接与求解实测（`uibe-2025-080910T-none`）**：
   - 将主工作树（`c08a503`）的 `planning/`、`tests/planning/`、`tests/test_contracts_rc3.py`、`eval/` 复制叠加到临时工作树 `..\zhifu-m3-phase2`；
   - 通过一次性桥接脚本将 `uibe-2025-080910T-none` 的 47 门 `ImportBundle.Course` 映射为 `planning.Course`（`curriculum_id` 下沉、`source_ref="{file}#page={page}"` 拼装、`category` 映射为 `course_group`），先修列表经 `planning.adapter.prerequisite_input` 校验归属（0 条先修），以 `catalog_evidence_state="PARTIAL"` 构造 `CurriculumContext`；
   - 选取 `CMP330` 为已修、`['BDT209', 'CMP252', 'BDT215']` 为候选，调用 `planning.solver.solve`：
     - 返回 `status="OK"`，生成 2 份候选：`PLAN-A`（`['BDT209', 'BDT215']`，8.0 学分）与 `PLAN-B`（`['BDT209', 'CMP252']`，7.0 学分）；
     - 两份候选的 `PREREQUISITE_MET` 检查均为 **`UNKNOWN`**，且 `has_unknown=True`（`unknown_count=3`，分别为 `COURSE_EXISTS=UNKNOWN`、`PREREQUISITE_MET=UNKNOWN`、`TIME_CONFLICT=UNKNOWN`），诚实不冒充通过；
     - 经 `export_plan_result` + `build_v3_planning_payload` 导出为 `backend.app.contracts.v3.PlanningResultPayload` 并通过 JSON 往返校验。
2. **叠加后全套回归测试（临时工作树 `..\zhifu-m3-phase2`）**：
   - `pytest tests/planning tests/test_contracts_rc3.py -q`：**94 passed**（12.27s，与基线 77+17=94 完全一致）；
   - `python eval/run_planner_eval.py`：**14/14 PASS**；
   - 全量 `pytest tests --ignore=tests/test_qwen_provider.py -q`：**287 passed**（14.01s，0 failed / 0 error）。
3. **主工作树只读基线复核（`feature/member4-planning`，`c08a503`）**：
   - `pytest tests/planning -q`：**77 passed**（6.72s）；
   - `pytest tests/test_contracts_rc3.py -q`：**17 passed**（4.96s）；主工作树未受任何影响。

---

## 3. 实跑输出原文

以下所有输出均在本机使用 `D:\anaconda3\python.exe`（`$env:PYTHONNOUSERSITE=''`）真实执行并逐字留档。

### 3.1 未运行项声明

| 未运行项 | 原因（实测退出码） |
| --- | --- |
| `scripts/extract_target_curricula.py` | 本机未安装 `pymupdf`（`python -c "import fitz"` 报 `ModuleNotFoundError: No module named 'fitz'`，退出码 `1`）；按约束禁止安装新依赖。 |
| `ruff` 静态检查 | 本机未安装 `ruff`（`python -m ruff --version` 报 `No module named ruff`，退出码 `1`）；按约束禁止安装新依赖。 |
| `tests/test_qwen_provider.py` | 涉及外部模型接口/联网测试，全量回归中按 `--ignore=tests/test_qwen_provider.py` 排除。 |

### 3.2 Check A：基线、增量、零漂移与分支方向复核

命令与输出（退出码均见各段标注）：

```text
=== A1: git log --oneline -3 origin/feature/phase2-target-colleges ===
a4f0a73 fix(数据格式): audit.json 补充 schema_version/kind/note 元数据
933f0f4f feat(课程数据): 目标学院 Phase 2 结构化数据与 CreditAudit 审核模块
2a4632e Merge remote-tracking branch 'origin/codex/contracts-v3-rc4' into feature/phase2-target-colleges
EXIT:0

=== A2: git diff --stat 933f0f4f a4f0a73 ===
 data/curriculum_target.audit.json   | 3 +++
 scripts/extract_target_curricula.py | 8 +++++++-
 2 files changed, 10 insertions(+), 1 deletion(-)
EXIT:0

=== A3: git diff --stat d0a0d4f a4f0a73 -- backend/app/contracts/v3.py backend/app/db/ ===
EXIT:0

=== A4: rc4 head, 2a4632e parents, requirements.txt diff & 0278d48 check ===
$ git log --oneline -2 origin/codex/contracts-v3-rc4
d0a0d4f test(contracts): verify RC4 against member1 D3 projections
d837c14 feat(contracts): prepare RC4 scoped chat and plan proposals

$ git rev-list --parents -n 1 2a4632e
2a4632ea05ce192aa254a3f239431989967553fd 11872a91943541a1bf6fa5642ea7d5b6d17412d9 d0a0d4f4df621ac7dc316fc961d460660d08c86b

$ git diff d0a0d4f a4f0a73 -- requirements.txt
diff --git a/requirements.txt b/requirements.txt
index a07c79a..1ca53a9 100644
--- a/requirements.txt
+++ b/requirements.txt
@@ -1,3 +1,4 @@
 fastapi>=0.115,<1
 pydantic>=2,<3
 uvicorn>=0.34,<1
+pymupdf>=1.24,<3

$ git cat-file -t 0278d48
fatal: Not a valid object name 0278d48
EXIT_0278d48:128
```

环境版本核实（退出码 0，除缺失包）：

```text
Python 3.13.5
pytest 8.4.2
fastapi 0.120.1 starlette 0.49.3 pydantic 2.12.3 pytest 8.4.2
Traceback (most recent call last):
  File "<string>", line 1, in <module>
    import fitz
ModuleNotFoundError: No module named 'fitz'
fitz_exit:1
D:\anaconda3\python.exe: No module named ruff
ruff_exit:1
```

### 3.3 Check B：`ImportBundle` 校验、源 PDF 提取与 `import_bundle` 入库

命令：`D:\anaconda3\python.exe <TEMP>\zhifu-m3-acceptance\check_b.py <TEMP>\zhifu-m3-acceptance`（退出码 `0`）

```text
=== B1: ImportBundle.model_validate ===
schema_version=1, kind=official
sources=4, curricula=14, total_courses=985, total_rules=78, total_prereqs=0
  [01] cohort=2024 | major_code=080910T | program_track=none | curriculum_id=uibe-2024-080910T-none | curriculum_version=1 | courses=34 | rules=6 | coverage=PARTIAL
  [02] cohort=2024 | major_code=080910T | program_track=数字贸易实验班 | curriculum_id=uibe-2024-080910T-数字贸易实验班 | curriculum_version=1 | courses=120 | rules=5 | coverage=PARTIAL
  [03] cohort=2024 | major_code=080717T | program_track=none | curriculum_id=uibe-2024-080717T-none | curriculum_version=1 | courses=37 | rules=6 | coverage=PARTIAL
  [04] cohort=2024 | major_code=110209W | program_track=none | curriculum_id=uibe-2024-110209W-none | curriculum_version=1 | courses=53 | rules=5 | coverage=PARTIAL
  [05] cohort=2024 | major_code=120102 | program_track=none | curriculum_id=uibe-2024-120102-none | curriculum_version=1 | courses=141 | rules=5 | coverage=PARTIAL
  [06] cohort=2025 | major_code=120102 | program_track=none | curriculum_id=uibe-2025-120102-none | curriculum_version=1 | courses=48 | rules=6 | coverage=PARTIAL
  [07] cohort=2025 | major_code=080910T | program_track=none | curriculum_id=uibe-2025-080910T-none | curriculum_version=1 | courses=47 | rules=6 | coverage=PARTIAL
  [08] cohort=2025 | major_code=080910T | program_track=数字贸易实验班 | curriculum_id=uibe-2025-080910T-数字贸易实验班 | curriculum_version=1 | courses=155 | rules=5 | coverage=PARTIAL
  [09] cohort=2025 | major_code=080717T | program_track=none | curriculum_id=uibe-2025-080717T-none | curriculum_version=1 | courses=34 | rules=6 | coverage=PARTIAL
  [10] cohort=2025 | major_code=080907T | program_track=none | curriculum_id=uibe-2025-080907T-none | curriculum_version=1 | courses=34 | rules=6 | coverage=PARTIAL
  [11] cohort=2024 | major_code=030101T+080910T | program_track=none | curriculum_id=uibe-2024-030101T+080910T-none | curriculum_version=1 | courses=93 | rules=6 | coverage=PARTIAL
  [12] cohort=2024 | major_code=080910T+020303 | program_track=none | curriculum_id=uibe-2024-080910T+020303-none | curriculum_version=1 | courses=28 | rules=5 | coverage=PARTIAL
  [13] cohort=2025 | major_code=080910T+020303 | program_track=none | curriculum_id=uibe-2025-080910T+020303-none | curriculum_version=1 | courses=68 | rules=5 | coverage=PARTIAL
  [14] cohort=2025 | major_code=030101T+080910T | program_track=none | curriculum_id=uibe-2025-030101T+080910T-none | curriculum_version=1 | courses=93 | rules=6 | coverage=PARTIAL

=== B3: Extract required source PDFs from origin/data/uibe-curriculum-2024-2025 ===
  extracted: origin/data/uibe-curriculum-2024-2025:data/curriculum-source/2024/09_信息学院本科培养方案.pdf -> 745501 bytes | sha256_match=True (4a22225275f0a5d5...)
  extracted: origin/data/uibe-curriculum-2024-2025:data/curriculum-source/2025/09_人工智能与数据科学学院本科培养方案.pdf -> 1292251 bytes | sha256_match=True (b331fd5678401a20...)
  extracted: origin/data/uibe-curriculum-2024-2025:data/curriculum-source/2024/19_双学士学位项目教学计划.pdf -> 1893572 bytes | sha256_match=True (5382764499ec22e6...)
  extracted: origin/data/uibe-curriculum-2024-2025:data/curriculum-source/2025/20_双学士学位项目培养方案.pdf -> 2045233 bytes | sha256_match=True (b966719dc659b6ca...)

=== B2: import_bundle dry-run -> apply -> readback -> idempotent re-apply ===
migrate(demo=True) applied versions: [1, 2, 3]
dry-run: mode=dry-run, kind=official, records=14, summary={'would_stage': 14}, stage_table_exists=False
apply #1: mode=apply, kind=official, records=14, summary={'staged': 14}, staged_rows=14, active_curricula_rows=0
readback verified: 14/14 staged curricula matched (courses & key intact, StagedCurriculumRepository.prerequisites==[], CurriculumRepository.find==None [not auto-activated])
apply #2 (idempotency): mode=apply, kind=official, records=14, summary={'unchanged': 14}, staged_rows=14
EXIT:0
```

### 3.4 Check C & E：`audit.json` 元数据、消费方 `git grep` 与数据抽检

命令 1（消费方检索，退出码 0）：

```text
=== C2: git grep audit.json / official-supplement / general_requirements.json in ..\zhifu-m3-phase2 ===
$ git -C ..\zhifu-m3-phase2 grep -n "audit\.json"
artifacts/official-data-integration/README.md:4:- 接入开发分支为 codex/member3-official-data。remote-index.json 从固定 SHA 获取，登记 2024 级 22 项、2025 级 23 项。source-audit.json 记录可读缓存的实测页数、长度、哈希、缺失项及 PDF/文本比对状态。PDF 表格对齐和扫描内容需人工复核。
docs/member2/phase2-target-colleges.md:12:| `data/curriculum_target.audit.json` | 审核用数值扩展：课程学分/最低总学分/实践学分/分类学分（按 curriculum_id 索引） |
docs/member3/D02-official-data-integration.md:28:python -m scripts.audit_curriculum_sources data/curriculum-source artifacts/official-data-integration/source-audit.json
docs/member3/D02-official-data-integration.md:37:原始资料核验脚本读取 PDF 时需要 pypdfium2。完整文件尚未通过 Git 接入时，source-audit.json 中的缺失项描述本轮核验缓存可用性。缓存文件与人工覆盖范围见 [证据目录](../../artifacts/official-data-integration/README.md)。
scripts/extract_target_curricula.py:752:    audit_path = out_path.with_name(out_path.stem + ".audit.json")
EXIT_GREP1:0

$ git -C ..\zhifu-m3-phase2 grep -n "official-supplement"
data/curriculum_target.audit.json:3:  "kind": "official-supplement",
data/general_requirements.json:3:  "kind": "official-supplement",
scripts/extract_target_curricula.py:755:        "kind": "official-supplement",
scripts/extract_target_curricula.py:776:        "kind": "official-supplement",
EXIT_GREP2:0

$ git -C ..\zhifu-m3-phase2 grep -n "general_requirements\.json"
docs/member2/phase2-target-colleges.md:13:| `data/general_requirements.json` | 两届通识通修课程清单（补充件，非 ImportBundle） |
docs/member2/phase2-target-colleges.md:71:通识通修补充件：2024 年 330 门、2025 年 305 门（`data/general_requirements.json`）。
scripts/extract_target_curricula.py:38:GEN_OUT_PATH = REPO / "data" / "general_requirements.json"
EXIT_GREP3:0
```

命令 2：`D:\anaconda3\python.exe <TEMP>\zhifu-m3-acceptance\check_ce.py`（退出码 `0`）

```text
=== C1 (fixed): audit.json & general_requirements.json ===
audit.json top_keys=['schema_version', 'kind', 'note', 'curricula']
audit.json schema_version=1, kind='official-supplement', note='审核用数值扩展，不属于 ImportBundle；课程目录与规则见 curriculum_target.json'
audit['curricula'] type=list, len=14
curriculum_id set equal=True (count 14 vs 14)
5-field key set equal=True, exact order equal=True
general_requirements.json top_keys=['schema_version', 'kind', 'note', 'cohorts']
general_requirements.json schema_version=1, kind='official-supplement', note='通识通修课程清单与要求补充件，不属于 ImportBundle；各专业通识/通修学分要求见 curriculum_target.json 的 rules'
  cohort=2024, source=2024/02_通识通修部分培养方案.pdf, courses=330
  cohort=2025, source=2025/01_通识通修部分培养方案.pdf, courses=305

=== E1: Schema, key pattern, pages, prereqs, gaps, coverage ===
key_violations (expected uibe-{cohort}-{major}-{track}): []
curriculum_version != '1': []
evidence page nulls -> curricula=0, courses=0, rules=0
non_empty_prereqs: []
gaps missing UNMENTIONED/PENDING: []
gaps mentioning EXPLICIT_NONE: []
coverage != PARTIAL: []
tracks breakdown (experimental/double-degree highlights):
  cohort=2024 | major_code=080910T | program_track=数字贸易实验班 | track_name='数字贸易实验班' | major_name=数据科学与大数据技术专业（数字贸易实验班）
  cohort=2025 | major_code=080910T | program_track=数字贸易实验班 | track_name='数字贸易实验班' | major_name=数据科学与大数据技术专业（数字贸易实验班）
  cohort=2024 | major_code=030101T+080910T | program_track=none | track_name=None | major_name=法学、数据科学与大数据技术
  cohort=2024 | major_code=080910T+020303 | program_track=none | track_name=None | major_name=数据科学与大数据技术、保险学
  cohort=2025 | major_code=080910T+020303 | program_track=none | track_name=None | major_name=数据科学与大数据技术、保险学
  cohort=2025 | major_code=030101T+080910T | program_track=none | track_name=None | major_name=法学、数据科学与大数据技术
sample gaps from uibe-2025-080910T-none:
  - 教学计划《大数据专业大类专业教学计划（2025）》：大数据专业大类共享教学计划，同时归属数据科学与大数据技术、信息管理与信息系统
  - 教学计划表课程学分合计 134 低于培养方案课程学分要求 142，差额可能来自未列出的通识通修课程或合并单元格课程行，未补齐
  - 目标学院培养方案全文未出现「需先修」表述，先修关系为 UNMENTIONED/PENDING，未声明无先修

=== E2: Spot-check 5 courses' credits against source TXT ===
  [uibe-2024-080910T-none] code=CMP330 name=程序设计基础 credits=4.0 page=10 (src=text/2024/09_信息学院本科培养方案.txt)
    TXT L867: CMP330 | 程序设计基础 | 64 | 4 | 1 | BDT213
    TXT L1866: CMP330 | 程序设计基础 | 1 | 4 | 信息学院 | CMP245 | Python 与大数据分析  ++
  [uibe-2024-080717T-none] code=BDT214 name=数据库系统与前沿技术 credits=4.0 page=28 (src=text/2024/09_信息学院本科培养方案.txt)
    TXT L447: BDT214 | 数据库系统与前沿技术 | 64 | 4 | 4 | 必修课 | BDT401
    TXT L833: BDT214 | 数据库系统与前沿技术 | 4 | 4 | 信息学院 | CMP143 | 信息检索与问答系统
  [uibe-2024-120102-none] code=CMP206 name=概率论与数理统计 credits=4.0 page=32 (src=text/2024/09_信息学院本科培养方案.txt)
    TXT L379: CMP206 | 概率论与数理统计 | 64 | 4 | 3 | 必修课 | CMP226
    TXT L1418: CMP206 | 概率论与数理统计 | 64 | 4 | 3 | 必修课 | 经管法
  [uibe-2025-080910T-none] code=CMP330 name=程序设计基础 credits=4.0 page=7 (src=text/2025/09_人工智能与数据科学学院本科培养方案.txt)
    TXT L169: CMP330 | 程序设计基础 | 64 | 4 | 1 | BDT209 | 数据结构与算法分析
    TXT L589: CMP330 | 程序设计基础 | 64 | 4 | 1 | 必修课 | CMP252
  [uibe-2025-080907T-none] code=AIT207 name=信号与系统 credits=3.0 page=61 (src=text/2025/09_人工智能与数据科学学院本科培养方案.txt)
    TXT L6362: AIT207 | 信号与系统 | 48 | 3 | 4 | BDT322 | 大数据处理系统
    TXT L6453: AIT207 | 信号与系统 | 48 | 3 | 4 | BDT322 | 大数据处理系统
EXIT_CE:0
```

### 3.5 Check D：审核 CLI、语义直调与测试

命令 1：`D:\anaconda3\python.exe ..\zhifu-m3-phase2\scripts\run_credit_audit.py --curriculum uibe-2025-080910T-none --all --practice-credits 28`（退出码 `0`）

```json
{
  "curriculum": {
    "cohort": 2025,
    "major_code": "080910T",
    "program_track": "none",
    "curriculum_id": "uibe-2025-080910T-none",
    "curriculum_version": "1"
  },
  "rule_issues": [
    {
      "rule_id": "grad-course_credits-2025-080910T-none",
      "status": "FAIL",
      "message": "已获课程学分 134，要求 142，尚差 8",
      "code": null,
      "course_codes": [],
      "evidence_level": "SOURCE_BACKED",
      "source_ref": "2025/09_人工智能与数据科学学院本科培养方案.pdf",
      "curriculum": {
        "cohort": 2025,
        "major_code": "080910T",
        "program_track": "none",
        "curriculum_id": "uibe-2025-080910T-none",
        "curriculum_version": "1"
      },
      "verified_at": null,
      "unknown_reason": null
    },
    {
      "rule_id": "grad-min_total_credits-2025-080910T-none",
      "status": "FAIL",
      "message": "课程学分+实践学分合计 162，毕业最低要求 170，尚差 8",
      "code": null,
      "course_codes": [],
      "evidence_level": "SOURCE_BACKED",
      "source_ref": "2025/09_人工智能与数据科学学院本科培养方案.pdf",
      "curriculum": {
        "cohort": 2025,
        "major_code": "080910T",
        "program_track": "none",
        "curriculum_id": "uibe-2025-080910T-none",
        "curriculum_version": "1"
      },
      "verified_at": null,
      "unknown_reason": null
    },
    {
      "rule_id": "grad-practice_credits-2025-080910T-none",
      "status": "PASS",
      "message": "已获实践教学学分 28，要求 28",
      "code": null,
      "course_codes": [],
      "evidence_level": "SOURCE_BACKED",
      "source_ref": "2025/09_人工智能与数据科学学院本科培养方案.pdf",
      "curriculum": {
        "cohort": 2025,
        "major_code": "080910T",
        "program_track": "none",
        "curriculum_id": "uibe-2025-080910T-none",
        "curriculum_version": "1"
      },
      "verified_at": null,
      "unknown_reason": null
    },
    {
      "rule_id": "cat-通识课程-2025-080910T-none",
      "status": "UNKNOWN",
      "message": "培养方案课程目录中「通识课程」课程学分合计不足 14，课程目录可能未完整列出该类别，需提供外部核验的分类学分",
      "code": null,
      "course_codes": [],
      "evidence_level": "UNKNOWN",
      "source_ref": null,
      "curriculum": {
        "cohort": 2025,
        "major_code": "080910T",
        "program_track": "none",
        "curriculum_id": "uibe-2025-080910T-none",
        "curriculum_version": "1"
      },
      "verified_at": null,
      "unknown_reason": "通识课程课程目录不完整"
    },
    {
      "rule_id": "cat-通修课程-2025-080910T-none",
      "status": "UNKNOWN",
      "message": "培养方案课程目录中「通修课程」课程学分合计不足 64，课程目录可能未完整列出该类别，需提供外部核验的分类学分",
      "code": null,
      "course_codes": [],
      "evidence_level": "UNKNOWN",
      "source_ref": null,
      "curriculum": {
        "cohort": 2025,
        "major_code": "080910T",
        "program_track": "none",
        "curriculum_id": "uibe-2025-080910T-none",
        "curriculum_version": "1"
      },
      "verified_at": null,
      "unknown_reason": "通修课程课程目录不完整"
    },
    {
      "rule_id": "cat-专业课程-2025-080910T-none",
      "status": "PASS",
      "message": "专业课程已获 108 学分，要求 64",
      "code": null,
      "course_codes": [],
      "evidence_level": "SOURCE_BACKED",
      "source_ref": "2025/09_人工智能与数据科学学院本科培养方案.pdf",
      "curriculum": {
        "cohort": 2025,
        "major_code": "080910T",
        "program_track": "none",
        "curriculum_id": "uibe-2025-080910T-none",
        "curriculum_version": "1"
      },
      "verified_at": null,
      "unknown_reason": null
    }
  ],
  "coverage": "PARTIAL",
  "unknown_reason": "通识课程课程目录不完整",
  "evidence_refs": [
    "2025/09_人工智能与数据科学学院本科培养方案.pdf"
  ],
  "audited_at": "2026-12-08T05:46:23.662633Z",
  "simulated": false
}
```

命令 2：往返反序列化与 `audit_credit` 语义实测（退出码 `0`）

```text
=== D1 roundtrip validation ===
validated type=CreditAuditResult, curriculum_id=uibe-2025-080910T-none, coverage=PARTIAL, simulated=False, issues=6, evidence_refs=['2025/09_人工智能与数据科学学院本科培养方案.pdf']

=== D2: Direct audit_credit semantics ===

--- D2.1 missing practice_credits (uibe-2025-080910T-none --all) ---
coverage=PARTIAL | simulated=False | unknown_reason='实践学分缺失或存在未映射课程'
  grad-course_credits-2025-080910T-none: status=FAIL, code=None, level=SOURCE_BACKED, unknown_reason=None, msg=已获课程学分 134，要求 142，尚差 8
  grad-min_total_credits-2025-080910T-none: status=UNKNOWN, code=None, level=UNKNOWN, unknown_reason='实践学分缺失或存在未映射课程', msg=毕业最低总学分需要课程学分、实践教学学分且无未映射课程才能核对
  grad-practice_credits-2025-080910T-none: status=UNKNOWN, code=None, level=UNKNOWN, unknown_reason='缺少实践教学学分', msg=未提供实践教学学分，无法核对实践学分要求
  cat-通识课程-2025-080910T-none: status=UNKNOWN, code=None, level=UNKNOWN, unknown_reason='通识课程课程目录不完整', msg=培养方案课程目录中「通识课程」课程学分合计不足 14，课程目录可能未完整列出该类别，需提供外部核验的分类学分
  cat-通修课程-2025-080910T-none: status=UNKNOWN, code=None, level=UNKNOWN, unknown_reason='通修课程课程目录不完整', msg=培养方案课程目录中「通修课程」课程学分合计不足 64，课程目录可能未完整列出该类别，需提供外部核验的分类学分
  cat-专业课程-2025-080910T-none: status=PASS, code=None, level=SOURCE_BACKED, unknown_reason=None, msg=专业课程已获 108 学分，要求 64

--- D2.2 unmapped course ['NOT_A_COURSE_999'] + practice_credits=28 ---
coverage=PARTIAL | simulated=False | unknown_reason='存在未映射课程，学分合计不可信'
  audit-completed-courses: status=UNKNOWN, code=UNKNOWN_COURSE, level=UNKNOWN, unknown_reason='存在未映射课程，学分合计不可信', msg=以下已完成课程不在该培养方案课程目录中，未计入学分：NOT_A_COURSE_999
  grad-course_credits-2025-080910T-none: status=FAIL, code=None, level=SOURCE_BACKED, unknown_reason=None, msg=已获课程学分 0，要求 142，尚差 142
  grad-min_total_credits-2025-080910T-none: status=UNKNOWN, code=None, level=UNKNOWN, unknown_reason='实践学分缺失或存在未映射课程', msg=毕业最低总学分需要课程学分、实践教学学分且无未映射课程才能核对
  grad-practice_credits-2025-080910T-none: status=PASS, code=None, level=SOURCE_BACKED, unknown_reason=None, msg=已获实践教学学分 28，要求 28
  cat-通识课程-2025-080910T-none: status=UNKNOWN, code=None, level=UNKNOWN, unknown_reason='通识课程课程目录不完整', msg=培养方案课程目录中「通识课程」课程学分合计不足 14，课程目录可能未完整列出该类别，需提供外部核验的分类学分
  cat-通修课程-2025-080910T-none: status=UNKNOWN, code=None, level=UNKNOWN, unknown_reason='通修课程课程目录不完整', msg=培养方案课程目录中「通修课程」课程学分合计不足 64，课程目录可能未完整列出该类别，需提供外部核验的分类学分
  cat-专业课程-2025-080910T-none: status=UNKNOWN, code=None, level=UNKNOWN, unknown_reason='专业课程课程目录不完整', msg=培养方案课程目录中「专业课程」课程学分合计不足 64，课程目录可能未完整列出该类别，需提供外部核验的分类学分

--- D2.3 extra: all 6 rules PASS on PARTIAL curriculum -> still PARTIAL ---
statuses=['PASS', 'PASS', 'PASS', 'PASS', 'PASS', 'PASS']
coverage=PARTIAL, unknown_reason='培养方案覆盖状态为 PARTIAL，审核结论不升为 VERIFIED'

--- D2.4b CLI --simulated ---
coverage=PARTIAL | simulated=True | unknown_reason='通识课程课程目录不完整'

--- D2.4c simulated=True on VERIFIED curriculum with all PASS -> capped PARTIAL ---
coverage=PARTIAL | simulated=True | unknown_reason='模拟数据'
  grad-course_credits-test: status=PASS, code=None, level=SOURCE_BACKED, unknown_reason=None, msg=已获课程学分 10，要求 10

--- D2.5 ImportBundle-schema Prerequisite passed to audit_credit (expected FAIL, actual?) ---
coverage=PENDING | simulated=False | unknown_reason='该培养方案没有可审核的规则'
EXIT_D2:0
```

命令 3：临时工作树原样测试（退出码均 `0`）

```text
$ D:\anaconda3\python.exe -m pytest tests/test_credit_audit.py -q
.......                                                                  [100%]
7 passed in 3.47s
EXIT_PYTEST_AUDIT:0

$ D:\anaconda3\python.exe -m pytest tests/test_contracts_rc4.py -q
....                                                                     [100%]
4 passed in 3.56s
EXIT_PYTEST_RC4:0
```

### 3.6 Check F & G：规划兼容性桥接、叠加全量测试与主工作树基线

命令 1：临时工作树叠加后桥接求解实跑（退出码 `0`）

```text
=== F2: Bridge ImportBundle -> planning.Course/PrerequisiteRule -> solve -> export + v3 payload ===
Mapped curriculum=uibe-2025-080910T-none: courses=47, prerequisites=0, catalog_evidence_state=PARTIAL
Sample courses: completed=['CMP330'], candidates=['BDT209', 'CMP252', 'BDT215']
solve() -> status=OK, candidates=2, errors=[], warnings=['以下课程缺少已核实的教学班或上课时间，时间冲突项将标记为 UNKNOWN（未补默认时间）：BDT209, CMP252, BDT215。']
  candidate req-m3-phase2-accept-001-PLAN-A: courses=['BDT209', 'BDT215'], credits=8.0, valid=True, has_unknown=True, unknown_count=3
    PREREQUISITE_MET statuses=['UNKNOWN'] (all UNKNOWN=True)
    hard_issues=[('COURSE_EXISTS', 'UNKNOWN', 'UNKNOWN'), ('ALREADY_COMPLETED', 'PASS', 'COMPUTED'), ('PREREQUISITE_MET', 'UNKNOWN', 'UNKNOWN'), ('TIME_CONFLICT', 'UNKNOWN', 'UNKNOWN'), ('CREDIT_BOUNDS', 'PASS', 'USER_DECLARED')]
  candidate req-m3-phase2-accept-001-PLAN-B: courses=['BDT209', 'CMP252'], credits=7.0, valid=True, has_unknown=True, unknown_count=3
    PREREQUISITE_MET statuses=['UNKNOWN'] (all UNKNOWN=True)
    hard_issues=[('COURSE_EXISTS', 'UNKNOWN', 'UNKNOWN'), ('ALREADY_COMPLETED', 'PASS', 'COMPUTED'), ('PREREQUISITE_MET', 'UNKNOWN', 'UNKNOWN'), ('TIME_CONFLICT', 'UNKNOWN', 'UNKNOWN'), ('CREDIT_BOUNDS', 'PASS', 'USER_DECLARED')]
export_plan_result + build_v3_planning_payload OK! planning_status=OK, plan_candidates=2, roundtrip_valid=True
EXIT_F2:0
```

命令 2：临时工作树叠加后回归测试与评测（退出码均 `0`）

```text
=== F3.1: pytest tests/planning tests/test_contracts_rc3.py -q ===
........................................................................ [ 76%]
......................                                                   [100%]
94 passed in 12.27s
EXIT_F3_1:0

=== F3.2: eval/run_planner_eval.py ===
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
EXIT_F3_2:0

=== F3.3: Full pytest tests --ignore=tests/test_qwen_provider.py -q ===
........................................................................ [ 25%]
........................................................................ [ 50%]
........................................................................ [ 75%]
.......................................................................  [100%]
287 passed in 14.01s
EXIT_F3_3:0
```

命令 3：主工作树只读基线（`feature/member4-planning`，`c08a503`，退出码均 `0`）

```text
=== G1: Main worktree pytest tests/planning -q ===
........................................................................ [ 93%]
.....                                                                    [100%]
77 passed in 6.72s
EXIT_G1:0

=== G2: Main worktree pytest tests/test_contracts_rc3.py -q ===
.................                                                        [100%]
17 passed in 4.96s
EXIT_G2:0
```

---

## 4. 总体结论与问题清单

### 4.1 总体结论

- **验收结论**：**有条件通过（消费侧规划兼容性与 ImportBundle 暂存入库冒烟通过）**。
- **通过理由**：
  1. `data/curriculum_target.json`（14 方案 / 985 课 / 78 规则 / 0 先修）完全满足 `ImportBundle` 校验、源文件 SHA256 校验、暂存入库及幂等复跑；证据页码零空值、先修三态诚实（全部 `UNMENTIONED/PENDING`、无冒充 `EXPLICIT_NONE`）、5 门课程学分与源 TXT 一致。
  2. 我方规划求解模块 `planning/` 可经最小适配桥接端到端消费该数据集，诚实将 `PREREQUISITE_MET` 判为 `UNKNOWN`（`has_unknown=True`）并成功导出 RC4 `PlanningResultPayload`；叠加后全量测试 **287 passed**、规划核心与 RC3 契约 **94 passed**、评测集 **14/14 PASS**。
  3. 契约文件（`backend/app/contracts/v3.py`）与数据库模块（`backend/app/db/`）相对 `rc4`（`d0a0d4f`）零漂移。
- **放行前提**：
  1. 正式数据库事务/幂等/激活机制验收结论，以及 `contracts-v3` 冻结 SHA 正式公告，仍由组员 3 最终确认并发布；
  2. 组员 3 明确 `data/curriculum_target.audit.json` 与 `official-supplement` 的预期消费方（见 P1-1）；
  3. 在任何携带非空 `prerequisites` 的 `ImportBundle` 接入 `audit_credit` 之前，必须修复 `_audit_prereq` 字段结构不匹配缺陷（见 P1-2）。

### 4.2 问题清单（按 P0 / P1 / P2 分级）

| 编号 | 级别 | 位置 | 问题描述与实测证据 | 建议处理 |
| --- | --- | --- | --- | --- |
| **P1-1** | **P1** | `data/curriculum_target.audit.json`、`data/general_requirements.json` | 本基线（`a4f0a73`）内除生成脚本 `scripts/extract_target_curricula.py` 与文档外，**没有任何校验器或业务模块消费 `audit.json`、`general_requirements.json` 或识别 `kind="official-supplement"`**；`audit_credit` 仅解析 `curriculum_target.json` 中 `rules[].description` 与调用参数。 | 请组员 3 / 数据侧指明 `official-supplement` 补充件的预期消费方（如后端导入校验器跳过识别、或后续由 `CreditAudit`/通识学分模块消费），避免形成无人消费的孤立产物。 |
| **P1-2** | **P1** | `backend/app/audit/credit_audit.py`（L227–265）、`tests/test_credit_audit.py`（L90–122） | `_audit_prereq()` 读取 `p.get("target_course")["code"]` 与 `[c.get("code") for c in p.get("required_courses")]`（沿用 Phase 1 样例格式），与 `ImportBundle` 的 `Prerequisite` 契约（`course_code: str`、`required_courses: list[str]`）不匹配。实测传入符合 `ImportBundle` 的 `VERIFIED` 先修规则会被静默跳过（返回 `coverage=PENDING, unknown_reason="该培养方案没有可审核的规则"`）；当前仅因目标学院 14 方案先修全为空数组而被掩盖。 | 统一改为按 `ImportBundle.Prerequisite` 口径读取 `course_code` 与 `required_courses: list[str]`，并同步更新 `tests/test_credit_audit.py::test_prereq_rules` 夹具使其通过 `ImportBundle` 校验。 |
| **P2-1** | **P2** | `backend/app/audit/credit_audit.py`（L124–131、L174–191） | ① 分类学分分支要求 `any(courses[c].get("category") == cat for c in known)`，导致学生未修该类别任何课程时，即使目录内该类课程学分充足（如 `uibe-2025-080910T-none` 专业课程 108 ≥ 64），也误报 `UNKNOWN("专业课程课程目录不完整")` 而非 `FAIL("已获 0 学分，尚差 64")`；② 存在未映射课程（`unknown` 非空）时，`kind == "total"` 判 `UNKNOWN`，但 `kind == "course"` 仍直接判 `FAIL`。 | ① 分类目录完整性判断应仅基于目录总额 `sum(category) >= target`，不应依赖 `known` 非空；② 存在未映射课程时，`course` 规则建议与 `total` 保持一致（或显式标注因未映射课程存在不确定性）。 |
| **P2-2** | **P2** | `docs/member2/phase2-target-colleges.md`（L12） | 交付文档称 `data/curriculum_target.audit.json` 「按 `curriculum_id` 索引」，但实际结构中 `curricula` 为包含 `{"key": ..., "audit": ...}` 的 JSON 数组（`list`），并非以 `curriculum_id` 为键的字典。 | 更新文档措辞为「按 14 个培养方案五字段 `key` 排列的列表」，减少下游解析误解。 |
| **P2-3** | **P2** | 合并口径与 `artifacts/contracts-v3-rc4/verification.md`（L26） | ① `2a4632e` 实际是 `rc4 -> feature/phase2-target-colleges`，并非合入 `rc4`；② `verification.md` 所记组员 4 分支头仍为旧提交 `3ef5049`（当前远端为 `c08a503`），且提及的提交 `0278d48` 在远端仓库中不存在（`git cat-file -t` 退出码 128）。 | 请组员 3 核实 `0278d48` 来源并在下一版验收/冻结记录中将组员 4 基线同步为 `c08a503`。 |

> **说明**：本次验收未发现 **P0** 级阻塞缺陷（契约零漂移、ImportBundle 与规划求解主链路均无阻塞）。

---

## 5. 给组员 3 的答复要点

1. **ImportBundle 导入交叉冒烟结果**：已基于 `a4f0a73` 实跑 `ImportBundle.model_validate`（14 方案 / 985 课 / 78 规则 / 0 先修全部通过）；从 `origin/data/uibe-curriculum-2024-2025` 提取所需 4 份 PDF 原件（SHA256 全部精确匹配），在临时 SQLite 库完成 `migrate(demo=True)`、`dry-run`（14 `would_stage`，零写入）、首次 `apply=True`（14 `staged` 入 `curriculum_import_stage`，正式 `curricula` 表 0 行未误激活）、14/14 读回核验，以及二次 `apply=True` 幂等复跑（14 `unchanged`）。数据库事务、幂等与正式激活的最终验收结论仍请你方把关。
2. **`audit.json` 元数据与审核模块核验结果**：已核实 `a4f0a73` 为 `curriculum_target.audit.json` 补齐了 `schema_version=1`、`kind="official-supplement"`、`note`（与 `general_requirements.json` 口径一致，14 个方案键与主文件一致），但全树除提取脚本与说明文档外暂无任何消费方，`audit_credit` 也不读该文件，请指明预期消费方；另请留意我们实测发现的 `credit_audit.py::_audit_prereq` 与 `ImportBundle.Prerequisite` 字段结构不匹配（P1-2）及分类学分空已修误报 `UNKNOWN`（P2-1）。
3. **验收基线与契约一致性**：本次消费侧验收基于 `origin/feature/phase2-target-colleges` 顶端 `a4f0a73`；已核实 `backend/app/contracts/v3.py` 与 `backend/app/db/` 与 `origin/codex/contracts-v3-rc4`（`d0a0d4f`）**逐字一致（零漂移）**；我方规划模块（`c08a503`）叠加实测全量 `287 passed`（其中规划 + RC3 `94 passed`、评测 `14/14`），端到端消费 `uibe-2025-080910T-none` 求解与 V3 载荷导出通过。
4. **分支方向澄清与冻结公告归属**：经核查，`origin/codex/contracts-v3-rc4` 分支头仍停留在 `d0a0d4f` 未变动，`2a4632e` 实际是将 `rc4` 合入 `feature/phase2-target-colleges`（而非合入 `rc4`）。因此 `contracts-v3` 的最终冻结 SHA 正式公告仍需由你确认后统一发出。
5. **顺带提醒 RC4 验收遗留待确认项**：
   - **Q1**：`CompletedSourceType` 中 `qwen` 与无教务核验证据的 `system` 来源映射规则仍待书面确认；
   - **Q2**：规划载荷 12 个内部辅助与情景字段（`selected_offerings`、`soft_score_detail`、`diff_summary`、`unmet_preferences`、`evidence_refs`、`label`、`step_count`、`simulated_result`、`result_label`、`persistence_notice`、`change`、`baseline_result`）是否纳入外层契约或明确外层不消费仍待确认；
   - **Q3**：`planning/adapter.py` 中 3 个兼容入口（`completed_input` / `prerequisite_input` / `planning_payload`）及 `ScopeError` 异常桥接归属仍待确认；
   - **`verification.md` 基线同步**：`artifacts/contracts-v3-rc4/verification.md` 第 26 行记录的我方规划基线仍为 `3ef5049`（当前远端 `origin/feature/member4-planning` 为 `c08a503`），且同句引用的提交 `0278d48` 在远端仓库中不存在，请一并澄清修正。

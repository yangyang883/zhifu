# 组员 4 规划求解模块契约评审与确认（D1）

## 1. 评审范围与依据

- **评审的三份公共契约（`backend/app/contracts/v3.py`）**：
  1. `origin/main`：提交 `cf6e3206a5ebda58d9f4111c0ab785383f6c24ab`（`cf6e320`，`2026-12-03 21:30:42 +0800`，初始脚手架版）。
  2. `origin/feature/member3-d01-contracts`：提交 `b77858ba3e67e94ef0192021ed075e1781cca4db`（`b77858b`，`2026-12-04 21:49:27 +0800`，D1 契约与 `CreditAuditResult` 版）。
  3. `origin/release/contracts-v3-rc1`（标签 `contracts-v3.0-rc1`）：提交 `d724d79472a119527f184fe571438f61be50c832`（`d724d79`，`2026-12-05 12:00:11 +0800`，最新候选版，已包含前两份的全部演化内容；本次评审以该候选版为主要比对基准）。
- **交接文档依据**：`origin/release/contracts-v3-rc1` 中的 `docs/handoff/d01/member4-planner-contract.md`。
- **规划模块对照代码**：分支 `feature/planning-d4-d6`（已同步至 `feature/planning-d7`），提交 `9ee9d9cb0f440de63bf6ca383db6031317447efa`（`9ee9d9c`），涵盖 `planning/contracts.py`、`planning/validators.py`、`planning/hard_rules.py`、`planning/score.py`、`planning/solver.py`、`planning/relaxation.py`、`planning/scenario.py` 与 `planning/mock_solver.py`（56 条单元测试与 14 条评测用例全部通过）。

## 2. 确认项

逐条回应 `docs/handoff/d01/member4-planner-contract.md` 对组员 4 提出的确认要求：

1. **五字段培养方案键（`CurriculumKey`）及跨方案隔离**：**同意**。
   - 规划模块直接复用 `backend.app.contracts.v3.CurriculumKey`（`cohort: Literal[2024, 2025]` 及 4 个非空字符串字段），不自行重定义或删改字段；请求与上下文方案键不一致、或混入其他 `curriculum_id` 的课程/先修规则/教学班时整次拒绝。
   - 落实位置：`planning/contracts.py`（导入 `CurriculumKey`）、`planning/validators.py::validate_plan_input`、`planning/hard_rules.py::_check_course_exists` / `_check_prerequisite_met` / `_check_time_conflict`。

2. **`RuleIssue` 基础三字段与三态枚举（`PASS`/`FAIL`/`UNKNOWN`）**：**同意基础三字段与三态枚举，字段扩展差异见第 3 节 M-03**。
   - 规划模块所有检查项的 `status` 严格限定为 `Literal["PASS", "FAIL", "UNKNOWN"]`，并提供 `RuleIssue.to_v3_rule_issue()` 保留 `rule_id`、`status`、`message` 最小兼容输出。
   - 落实位置：`planning/contracts.py::RuleIssue`、`planning/hard_rules.py::check_hard_constraints`。

3. **`PlanVersion` 版本元数据边界（不改动字段、类型与状态枚举）**：**同意**。
   - 规划模块不修改 `PlanVersion` 的任何字段、版本号正整数约束或状态枚举（`draft`/`confirmed`/`superseded`/`simulation`）；候选方案内容由规划侧 `PlanCandidate` 承载，版本持久化由组员 3 编排器与数据库层负责。
   - 落实位置：`planning/contracts.py::PlanCandidate` / `PlanResult`。

4. **`UNKNOWN` 不等同于无解（UNSAT）**：**同意**。
   - 规划模块仅在没有任何不含 `FAIL` 的候选组合时才判为 `UNSAT`；不含 `FAIL` 但含 `UNKNOWN` 的候选完整保留并标记 `valid=True`、`has_unknown=True`、`unknown_count > 0`；目录本身为 `PENDING` 导致缺乏依据时，`explain_infeasible` 返回 `status="UNKNOWN"` 而非 `UNSAT`。
   - 落实位置：`planning/hard_rules.py::summarize_hard_issues`、`planning/solver.py::solve`、`planning/relaxation.py::explain_infeasible`。

5. **情景模拟隔离语义（只读、不落库、标记 `simulation`/`SCENARIO`）**：**同意**。
   - 情景模拟先对 `PlanRequest` 和 `CurriculumContext` 做深拷贝，只在内存副本上求解，返回 `ScenarioResult(label="SCENARIO", persisted=False)` 与非持久化提示，绝不改动原输入或写入正式方案版本；对外映射 `PlanVersion` 时状态固定为 `"simulation"`。
   - 落实位置：`planning/scenario.py::simulate_scenario`、`planning/contracts.py::ScenarioResult`。

6. **学生与完整方案键归属一致性**：**同意**。
   - `PlanRequest` 与 `PlanResult` 均强制携带 `student_id` 与完整 `curriculum: CurriculumKey`，保证对外响应与外层学生、方案归属一致。
   - 落实位置：`planning/contracts.py::PlanRequest` / `PlanResult`。

## 3. 必须修改项

### M-01：响应结构 `ChatTurnResponse` 缺少承载结构化规划结果的字段

- **现状**：在最新候选契约 `release/contracts-v3-rc1`（`d724d79`）中，`ChatTurnResponse` 关于规划输出仅有 `plans: list[str]`（纯文本列表）和只存版本元数据的 `plan: Optional[PlanVersion]`，没有任何字段可承载结构化候选方案、软约束评分明细、枚举截断状态、无解原因、放宽建议与情景模拟变化。
- **对规划模块的影响**：`planning/solver.py::solve`、`planning/relaxation.py` 与 `planning/scenario.py` 产出的完整可核查数据无法通过公共契约透传给前端（组员 5）和解释生成层（组员 1），强行压成 `list[str]` 会丢失选中的教学班、未知项标记、A/B 差异、未满足偏好与放宽建议。
- **建议的修改方法**：在 `backend/app/contracts/v3.py` 中新增规划响应子模型并在 `ChatTurnResponse` 增加可选字段（沿用规划模块现有字段名以减少转换成本）：
  - `SoftScoreSummary`：`total_score: float`、`item_scores: dict[str, float]`、`neutral_scored_items: dict[str, float]`、`weights: dict[str, float]`、`unknown_items: list[str]`、`unmet_preferences: list[str]`、`summary: str`、`based_on_simulated_schedule: bool`。
  - `PlanCandidatePayload`：`candidate_id: Identifier`、`course_codes: list[str]`、`total_credits: float`、`valid: bool`、`has_unknown: bool`、`unknown_count: int`、`hard_issues: list[RuleIssue]`、`soft_score_detail: Optional[SoftScoreSummary]`、`selected_offerings: dict[str, str]`、`diff_summary: Optional[str]`、`unmet_preferences: list[str]`、`evidence_refs: list[str]`、`label: Identifier`、`is_simulated: bool`。
  - `RelaxationSuggestionPayload`：`suggestion_id: Identifier`、`step_count: Literal[1, 2]`、`action_type: Literal["REMOVE_CANDIDATE_COURSE", "RELAX_CREDIT_MIN", "RELAX_CREDIT_MAX", "REMOVE_REQUIRED_COURSE", "REMOVE_TWO_CANDIDATE_COURSES", "RELAX_CREDIT_AND_REMOVE_COURSE"]`、`description: Identifier`、`removed_courses_count: int`、`relaxation_magnitude: float`、`verified_valid_candidate_count: int`、`target_courses: list[str]`、`new_min_credits: Optional[float]`、`new_max_credits: Optional[float]`。
  - `InfeasibilityPayload`：`status: Literal["UNSAT", "UNKNOWN"]`、`truncated: bool`、`enumerated_count: int`、`summary: str`、`failed_check_counts: dict[str, int]`、`top_conflict_pairs: list[str]`、`most_involved_courses: list[str]`。
  - `ScenarioDiffPayload`：`added_courses: list[str]`、`removed_courses: list[str]`、`credit_delta: float`、`hard_constraint_changes: list[str]`、`score_delta: Optional[float]`、`summary: str`。
  - 在 `ChatTurnResponse` 中新增可选字段：`plan_candidates: list[PlanCandidatePayload] = Field(default_factory=list)`、`planning_status: Optional[Literal["OK", "INSUFFICIENT_CANDIDATES", "UNSAT", "UNKNOWN", "INVALID"]] = None`、`truncated: Optional[bool] = None`、`enumerated_count: Optional[int] = None`、`infeasibility: Optional[InfeasibilityPayload] = None`、`relaxations: list[RelaxationSuggestionPayload] = Field(default_factory=list)`、`scenario_diff: Optional[ScenarioDiffPayload] = None`。
- **建议由谁修改**：**组员 3**（维护 `backend/app/contracts/v3.py`），组员 4 配合校验字段语义。

### M-02：公共契约缺少学生已修课程数据结构，无法表达通过、不及格、在修三种状态

- **现状**：三份公共契约（含 `contracts-v3.0-rc1`）中均未定义已修课程模型（`CompletedCourse` 或等价结构），无任何字段可表达课程修读状态。
- **对规划模块的影响**：规划模块的先修检查与已修排除检查（`ISSUE-05`）依赖三种修读状态：`PASSED`（满足先修并从待选剔除）、`FAILED`（不满足先修但允许重修不剔除）、`IN_PROGRESS`（不剔除且先修判 `UNKNOWN` 待核实）。若公共契约缺失该结构，编排器无法向规划模块传入真实修读状态，将导致挂科或在修课程被误判。
- **建议的修改方法**：在 `backend/app/contracts/v3.py` 中新增公共模型 `CompletedCourseRecord`（或 `CompletedCourse`），字段沿用规划模块定义：
  - `course_code: Identifier`
  - `completion_status: Literal["PASSED", "FAILED", "IN_PROGRESS"]`（公共契约层建议**设为必填**，避免上游漏传）
  - `source_type: Literal["VERIFIED", "USER_DECLARED", "SIMULATED"]`（或由适配层从 `Source` 映射）
  - `confirmed: bool = False`
  - `curriculum_id: Optional[Identifier] = None`
- **建议由谁修改**：**组员 3** 在 `backend/app/contracts/v3.py` 中定义结构，**组员 2** 确认与学业审核/规则引擎的数据口径一致。

### M-03：`RuleIssue` 在公共契约与规划模块中的字段不一致

- **现状**：`contracts-v3.0-rc1` 与 `planning/contracts.py` 的 `RuleIssue` 同名但字段集合不同，且 RC1 启用了 `ConfigDict(extra="forbid")`，直接透传会触发校验错误。对照如下：

| 字段名 | 公共契约 `contracts-v3.0-rc1` | 规划模块 `planning/contracts.py` | 差异说明 |
| --- | --- | --- | --- |
| `rule_id` | `str`（必填） | `NonEmptyStr`（必填） | 一致（规划侧更严格禁止空白） |
| `status` | `Literal["PASS", "FAIL", "UNKNOWN"]` | `Literal["PASS", "FAIL", "UNKNOWN"]` | 完全一致 |
| `message` | `str`（必填） | `NonEmptyStr`（必填） | 一致 |
| `source_ref` | `Optional[Identifier] = None` | `str \| None = None` | 基本一致（需注意空白字符串处理） |
| `curriculum` | `Optional[CurriculumKey] = None` | 无（使用 `curriculum_id: NonEmptyStr`） | **不一致**：RC1 用完整五字段键，规划侧仅存 `curriculum_id` |
| `verified_at` | `Optional[datetime] = None` | 无 | **不一致**：RC1 校验规定有 `verified_at` 时必须同时有 `source_ref`、`curriculum` 且非 `UNKNOWN` |
| `unknown_reason` | `Optional[Identifier] = None` | 无（原因写在 `message` 中） | **不一致**：RC1 仅允许 `status=="UNKNOWN"` 时填写 |
| `code` | 无 | `NonEmptyStr`（如 `TIME_CONFLICT`） | **RC1 缺失**：前端/编排器无法按稳定规则码分流 |
| `course_codes` | 无 | `list[str]` | **RC1 缺失**：无法直接高亮冲突涉及的课程 |
| `evidence_level` | 无 | `Literal["COMPUTED", "SOURCE_BACKED", "USER_DECLARED", "UNKNOWN"]` | **RC1 缺失**：无法区分校方规则与学生自声明限制 |

- **对规划模块的影响**：现有 `to_v3_rule_issue()` 仅输出 3 字段，转换为 RC1 `RuleIssue` 时会丢失 `code`、`course_codes`、`evidence_level`；若直接带多余字段传给 RC1 模型则会被 `extra="forbid"` 拒绝。
- **建议的修改方法**：采用**两步分工**：
  1. **契约侧（组员 3）**：建议在 `v3.RuleIssue` 中增加两个可选字段 `code: Optional[Identifier] = None` 与 `course_codes: list[Identifier] = Field(default_factory=list)`，便于编排器与前端识别冲突类型及涉及课程；
  2. **适配层（组员 4）**：在后续 `planning/adapter.py` 中完成 `curriculum_id -> curriculum`（补全完整 `CurriculumKey`）、`status=="UNKNOWN"` 时填充 `unknown_reason`（取自 `message`），以及在未核实/模拟数据时保持 `verified_at=None` 以满足 RC1 校验器约束。理由：避免在 `planning/` 中重复定义 `v3` 契约，同时不破坏 RC1 已有的严格证据校验。
- **建议由谁修改**：**组员 3** 评估补充可选字段 `code`/`course_codes`，**组员 4** 在适配层完成 `curriculum`/`unknown_reason`/`verified_at` 映射。

### M-04：证据状态与证据/来源等级的名称和取值不一致

- **现状**：公共契约与规划模块在“核实覆盖状态”上取值一致但类型名不同，在“数据来源/证据等级”上名称和取值均不同。对照如下：

| 维度 | 公共契约 `contracts-v3.0-rc1` | 规划模块 `planning/contracts.py` | 差异与建议 |
| --- | --- | --- | --- |
| 核实状态（三态） | `CoverageStatus = Literal["VERIFIED", "PARTIAL", "PENDING"]` | `EvidenceState = Literal["VERIFIED", "PARTIAL", "PENDING"]` | **取值完全一致，仅别名不同**；适配层可直接透传，无需映射 |
| 规则/数据证据等级 | 无直接等价类型；仅在 `RuleIssue` 上有 `source_ref` + `verified_at`，`CreditAuditResult` 上有 `simulated: bool` | `EvidenceLevel = Literal["COMPUTED", "SOURCE_BACKED", "USER_DECLARED", "UNKNOWN"]` | **RC1 缺失**：建议在 `v3.RuleIssue` 中可选补充 `evidence_level`，或在适配层将 `USER_DECLARED` 单独标注在说明/元数据中，确保校方硬约束与学生声明约束边界不混淆 |
| 来源类型 | `Source = Literal["mock", "qwen", "user", "system"]`（小写） | `CompletedSourceType = Literal["VERIFIED", "USER_DECLARED", "SIMULATED"]`（大写） | **名称与取值均不一致**：规划侧关注“是否经教务核实”，RC1 `Source` 关注“消息生成渠道”；建议在适配层建立显式映射（`system`+已核实 -> `VERIFIED`，`user` -> `USER_DECLARED`，`mock` -> `SIMULATED`），同时在公共契约文档中固定映射口径 |

- **对规划模块的影响**：若直接把 RC1 的 `Source`（如 `"qwen"`/`"user"`）传入 `CompletedCourse.source_type` 会触发 Pydantic 校验失败；若丢弃 `evidence_level`，前端无法区分“违反校方先修规则”与“违反学生自声明的硬性学分上限”。
- **建议由谁修改**：**组员 3** 与 **组员 4** 共同确认映射表（建议在 `contracts/v3.py` 保留 `CoverageStatus` 并可选增加 `evidence_level`），具体枚举转换由**组员 4** 在 `planning/adapter.py` 中落实。

## 4. 建议项

1. **明确 `IntentResult` 中“硬性学分限制”与“目标学分偏好”的表达约定**（不阻断契约冻结，建议组员 1 与组员 3 在 D2/D7 对齐）：目前 RC1 的 `StateDelta` 有 `goal.target_credits`（0–40 整数），`entities` 有 `target_credits`，`constraints` 为 `list[IntentConstraint]`。建议约定：学生说“最多/至少修 X 学分”写入 `IntentConstraint(key="credit_bounds", params={"min": ..., "max": ..., "hard": True})`；学生说“目标/想修 X 学分左右”写入 `goal.target_credits` 或 `entities["target_credits"]`，以便规划适配层准确设置 `credit_bounds_is_hard`。
2. **仓库根目录工程配置**：当前仅在 `tests/planning/conftest.py` 中处理了测试导入路径，建议由负责工程配置的成员（组员 3）在仓库根目录统一维护 `pyproject.toml`，解决非仓库根目录直接导入 `planning`/`backend` 的问题。

## 5. 对培养方案数据的需求（写给组员 2）

已确认 `origin/main`（提交 `c6e918b`）在 `data/curriculum-source/` 下导入了对外经济贸易大学教务处 2024 届（22 份）与 2025 届（23 份）共 45 份本科培养方案原件与提取文本（索引见 `data/curriculum-source/index.json`，来源见 `data/curriculum-source/SOURCE.json` 所记录的教务处页面 `https://jiaowu.uibe.edu.cn/rcpy/2024j/index.htm` 与 `https://jiaowu.uibe.edu.cn/rcpy/2025j/index.htm`）。规划模块不解析非结构化 PDF/TXT 原文，需要组员 2 在规则引擎/数据层提供以下结构化数据：

1. **五字段培养方案键（`CurriculumKey`）**：每套培养方案唯一标识，包含 `cohort`（`2024` 或 `2025`）、`major_code`、`program_track`（无方向时按约定填 `"none"`）、`curriculum_id`、`curriculum_version`，并附方案目录整体核实状态 `catalog_evidence_state`（`VERIFIED` / `PARTIAL` / `PENDING`）。
2. **课程目录（`Course` 列表）**：按上述方案键读取，每门课程包含 `course_code`、`course_name`、`credits`（非负浮点）、`course_group`、`curriculum_id`、`evidence_state`（`VERIFIED`/`PARTIAL`/`PENDING`）、`source_ref`（精确到培养方案文件与条目/页码）及 `is_simulated` 标记。
3. **先修规则（`PrerequisiteRule` 列表）**：包含 `rule_id`、`course_code`、`required_courses: list[str]`、`curriculum_id`、`evidence_state`、`source_ref`。
   - **关键要求**：**明确没有先修课的课程，必须提供一条 `required_courses=[]` 且 `evidence_state="VERIFIED"` 的记录**；尚未核实或原文未明确的课程请标为 `PARTIAL`/`PENDING` 或不返回记录，否则规划模块无法区分“确认无先修”与“先修待核实”。
4. **教学班与上课时间（`Offering` 列表，可缺失）**：每条包含 `offering_id`、`course_code`、`curriculum_id`、`time_slots`（每段含 `day_of_week` 1–7、`start_period` 1–14、`end_period` 1–14）、`evidence_state`、`source_ref`、`is_simulated`。无真实学期排课时允许返回空列表，规划模块会如实标 `UNKNOWN`，绝不补默认时间。
5. **学生已修课程记录（`CompletedCourse` 列表）**：每条必须能表达三种修读状态——`PASSED`（已通过）、`FAILED`（不及格，允许重修且不满足先修）、`IN_PROGRESS`（在修，不剔除且先修判 `UNKNOWN`），并附来源是否经教务核实标记。

## 6. 确认结论

**有条件确认**。

确认前提条件为第 3 节列出的全部 4 项必须修改项：
- **M-01**：在 `ChatTurnResponse` 中补充能够承载结构化候选方案、评分明细、枚举截断状态、无解原因与放宽建议及情景模拟变化的字段；
- **M-02**：在公共契约中新增能够表达 `PASSED`、`FAILED`、`IN_PROGRESS` 三种修读状态的已修课程数据结构；
- **M-03**：明确 `RuleIssue` 的字段差异处理方案（建议契约补可选 `code`/`course_codes`，适配层完成 `curriculum`/`unknown_reason`/`verified_at` 转换）；
- **M-04**：确认证据状态/证据等级与 `Source` 枚举之间的映射口径。

这些条件满足之后，组员 4 将编写规划模块与契约之间的适配层，并补充跨模块的集成测试。

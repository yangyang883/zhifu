# 智辅（PathPilot）组员 4 D1–D3 开发反馈文档

## 1. 提交信息

- **成员与阶段**：组员 4（规划求解工程师），D1 至 D3。
- **分支名**：`feature/planning-d1-d3`（基于 `main` 分支 `cf6e320` 切出）
- **代码提交 SHA**：`3e342de6083347134b78f5c2e6e094a45c26c960`（短 SHA：`3e342de`，提交信息：`feat(planning): 冻结规划契约，完成输入校验与硬约束第一版`）
- **PR 链接**：暂未创建 PR（可在 `https://github.com/yangyang883/zhifu/pull/new/feature/planning-d1-d3` 创建）
- **新增和修改的文件清单**（仅涉及 `planning/`、`tests/planning/` 与本反馈文档，未改动任何其他成员文件）：
  - `planning/__init__.py`：导出规划模块公共契约模型与核心入口函数。
  - `planning/contracts.py`：定义 D1 规划数据契约（`PlanRequest`、`CurriculumContext`、`RuleIssue`、`PlanCandidate`、`PlanResult`、`ValidationResult` 等），直接复用仓库 `backend/app/contracts/v3.py` 的 `CurriculumKey`，并为 D4–D6 预留字段。
  - `planning/mock_solver.py`：实现 D1 确定性 Mock 求解器 `solve_mock`，经输入校验后固定返回两个不同课程组合的 `MOCK` 候选方案。
  - `planning/validators.py`：实现 D2 输入校验与待选课程过滤函数 `validate_plan_input`，完成方案隔离、课程存在性校验、已修剔除、去重、缺失时间 `UNKNOWN` 标注以及已核实/模拟数据分离。
  - `planning/hard_rules.py`：实现 D3 第一版四项硬约束检查（`COURSE_EXISTS`、`ALREADY_COMPLETED`、`PREREQUISITE_MET`、`TIME_CONFLICT`）与结果汇总函数 `summarize_hard_issues`，不修改任何入参。
  - `planning/fixtures/multi_curriculum.json`：D1 多方案模拟测试数据（2024 级与 2025 级两套不同专业方案，含各自独有课程）。
  - `planning/fixtures/plan_2024_cs.json`：D2/D3 2024 级模拟计算机方案（含完整模拟排课时间、冲突样本与已核实先修规则）。
  - `planning/fixtures/plan_2024_fin.json`：D2/D3 2024 级模拟金融科技方案（故意留空全部上课时间，先修规则为 `PARTIAL`/`PENDING`）。
  - `planning/fixtures/plan_2025_ds.json`：D2/D3 2025 级模拟数据科学方案（含 2025 级独有课程，部分课程缺排课时间与先修规则）。
  - `tests/planning/test_planning_contract.py`：D1 契约结构、多方案隔离与 Mock 求解器稳定性测试（5 条用例）。
  - `tests/planning/test_plan_input.py`：D2 输入校验、去重、已修过滤、空待选、非法输入及缺失时间测试（8 条用例）。
  - `tests/planning/test_hard_constraints.py`：D3 四项硬约束 PASS/FAIL/UNKNOWN、跨方案拦截及入参不可变性测试（8 条用例）。
  - `docs/daily/planning_D1-D3_反馈.md`：本阶段开发反馈文档。

## 2. 实际运行结果

### 已运行的测试与静态检查命令

1. **规划模块单元测试（简要模式）**：
   - 命令：`python3 -m pytest tests/planning -q`
   - 真实输出：
     ```text
     .....................                                                    [100%]
     21 passed in 0.12s
     ```
   - 结果统计：**通过 21 条，失败 0 条，跳过 0 条**。

2. **规划模块单元测试（详细列表）**：
   - 命令：`python3 -m pytest tests/planning -v`
   - 覆盖：`test_hard_constraints.py`（8 passed）、`test_plan_input.py`（8 passed）、`test_planning_contract.py`（5 passed），共 **21 passed**。

3. **静态代码检查（Ruff）**：
   - 命令：`ruff check planning tests/planning`
   - 真实输出：
     ```text
     All checks passed!
     ```
   - 结果统计：**0 errors，0 warnings**。

4. **开工前基线测试**：
   - 命令：`python3 -m pytest`（在 `main` 分支执行）
   - 真实输出：`collected 0 items` / `no tests ran in 0.01s`（`main` 分支尚无 `tests/` 目录）。

### 未运行的命令与原因

- 未运行 `uvicorn backend.app.main:app` 集成接口联调：本次任务范围严格限定在 `planning/` 模块及自身测试，不修改组员 3 的 REST 路由与编排器代码。
- 未运行组员 3 远端分支 `origin/feature/member3-d01-contracts` 下的 `tests/test_d01.py`：该分支尚未合并至 `main`，本次基于 `main` 开发，未混入其他成员未合并改动。

## 3. 现状盘点结果

- **仓库实际目录结构**（`main` 分支基线）：
  - 顶层包含 `ai/`、`backend/app/`（含 `backend/app/contracts/v3.py` 与 `backend/app/main.py`）、`data/fixtures/`、`db/migrations/`、`docs/`、`frontend/`、`planning/`、`requirements.txt`。
  - `README.md` 明确约定组员 4 负责顶层 `planning/` 目录，因此本次规划代码全部放在 `planning/`，测试放在 `tests/planning/`，反馈文档放在 `docs/daily/`。
  - 仓库中无从 AlgoVerse 迁移的旧排序引擎。
- **`contracts/v3` 存在情况与字段异同**：
  - `backend/app/contracts/v3.py` **已存在**（`main` 分支为初始版，远端 `origin/feature/member3-d01-contracts` 为 D1 扩展版，但两者均**未定义** `PlanRequest`、`CurriculumContext`、`PlanCandidate`、`PlanResult`）。
  - 与本次用到字段的对比：
    - `CurriculumKey`：`contracts/v3.py` 已定义五字段，其中 `cohort` 为整型 `Literal[2024, 2025]`（与开发 Prompt 草案中的 `str` 不同）。`planning/contracts.py` 已直接导入并复用 `backend.app.contracts.v3.CurriculumKey`，保证与组员 3 一致。
    - `RuleIssue`：`contracts/v3.py` 仅包含 `rule_id`、`status`、`message` 三个字段（且组员 3 新分支设为 `extra="forbid"`）。`planning/contracts.py` 中的 `RuleIssue` 补充了 `code`、`course_codes`、`evidence_level`、`source_ref`、`curriculum_id`，并提供 `to_v3_rule_issue()` 方法做最小兼容转换。
    - `PlanVersion`：仅存在于远端 `origin/feature/member3-d01-contracts`，描述计划版本元数据，不包含候选课程组合，本次未改动。

## 4. 对接事项

### 需要组员 3 在编排器中接入的函数

建议调用顺序（均为纯函数，不修改入参）：
1. `validate_plan_input(request: PlanRequest, context: CurriculumContext) -> ValidationResult`
   - 作用：校验方案键一致性与跨方案隔离，过滤已修课程与重复课程，输出 `filtered_candidates`、`unknown_fields`、`verified_data_items`、`simulated_data_items`。
2. `check_hard_constraints(candidate_courses: list[str], request: PlanRequest, context: CurriculumContext) -> list[RuleIssue]` 与 `summarize_hard_issues(issues: list[RuleIssue]) -> tuple[bool, bool, int]`
   - 作用：对指定候选课程列表执行四项硬约束检查，返回明细与 `(valid, has_unknown, unknown_count)`。
3. `solve_mock(request: PlanRequest, context: CurriculumContext) -> PlanResult`
   - 作用：当前 D1–D3 阶段的 Mock 规划入口（内部已串联校验与硬约束检查），稳定返回两个带 `label="MOCK"` 与 `is_simulated=True` 的候选方案。如需回填至 `ChatTurnResponse.issues`，可对每条 `RuleIssue` 调用 `.to_v3_rule_issue()`。

### 需要与组员 3 对齐的契约字段

| 模型与字段 | 当前定义（`planning/contracts.py`） | 与 `contracts/v3.py` 差异及对齐建议 |
| --- | --- | --- |
| `CurriculumKey.cohort` | 复用 `v3.py` 的 `Literal[2024, 2025]`（`int`） | 已与 `v3.py` 对齐；确认前后端均按整数 `2024/2025` 传递。 |
| `CurriculumKey.*` 空白校验 | `validators.py` 额外拦截纯空白字符串 | `main` 分支 `v3.py` 未加 `strip_whitespace=True`，组员 3 分支已加 `Identifier`；合并后可保持一致。 |
| `RuleIssue` 扩展字段 | 增加 `code`、`course_codes`、`evidence_level`、`source_ref`、`curriculum_id` | 建议组员 3 确认是否将上述字段以可选字段合入 `contracts/v3.py`，或由编排器通过 `to_v3_rule_issue()` 裁剪后下发。 |
| `PlanRequest` / `PlanCandidate` / `PlanResult` | 定义在 `planning/contracts.py` | 组员 3 交接文档标注为 `PROPOSED`；建议合并 `feature/member3-d01-contracts` 后共同冻结字段名，并与 `PlanVersion`（`plan_id`、`version`、`status`）建立关联字段。 |
| `PlanCandidate.has_unknown` 与 `unknown_count` | 布尔值 + 整数计数 | 需与组员 3/前端对齐：当 `valid=True` 且 `has_unknown=True` 时，UI 禁止展示为“已通过全部检查”。 |

### 需要组员 2 的课程仓库和规则引擎提供的数据字段

- **方案目录级**：完整五字段 `CurriculumKey`、`catalog_evidence_state`（`VERIFIED`/`PARTIAL`/`PENDING`）、`is_simulated`。
- **课程级（`Course`）**：`course_code`、`course_name`、`credits`（非负浮点）、`course_group`、`curriculum_id`、`evidence_state`、`source_ref`。
- **先修规则级（`PrerequisiteRule`）**：`rule_id`、`course_code`、`required_courses`（代码列表；明确无先修时请给空列表 `[]` 且标 `VERIFIED`，缺规则时留空不返回记录）、`curriculum_id`、`evidence_state`、`source_ref`。
- **教学班时间级（`Offering`）**：`offering_id`、`course_code`、`curriculum_id`、`time_slots`（`day_of_week` 1–7、`start_period`、`end_period`）、`evidence_state`、`source_ref`。

## 5. 数据说明

- **Fixture 文件清单（全部为模拟数据，顶层均带 `"is_simulated": true`，课程代码均以 `SIM-` 开头）**：
  1. `planning/fixtures/multi_curriculum.json`：2024 级 `sim-cs-2024` 与 2025 级 `sim-ds-2025` 两套模拟方案，含独有课程 `SIM-CS204`、`SIM-DS204`。
  2. `planning/fixtures/plan_2024_cs.json`：2024 级模拟计算机方案，含 5 门模拟课程、完整已核实先修规则及 4 门课程的模拟上课时间（其中 `SIM-CS201` 与 `SIM-CS203` 故意在周一第 4 节重叠）。
  3. `planning/fixtures/plan_2024_fin.json`：2024 级模拟金融科技方案，含 3 门模拟课程。
  4. `planning/fixtures/plan_2025_ds.json`：2025 级模拟数据科学方案，含 4 门模拟课程（含 2025 级独有课程 `SIM-DS301`）。
- **有意留空的数据及对应检查项返回值**：
  - `plan_2024_fin.json`：`offerings` 故意为空，`prerequisites` 为 `PARTIAL`/`PENDING`，已修课程 `SIM-FIN101` 为未确认的 `USER_DECLARED`；`validate_plan_input` 将 `TIME_CONFLICT` 与相关字段记入 `unknown_fields`，`check_hard_constraints` 对 `TIME_CONFLICT` 与 `PREREQUISITE_MET` 均返回 `UNKNOWN`。
  - `plan_2025_ds.json`：`SIM-DS301` 故意缺少先修规则和教学班时间；`PREREQUISITE_MET` 与 `TIME_CONFLICT` 均返回 `UNKNOWN`。
  - `multi_curriculum.json`：`sim-ds-2025` 方案故意无 `offerings`，`SIM-CS204` 的先修为 `PARTIAL` 且时间段为空；对应检查项均返回 `UNKNOWN`。
- **真实开发还需要但目前没有的数据**：
  - 对外经济贸易大学智数学院 2024 级、2025 级经核实的正式培养方案名录、课程代码、学分与课程组归属；
  - 经核实的正式课程先修关系表；
  - 真实学期教学班与上课时间表（目前无真实排课数据，代码与文档均不声称支持正式排课冲突排除）。

## 6. 完成度自评

| 阶段 | 验收判据 | 状态 | 支撑证据 |
| --- | --- | --- | --- |
| D1 | 冻结规划模块数据结构并兼容仓库 `contracts/v3` | PASS | `planning/contracts.py` 复用 `v3.CurriculumKey` 并提供 `to_v3_rule_issue()`；`test_rule_issue_converts_to_v3_rule_issue`、`test_missing_curriculum_id_fails_validation` 通过 |
| D1 | Mock 求解器稳定返回两个明显不同的候选方案且带 `MOCK`、`is_simulated` 与证据状态 | PASS | `test_mock_solver_returns_two_stable_distinct_candidates` 通过 |
| D1 | 多方案 fixture 含两届不同专业、独有课程、`SIM-` 前缀与 `is_simulated=True` | PASS | `test_multi_curriculum_fixture_structure_and_isolation`、`test_mock_solver_rejects_cross_curriculum_course` 通过 |
| D2 | 方案键不完整或不一致直接拒绝；跨方案课程拒绝并包含课程代码与 `curriculum_id` | PASS | `test_reject_incomplete_or_mismatched_curriculum_key`、`test_reject_candidate_not_in_current_curriculum_with_details`、`test_reject_cross_curriculum_completed_course` 通过 |
| D2 | 已修课程剔除并产生警告、重复课程去重、过滤后为空返回明确结果不抛异常 | PASS | `test_filter_completed_and_deduplicate_candidates`、`test_empty_candidates_after_filtering_returns_explicit_reason` 通过 |
| D2 | 负学分与类型错误在结构校验阶段拒绝；缺失时间记入 `unknown_fields` 且区分核实/模拟数据 | PASS | `test_structural_rejection_for_negative_credits_and_bad_types`、`test_missing_schedule_recorded_as_unknown_and_separates_simulated_data`、`test_three_plan_fixtures_load_cleanly` 通过 |
| D3 | 四项硬约束（课程存在、已修排除、先修满足、时间冲突）正确输出 `PASS`/`FAIL`/`UNKNOWN` | PASS | `test_all_four_checks_pass_when_verified_and_consistent`、`test_verified_prerequisite_violation_marks_candidate_invalid`、`test_unverified_prerequisite_returns_unknown_not_fail`、`test_verified_time_conflict_returns_fail`、`test_missing_schedule_returns_unknown_without_fabricating_times`、`test_course_exists_pending_catalog_and_unconfirmed_completed` 通过 |
| D3 | 跨方案课程/先修规则判为 `FAIL` 并写明所属方案；检查函数不修改入参 | PASS | `test_cross_curriculum_course_and_prerequisite_rule_fail_with_owner_id`、`test_hard_constraints_does_not_mutate_inputs` 通过 |
| 集成 | 与组员 3 最新分支 `feature/member3-d01-contracts` 联调及 ACK 签署 | BLOCKED | 组员 3 分支尚未合并至 `main`，且本次规范要求不修改组员 3 文件，待合并后统一联调并补签 `member4-planner-contract.md` 的 ACK |

## 7. 问题与风险

- **阻断项 / 契约同步风险**：远端分支 `origin/feature/member3-d01-contracts` 已对 `backend/app/contracts/v3.py` 做较大扩展（新增 `PlanVersion`、`Identifier` 校验及 `ContractModel(extra="forbid")`），但尚未合并到 `main`。待其合入 `main` 后，需在 `feature/planning-d1-d3` 上 rebase/merge 并复跑测试，同时确认 `RuleIssue` 扩展字段是否上收至 `v3.py`。
- **同课多教学班限制（已知边界）**：当前 D3 的 `_check_time_conflict` 在一门课存在多个 `VERIFIED` 教学班时默认取首个已核实教学班做冲突检测；若真实排课中同一门课有多个可选时间段，D4 候选枚举阶段需要支持按教学班（`offering_id`）维度组合，而非仅按 `course_code`。
- **真实数据尚未核实**：两届培养方案、先修关系与开课时间均处于缺失/模拟状态，现阶段任何输出均仅用于流程与约束验证，不能用于正式选课指导。

## 8. 对 D4 的建议

- **可直接复用的现有数据结构与函数**：
  - `validate_plan_input` 可直接作为 D4 求解前的前置清洗与隔离入口，输出干净的 `filtered_candidates` 与 `unknown_fields`。
  - `check_hard_constraints` 与 `summarize_hard_issues` 可直接作为 D4 枚举候选组合后的硬约束过滤器和 `valid`/`has_unknown` 判定器，且因不修改入参，天然安全支持大量组合试算与后续 D6 情景模拟。
  - `PlanRequest`、`CurriculumContext`、`PlanCandidate`、`PlanResult` 结构已预留 `hard_constraints`（学分上下限、必选/排除课）、`soft_score` 与 `infeasibility_reason`，无需推倒重来。
- **D4 需要调整或补充的部分**：
  - 在 `hard_rules.py` 中补充 `CREDIT_BOUNDS`、`REQUIRED_COURSES`、`EXCLUDED_COURSES` 等与 `HardConstraints` 对应的检查项，使候选枚举可直接按目标学分上下限剪枝。
  - 若未来引入“一课多教学班”，需将时间冲突检测扩展为支持“任一已核实教学班组合无冲突”或明确选择 `offering_id`。
- **建议下一批任务范围与顺序**：
  1. 先与组员 3 合并并对齐 `contracts/v3.py`（解决 `RuleIssue` 扩展字段与 `PlanVersion` 关联）；
  2. 实现 D4 候选组合枚举、硬约束过滤与差异化 A/B 方案生成（控制组合规模上限，保持确定性排序，暂不做 D5 软打分）；
  3. 补充针对无可行解、边界学分及大候选集截断的单元测试。

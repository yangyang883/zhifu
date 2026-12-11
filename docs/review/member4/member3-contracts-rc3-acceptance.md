# 组员 3 契约 contracts-v3.0-rc3 验收（组员 4）

## 1. 验收范围与依据

- **验收角色**：组员 4（规划求解工程师，负责 `planning/` 模块）
- **被验收契约基线**：
  - 标签：`contracts-v3.0-rc3`（分支 `origin/release/contracts-v3-rc3`）
  - 提交 SHA：`1cdbe9b9d331f9e28cceb6f5ec6aff39d7a42574`（简写 `1cdbe9b`，提交时间 `2026-12-05 17:13:15 +0800`，提交信息 `feat(contracts): resolve planner M01-M04 and preserve prerequisite evidence`）
  - 核验文件：`backend/app/contracts/v3.py`、`docs/contracts/M01-M04-decisions.md`
- **对照规划分支**：
  - 分支：`feature/member4-planning`
  - 提交 SHA：`3ef50491df46a3d9f798b4a040ccb287c4c64a06`（简写 `3ef5049`，提交时间 `2026-12-05 20:29:10 +0800`）
  - 核验说明：经 `git diff contracts-v3.0-rc3..HEAD -- backend/app/contracts/v3.py docs/contracts/M01-M04-decisions.md` 确认，当前规划分支与 `contracts-v3.0-rc3` 的公共契约文件完全一致（无差异）。

---

## 2. M-01 至 M-04 逐条结论与依据

| 编号 | 验收结论 | 契约依据（模型名与字段名） | 核验说明 |
| --- | --- | --- | --- |
| **M-01** | **已落实（部分辅助字段待补充，见第 5 节）** | `ChatTurnResponse.planning: Optional[PlanningResultPayload]`、`ChatTurnResponse.plans: list[str]`；`PlanningResultPayload`（`request_id`、`student_id`、`curriculum`、`plan_version`、`is_simulated`、`plan_candidates`、`planning_status`、`truncated`、`enumerated_count`、`infeasibility`、`relaxations`、`scenario_diff`、`errors`、`warnings`）；子模型 `PlanCandidatePayload`、`SoftScoreSummary`、`InfeasibilityPayload`、`RelaxationSuggestionPayload`、`ScenarioDiffPayload` | 1. `ChatTurnResponse` 已新增结构化封套字段 `planning: Optional[PlanningResultPayload] = None`，能够承载候选方案（`plan_candidates: list[PlanCandidatePayload]`）、评分明细（`PlanCandidatePayload.soft_score` 与 `soft_score_detail: SoftScoreSummary \| None`）、求解状态（`planning_status: Literal["OK", "INSUFFICIENT_CANDIDATES", "UNSAT", "UNKNOWN", "INVALID"]`）、截断标记（`truncated: bool`、`enumerated_count: int`）、无解原因（`infeasibility: Optional[InfeasibilityPayload]`）、放宽建议（`relaxations: list[RelaxationSuggestionPayload]`）、情景差异（`scenario_diff: Optional[ScenarioDiffPayload]`）。<br>2. 原有文本列表字段 `ChatTurnResponse.plans: list[str] = Field(default_factory=list)` 完整保留。<br>3. `PlanningResultPayload.validate_result` 与 `ChatTurnResponse.validate_status` 均落实了学生与五字段方案键一致性校验、模拟隔离校验、“截断不可判 `UNSAT`”及“带 `UNKNOWN` 不可确认”约束。 |
| **M-02** | **已落实** | `CompletionStatus = Literal["PASSED", "FAILED", "IN_PROGRESS"]`；`CompletedCourseRecord`（`student_id`、`curriculum`、`course_code`、`completion_status`、`source_type`、`confirmed`、`source_ref`）与校验器 `validate_source` | 1. 已定义 `CompletedCourseRecord`，其中 `completion_status: CompletionStatus` 为必填字段且**无默认值**，严格限定三态 `PASSED` / `FAILED` / `IN_PROGRESS`。<br>2. `validate_source` 校验 `source_type == "VERIFIED"` 时必须同时满足 `confirmed=True` 且 `source_ref` 非空。<br>3. `tests/test_contracts_rc3.py` 已覆盖缺省 `completion_status` 报错、非法状态报错及历史无状态记录不流入规划器的隔离验证。 |
| **M-03** | **已落实** | `RuleIssue`（`rule_id`、`status`、`message`、`code`、`course_codes`、`evidence_level`、`source_ref`、`curriculum`、`verified_at`、`unknown_reason`）与校验器 `check_evidence` | 1. `RuleIssue` 已补充 `code: Optional[Identifier] = None` 与 `course_codes: list[Identifier] = Field(default_factory=list)`，且 `Identifier` 约束自动去首尾空白并禁止空串。<br>2. 原有证据校验约束 `check_evidence` 完整保留：`verified_at is not None` 时强制要求 `source_ref` 非空、`curriculum` 非空且 `status != "UNKNOWN"`；`unknown_reason is not None` 时强制要求 `status == "UNKNOWN"`。 |
| **M-04** | **已落实（渠道映射规则仍待补充，见第 5 节）** | `EvidenceLevel = Literal["COMPUTED", "SOURCE_BACKED", "USER_DECLARED", "UNKNOWN"]`；`RuleIssue.evidence_level: Optional[EvidenceLevel] = None`；`Source = Literal["mock", "qwen", "user", "system"]`；`CompletedSourceType = Literal["VERIFIED", "USER_DECLARED", "SIMULATED"]` | 1. `RuleIssue` 已新增可选字段 `evidence_level: Optional[EvidenceLevel] = None`，取值与规划模块保持一致，并与 `CoverageStatus` 独立管理。<br>2. 交互/处理渠道枚举 `Source`（`mock`/`qwen`/`user`/`system`）与修读记录证据来源枚举 `CompletedSourceType`（`VERIFIED`/`USER_DECLARED`/`SIMULATED`）已严格拆分，`CompletedCourseRecord.source_type` 拒绝直接接收渠道值。 |

---

## 3. 测试实跑结果

以下测试均在 `feature/member4-planning`（`3ef5049`）上只读运行，Python 解释器为 `D:\anaconda3\python.exe`（未安装任何新依赖；运行结束后确认 `git status` 保持干净，未改动任何文件）：

| 序号 | 命令 | 结果摘要 | 真实输出 |
| --- | --- | --- | --- |
| 1 | `D:\anaconda3\python.exe -m pytest tests/planning -q` | **73 通过，0 失败** | `73 passed in 4.55s` |
| 2 | `D:\anaconda3\python.exe -m pytest tests/test_contracts_rc3.py -q` | **17 通过，0 失败** | `17 passed in 3.13s` |
| 3 | `D:\anaconda3\python.exe eval/run_planner_eval.py` | **14 通过，0 失败** | `评测完成：共 14 条，通过 14 条，失败 0 条。`（`EVAL-01` 至 `EVAL-14` 全部 `PASS`） |

说明：本机环境缺少 `fastapi` 与 `ruff`，未运行依赖 FastAPI 的全量后端路由测试，仅执行了上述三项与规划和 RC3 契约直接相关的只读验证。

---

## 4. `planning/` 参考版差异说明

以下基于 `git diff contracts-v3.0-rc3..HEAD`（即 `1cdbe9b` 对照 `feature/member4-planning` `3ef5049`）逐文件对比。本验收仅作差异记录，不在本次任务中采纳或修改代码。

> **整改跟进（2026-12-06）**：本节 4 项高优先级防线已全部在 `feature/member4-planning` 提交 `c08a503` 中采纳修复，详见第 7 节。以下原文保留为 `3ef5049` 时点的验收记录，不再代表当前分支状态。

### 4.1 `planning/contracts.py`

- **组员 3 参考版改动**：
  1. 直接从 `backend.app.contracts.v3` 复用 `CompletedSourceType`、`CompletionStatus`、`CurriculumKey`、`CoverageStatus`（令 `EvidenceState = CoverageStatus`）、`EvidenceLevel`，避免重复定义。
  2. 在 `RuleIssue.to_v3_rule_issue(self, curriculum: CurriculumKey | None = None)` 中加入跨方案一致性校验：`if curriculum is not None and curriculum.curriculum_id != self.curriculum_id: raise ValueError("Planning rule belongs to another curriculum")`。
- **当前分支覆盖情况**：
  - `EvidenceState`、`EvidenceLevel`、`CompletedSourceType`、`CompletionStatus` 在当前分支以本地 `Literal` 定义，枚举值与 `v3.py` 等价；当前分支还新增了 `resolve_completed_course_map` / `_completed_course_priority`（多条修读记录归并）及 `to_v3_rule_issue` 的 `verified_at` 校验与 `source_ref` 去空白处理。
- **值得采纳但尚未覆盖的改动**：
  1. **高优先级**：`RuleIssue.to_v3_rule_issue` 当前分支缺少 `curriculum.curriculum_id != self.curriculum_id` 冲突拒绝校验（与 `M01-M04-decisions.md` “发现内部课程方案编号冲突即拒绝”的要求未对齐），后续应在规划分支补齐。
  2. **建议采纳**：直接从 `backend.app.contracts.v3` 导入共享字面量别名，防止后续公共契约演进时产生枚举漂移。

### 4.2 `planning/validators.py`

- **组员 3 参考版改动**：
  1. 待选课程过滤阶段，不剔除 `source_type == "USER_DECLARED"` 且 `confirmed == False` 的 `PASSED` 记录。
  2. 在 `verified_data_items` 统计中，仅将 `comp.source_type == "VERIFIED"` 计入 `verified_data_items`；未确认记录计入 `unknown_fields`；`USER_DECLARED` 即使 `confirmed == True` 也不计入 `verified_data_items`。
- **当前分支覆盖情况**：
  - 当前分支已等价覆盖“未确认的 `USER_DECLARED` 不从待选列表剔除”（并额外输出提示信息），且新增了 `required_courses` 与 `excluded_courses` 冲突校验、必选课不在目录校验及 `resolve_completed_course_map` 归并逻辑。
- **值得采纳但尚未覆盖的改动**：
  - **高优先级**：当前分支第 392 行将 `comp.source_type == "USER_DECLARED" and comp.confirmed` 也归入了 `verified_data_items`，与 `M01-M04-decisions.md`（“用户来源为 USER_DECLARED，确认后的自报仍为用户来源”）以及组员 3 参考版不一致。后续规划分支应改为仅 `comp.source_type == "VERIFIED"` 计入 `verified_data_items`。

### 4.3 `planning/solver.py`

- **组员 3 参考版改动**：
  1. 当 `total_valid == 0` 时，在 `empty_result` 上预设 `insufficiency_reason="没有找到任何满足已核实硬约束的有效候选方案。"`。
  2. 调用 `explain_infeasible` 后，在 `empty_result.model_copy(update={...})` 中同步更新 `"truncated": infeasibility.truncated`，并与 `infeasibility.status` 对齐 `status`（截断时返回 `UNKNOWN` 而非 `UNSAT`）。
- **当前分支覆盖情况**：
  - 当前分支保留了 `status: "UNKNOWN" if infeasibility.status == "UNKNOWN" else "UNSAT"`，并实现了 `excluded_courses` 预剪枝与 `required_courses` 固定底座枚举优化（以及 `insufficiency_reason=None`）。
- **值得采纳但尚未覆盖的改动**：
  - **高优先级**：当前分支未同步 `"truncated": infeasibility.truncated`。一旦 `explain_infeasible` 发生截断或 `solve` 自身截断且无有效候选，结合 `planning/relaxation.py` 下述差异，会产出 `status="UNSAT"` 且 `truncated=True` 的结果，传入 `PlanningResultPayload` 时会直接触发 `validate_result` 校验异常（`UNSAT requires exhaustive enumeration with no candidates`）。后续必须与 `planning/relaxation.py` 一并采纳修复。

### 4.4 `planning/relaxation.py`

- **组员 3 参考版改动**：
  - 在 `explain_infeasible` 返回处将 `status` 从固定 `"UNSAT"` 改为 `status="UNKNOWN" if truncated else "UNSAT"`。
- **当前分支覆盖情况**：
  - 当前分支仅在 `context.catalog_evidence_state == "PENDING"` 分支返回 `UNKNOWN`，常规枚举分支第 122 行仍固定返回 `status="UNSAT"`，即便 `truncated=True` 亦然。
- **值得采纳但尚未覆盖的改动**：
  - **高优先级（阻断级兼容性隐患）**：必须采纳 `status="UNKNOWN" if truncated else "UNSAT"`，确保截断且 0 候选时返回 `UNKNOWN` 而非 `UNSAT`，满足 `M01-M04-decisions.md` 与 `PlanningResultPayload.validate_result` 约束。

### 4.5 `planning/adapter.py`

- **组员 3 参考版改动**：
  - 提供了一个 62 行的最小参考适配层，导出 3 个函数：`completed_input(records, request)`、`prerequisite_input(records, context)`、`planning_payload(result, request, *, version=None, relaxations=(), scenario=None)`，归属校验失败时统一抛出 `backend.app.db.connection.ScopeError`，并通过 `issue.to_v3_rule_issue(request.curriculum)` 完成逐条规则的跨方案编号一致性校验。
- **当前分支覆盖情况**：
  - 当前分支保留了组员 4 的完整两阶段适配实现（693 行，含 `verify_result_ownership`、`map_completed_source`、`convert_completed_course`、`convert_rule_issue`、`export_plan_result`、`restore_plan_result`、`export_scenario_result`、`restore_scenario_result`、`build_v3_*` 等），并在文件末尾补充了 `completed_input`、`prerequisite_input`、`planning_payload` 三个兼容入口，使 `tests/test_contracts_rc3.py` 全部 17 项通过。
- **值得采纳但尚未覆盖的改动**：
  - **高优先级**：当前分支的 `convert_rule_issue(issue, outer_curriculum)`（被 `export_plan_result` 与兼容入口 `planning_payload` 调用）未校验 `issue.curriculum_id != outer_curriculum.curriculum_id`，而是直接用 `outer_curriculum` 覆盖输出中的 `curriculum` 字段；若结果内部混入跨方案的 `RuleIssue`，不会像组员 3 参考版那样立即拒绝。后续应在 `convert_rule_issue` 中补充 `issue.curriculum_id` 与 `outer_curriculum.curriculum_id` 一致性校验。

---

## 5. 仍待组员 3 答复的问题

1. **`qwen` 来源与无教务核验证据的 `system` 来源如何映射**：
   - `M01-M04-decisions.md` 明确“Qwen、system 及计算结果属于渠道或处理方式，不能自动提升业务数据证据等级”，`CompletedCourseRecord.source_type` 也已拒绝接收 `qwen`/`system` 渠道值；但对于上游传入 `source="qwen"` 或 `source="system"` 且无教务核验证据（`has_official_evidence=False`）的已修课程输入，公共契约未规定适配层应当**直接拒绝报错**（当前 `planning/adapter.py::map_completed_source` 的做法），还是**降级为未确认的 `USER_DECLARED`**。请组员 3 给出明确口径。
2. **`PlanningResultPayload` 缺失的规划辅助字段与情景元数据字段是否补充**：
   - 对比 `planning/contracts.py` 中的 `PlanResult` 与 `ScenarioResult`，当前 `backend/app/contracts/v3.py::PlanningResultPayload` 缺少以下字段：
     - **规划辅助字段（7 项）**：`solver_mode`、`valid_candidate_count`、`enumeration_strategy`、`enumeration_note`、`size_completion`、`insufficiency_reason`、`infeasibility_reason`；
     - **情景元数据字段（5 项）**：`label`、`persisted`、`persistence_notice`、`change`、`baseline_result`。
   - 请组员 3 确认：上述字段是在 RC4/正式版中补充进 `PlanningResultPayload`（或单独扩展 `ScenarioResultPayload`），还是明确由外层编排/前端不消费这些字段、仅保留在规划模块内部导出结果中？
3. **验收测试与适配层的接口归属**：
   - `tests/test_contracts_rc3.py` 直接从 `planning.adapter` 导入 `completed_input`、`prerequisite_input`、`planning_payload` 并断言抛出 `backend.app.db.connection.ScopeError`，而 `M01-M04-decisions.md` 同时写明“组员 4 负责其分支最终适配与联调”。请组员 3 确认：这三个函数签名与 `ScopeError` 异常类型是否作为长期冻结的公共接口由 `planning/adapter.py` 维护，还是后端侧自行在 `backend/app/` 下维护桥接层、验收测试与 `planning/adapter.py` 内部异常类型解耦？

---

## 6. 总体结论

**验收结论：有条件通过**

- **通过依据**：`contracts-v3.0-rc3`（`1cdbe9b`）在 `backend/app/contracts/v3.py` 中完整落实了 M-01 至 M-04 的核心数据模型与关键边界校验；在 `feature/member4-planning`（`3ef5049`）上实跑 `tests/planning`（73/73）、`tests/test_contracts_rc3.py`（17/17）与 `eval/run_planner_eval.py`（14/14）全部通过。
- **放行与正式冻结前提条件**：
  1. 组员 3 就第 5 节的 3 项问题给出明确书面结论；
  2. 组员 4 在后续迭代中将第 4 节识别的 4 项参考版防线（`relaxation.py` 截断转 `UNKNOWN`、`solver.py` 同步 `truncated`、`contracts.py`/`adapter.py` 内部规则 `curriculum_id` 冲突拒绝、`validators.py` 确认自报不计入 `verified_data_items`）同步回 `feature/member4-planning`。

> **整改跟进（2026-12-06）**：前提条件 2 已完成——上述 4 项参考版防线已在 `feature/member4-planning` 提交 `c08a503` 中全部采纳并通过回归（详见第 7 节）。前提条件 1（组员 3 就第 5 节 3 项问题给出书面结论）仍待答复，故总体结论维持"有条件通过"。

## 7. 整改跟进（2026-12-06）

第 4 节识别的 4 项高优先级参考版防线，已在 `feature/member4-planning` 上以最小改动采纳修复，未整文件照抄参考版（保留本分支 D1–D6 既有增强）。

- **修复提交**：`c08a503bcb6891d6508be5d9cf35b0143fbcc238`（简写 `c08a503`），父提交 `3ef5049`，中文提交信息"fix(planning): 对齐rc3参考版——截断无解返回UNKNOWN、RuleIssue归属冲突拒绝、核验统计口径仅VERIFIED"。
- **逐项落实**：
  1. `planning/relaxation.py`：`explain_infeasible` 常规枚举分支改为 `status="UNKNOWN" if truncated else "UNSAT"`（对应 4.4，阻断级隐患消除）。
  2. `planning/solver.py`：`total_valid==0` 分支的 `model_copy(update={...})` 同步 `"truncated": infeasibility.truncated`（对应 4.3）。
  3. `planning/contracts.py` 的 `RuleIssue.to_v3_rule_issue` 与 `planning/adapter.py` 的 `convert_rule_issue`：均加入 `curriculum_id` 冲突即抛 `ValueError("Planning rule belongs to another curriculum")`（对应 4.1、4.5）。
  4. `planning/validators.py`：`verified_data_items` 仅计 `source_type=="VERIFIED"`；已确认的 `USER_DECLARED` 既不计入已核实、也不误报 `unknown_fields`（对应 4.2）。
- **回归实跑**（`D:\anaconda3\python.exe`）：`tests/planning` **77/77**（73→77，新增 4 条回归）、`tests/test_contracts_rc3.py` **17/17**（该文件未改动）、`eval/run_planner_eval.py` **14/14**。因语义对齐更新 3 处既有断言（截断用例改断 `UNKNOWN` 等），评测期望与 `solver_eval.csv` 无变化。
- **仍待办**：第 5 节 3 项问题仍待组员 3 书面答复；第 4 节"建议采纳"级（从 `backend.app.contracts.v3` 导入共享字面量别名防枚举漂移）为非阻断项，未在本次范围内。

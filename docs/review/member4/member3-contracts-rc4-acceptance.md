# 组员 3 契约 contracts-v3.0-rc4 验收（组员 4）

## 1. 验收范围与依据

- **验收角色**：组员 4（规划求解模块负责人，负责 `planning/` 模块）
- **被验收契约候选**：
  - 分支：`origin/codex/contracts-v3-rc4`
  - 标签：`contracts-v3.0-rc4`（附注标签对象 `8a27ba09def3dd49196d6c2eec101e804aea8ccf`，打标时间 `2026-12-06 15:58:55 +0800`）
  - 顶端提交 SHA：`d0a0d4f4df621ac7dc316fc961d460660d08c86b`（简写 `d0a0d4f`，提交时间 `2026-12-06 15:58:25 +0800`，提交信息 `test(contracts): verify RC4 against member1 D3 projections`）
  - 增量中间提交：`d837c14`（提交时间 `2026-12-06 15:53:11 +0800`，提交信息 `feat(contracts): prepare RC4 scoped chat and plan proposals`）
- **对照基线**：
  - 上一契约基线：`contracts-v3.0-rc3`（提交 `1cdbe9b9d331f9e28cceb6f5ec6aff39d7a42574`，简写 `1cdbe9b`）
  - 我方规划分支：`feature/member4-planning` 顶端提交 `c08a503bcb6891d6508be5d9cf35b0143fbcc238`（简写 `c08a503`，提交时间 `2026-12-06 16:04:17 +0800`，提交信息 `fix(planning): 对齐rc3参考版——截断无解返回UNKNOWN、RuleIssue归属冲突拒绝、核验统计口径仅VERIFIED`）
  - 上轮验收文档：`review/member4-acceptance` 分支（`2a17288`）`docs/review/member4/member3-contracts-rc3-acceptance.md`
- **验收方式**：
  - 主工作树在 `feature/member4-planning`（`c08a503`）上全程只读复跑基线；
  - 使用分离头指针临时工作树 `..\zhifu-rc4-acceptance` 检出 `origin/codex/contracts-v3-rc4`（通过 `sparse-checkout` 排除 `data/curriculum-source/2024/` 与 `data/curriculum-source/2025/` 原件），在其上分别执行 RC4 原生测试与我方 `c08a503` 规划代码覆盖兼容性实测；
  - 统一使用本机 `D:\anaconda3\python.exe`（Python 3.13.5），未安装任何额外依赖。

---

## 2. 契约增量逐项结论（RC3 → RC4）

经 `git diff --stat 1cdbe9b..d0a0d4f` 核对，RC3 至 RC4 共变更 18 个文件（`+5074 / -113` 行），主体围绕会话作用域、规划提案只读校验、AI 意图投影诊断（组员 1 联调验证）及 RC4 产物快照展开。与规划求解模块直接相关的增量及核验结论如下：

| 涉及文件 | 增量内容摘要 | 对规划模块的验收结论 |
| --- | --- | --- |
| `backend/app/contracts/v3.py`（`+23 / -2`） | 1. `TurnScope.curriculum` 由必填 `CurriculumKey` 改为 `Optional[CurriculumKey] = None`。<br>2. `ChatContext` 新增 3 个可选字段：`student_id: Optional[Identifier] = None`、`current_plan: Optional[PlanVersion] = None`、`previous_plan: Optional[PlanVersion] = None`。<br>3. `ChatContext.match_profile_scope` 新增校验：`profile.student_id` 与 `student_id` 一致性；`current_plan` 状态仅允许 `("draft", "confirmed")`、`previous_plan` 状态仅允许 `("superseded",)`，且两者均须匹配上下文的 `student_id` 与 `curriculum`（显式拒绝 `status="simulation"`）；存在 `previous_plan` 时要求 `current_plan` 非空、同 `plan_id` 且 `previous_plan.version < current_plan.version`（允许版本号间隔）。 | **已核验，向后兼容**。RC3 的 `CurriculumKey`、`RuleIssue`、`CompletedCourseRecord`、`Source`、`CompletedSourceType`、`PlanVersion`、`PlanningResultPayload` 及其子模型、`ChatTurnResponse` 均**零改动**；新增的 `ChatContext` 校验进一步加固了模拟隔离与版本单调性。 |
| `backend/app/chat_context.py`（新增 60 行） | 1. `ChatContextBuilder.build` 按服务端可信 `trusted_student_id` 读取 `StudentRepository` 与 `SessionRepository`，学生/会话不存在或 `curriculum_fk` 漂移即抛 `ScopeError`；已绑定培养方案时加载五字段 `CurriculumKey` 并通过 `PlanRepository.references` 填充 `current_plan` / `previous_plan`。<br>2. `ChatContextBuilder.validate_plan_proposal` 要求在调用方数据库事务内只读重查上下文，校验 `state_version == expected_state_version`（否则 `ConflictError`），限制 `CONFIRM_PLAN` 仅允许针对 `current_plan.status == "draft"`、`ROLLBACK_PLAN` 仅允许针对 `current_plan.status == "confirmed"` 时的 `previous_plan`，并校验 `(target_id, target_version, curriculum)` 完全匹配（否则 `ScopeError`）。 | **已核验，边界清晰**。未越权写入数据库，只读校验逻辑严密；需在后续 D04 正式确认写入事务中补充对 `draft` 候选是否含 `has_unknown=True` 的联动检查（见第 5 节）。 |
| `backend/app/db/repository.py`（`+16 / -1`） | 新增 `PlanRepository.references(student_id, session_id, key)`：严格按 `simulated = 0` 过滤；在当前 `(student_id, session_id, curriculum_fk)` 下取最新 `draft`/`confirmed` 记录作为 `current_plan`（按 `created_at DESC, version DESC, plan_id` 排序）；再在 `(student_id, curriculum_fk, plan_id)` 且 `version < current.version`、`simulated = 0`、`status = 'superseded'` 条件下取最新记录作为 `previous_plan`（不限 `session_id`，允许跨会话回退到同计划的更早版本）。 | **已核验，模拟隔离一致**。`simulated = 0` 过滤确保规划情景模拟记录绝不会成为 `current_plan` 或 `previous_plan`。 |
| `docs/contracts-v3.md`（`+31 / -75`，重写精简） | 重写为 RC4 契约总览，明确区分 `state_version`、`curriculum_version`、`plan_version` 语义，说明 `ChatContextBuilder`、`PlanRepository` 非模拟引用及只读提案校验；规划部分保留概述并指向 `artifacts/contracts-v3-rc3/examples.json`。 | **已核验，表述与代码一致**，但未回应我方 RC3 遗留的 3 项未决问题（见第 3 节）。 |
| `docs/contracts/M01-M04-decisions.md`、`planning/`、`tests/test_contracts_rc3.py` | RC3 → RC4 之间**零改动**。 | RC4 分支的 `planning/` 仍停留在 RC3 参考版，尚未合入我方 `feature/member4-planning`（`c08a503`）；兼容性已通过临时工作树覆盖实测确认（见第 4.3 节）。 |
| `ai/adapters/to_v3.py`、`tests/test_contracts_rc4.py`、`scripts/verify_member1_rc4.py` | 增加有损投影 `losses` 诊断与 `assert_v3_compatible` 严格模式，解析 `CONFIRM_PLAN`/`ROLLBACK_PLAN` 结合 `ChatContext` 构造 `BusinessAction`，并补充 4 条 RC4 契约测试与组员 1 复验脚本。 | **已核验**，不破坏规划模块；`tests/test_contracts_rc4.py` 在本机实跑 4/4 通过。 |

---

## 3. RC3 三个未决问题（Q1–Q3）回应情况

对照 `review/member4-acceptance` 分支 `docs/review/member4/member3-contracts-rc3-acceptance.md` 第 5 节提出的 3 项问题，逐一核查 RC4 全部代码与文档增量（`backend/app/contracts/v3.py`、`docs/contracts-v3.md`、`docs/contracts/M01-M04-decisions.md`、`artifacts/contracts-v3-rc4/verification.md`）：

| 编号 | 问题概要 | RC4 回应状态 | 核查证据与我方当前策略 |
| --- | --- | --- | --- |
| **Q1** | `source="qwen"` / `"system"` 且无教务核验证据（`has_official_evidence=False`）的已修记录，映射 `CompletedSourceType` 时应**直接拒绝报错**还是**降级为未确认 `USER_DECLARED`**？ | **未回应** | 1. `backend/app/contracts/v3.py` 中 `Source`、`CompletedSourceType`、`CompletedCourseRecord` 零改动。<br>2. `docs/contracts/M01-M04-decisions.md` 零改动，仍仅表述“Qwen、system 及计算结果属于渠道或处理方式，不能自动提升业务数据证据等级”，未定义拒绝或降级动作。<br>3. `docs/contracts-v3.md` 第 33 行与 `artifacts/contracts-v3-rc4/verification.md` 均未触及此映射口径。<br>4. **当前策略**：我方 `planning/adapter.py::map_completed_source` 维持保守拒绝（抛出 `UnsupportedSourceMappingError`），等待书面口径。 |
| **Q2** | `PlanningResultPayload` 是否补充 7 个规划辅助字段（`solver_mode`、`valid_candidate_count`、`enumeration_strategy`、`enumeration_note`、`size_completion`、`insufficiency_reason`、`infeasibility_reason`）与 5 个情景元数据字段（`label`、`persisted`、`persistence_notice`、`change`、`baseline_result`），或明确外层不消费？ | **未回应** | 1. `git diff 1cdbe9b..d0a0d4f -- backend/app/contracts/v3.py` 证实 `PlanningResultPayload`、`PlanCandidatePayload`、`ScenarioDiffPayload` 等规划相关模型零改动。<br>2. `docs/contracts-v3.md` 第 35 行仅一行概括并继续指向 `artifacts/contracts-v3-rc3/examples.json`；`docs/contracts/M01-M04-decisions.md` 零改动；`artifacts/contracts-v3-rc4/verification.md` 未说明上述 12 个字段的去留。<br>3. **当前策略**：我方保持第一阶段无损导出（保留全部内部字段）+ 第二阶段 `build_v3_planning_payload` 投影至公共契约的双层结构，等待书面确认。 |
| **Q3** | `tests/test_contracts_rc3.py` 直接导入 `planning.adapter` 的 `completed_input` / `prerequisite_input` / `planning_payload` 并断言抛出 `backend.app.db.connection.ScopeError`，该签名与异常桥接是否作为 `planning/adapter.py` 的长期冻结公共接口，还是由后端侧自行解耦桥接？ | **未回应** | 1. `tests/test_contracts_rc3.py` 与 `docs/contracts/M01-M04-decisions.md` 均零改动；`docs/contracts-v3.md` 与 `artifacts/contracts-v3-rc4/verification.md` 未对适配层接口归属与 `ScopeError` 耦合给出长期结论。<br>2. **当前策略**：我方 `planning/adapter.py` 暂继续保留该三个兼容入口与 `ScopeError` 桥接，确保 `tests/test_contracts_rc3.py` 持续通过。 |

---

## 4. 测试实跑输出原文

以下所有命令均在本机使用 `D:\anaconda3\python.exe`（Python 3.13.5）真实执行，未安装任何新依赖。

### 4.1 基线复确认（主工作树 `feature/member4-planning`，`c08a503`，只读）

1. `D:\anaconda3\python.exe -m pytest tests/planning -q`

```text
........................................................................ [ 93%]
.....                                                                    [100%]
77 passed in 7.76s
```

2. `D:\anaconda3\python.exe -m pytest tests/test_contracts_rc3.py -q`

```text
.................                                                        [100%]
17 passed in 3.86s
```

3. `D:\anaconda3\python.exe eval/run_planner_eval.py`

```text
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

### 4.2 RC4 原生测试（临时工作树 `..\zhifu-rc4-acceptance`，分离头指针 `d0a0d4f`）

1. `D:\anaconda3\python.exe -m pytest tests/test_contracts_rc4.py -q`

```text
....                                                                     [100%]
4 passed in 3.55s
```

2. `D:\anaconda3\python.exe -m pytest tests/test_contracts_rc3.py -q`（覆盖我方代码前的 RC4 原生状态）

```text
.................                                                        [100%]
17 passed in 3.71s
```

3. `D:\anaconda3\python.exe -m pytest tests/test_d01_review.py -q`（**未能运行，缺依赖 `fastapi`**）

```text
=================================== ERRORS ====================================
__________________ ERROR collecting tests/test_d01_review.py __________________
ImportError while importing test module 'C:\Users\yunz\OneDrive\桌面\文件夹\自然语言处理\期末\zhifu-rc4-acceptance\tests\test_d01_review.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
D:\anaconda3\Lib\importlib\__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
tests\test_d01_review.py:12: in <module>
    from backend.app.main import app
backend\app\main.py:5: in <module>
    from fastapi import FastAPI, Request
E   ModuleNotFoundError: No module named 'fastapi'
=========================== short test summary info ===========================
ERROR tests/test_d01_review.py
!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 3.22s
```

### 4.3 兼容性实测（将我方 `c08a503` 的 `planning/`、`tests/planning/`、`tests/test_contracts_rc3.py`、`eval/` 覆盖进 RC4 临时工作树）

在保留 RC4 全部 `backend/`、`ai/`、`docs/`、`artifacts/` 与 `tests/test_contracts_rc4.py` 的前提下，以我方 `feature/member4-planning`（`c08a503`）覆盖规划相关目录与文件后实跑：

1. `D:\anaconda3\python.exe -m pytest tests/planning -q`

```text
........................................................................ [ 93%]
.....                                                                    [100%]
77 passed in 5.93s
```

2. `D:\anaconda3\python.exe -m pytest tests/test_contracts_rc3.py -q`

```text
.................                                                        [100%]
17 passed in 3.27s
```

3. `D:\anaconda3\python.exe eval/run_planner_eval.py`

```text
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

4. `D:\anaconda3\python.exe -m pytest tests/test_contracts_rc4.py -q`（覆盖后复跑 RC4 契约测试）

```text
....                                                                     [100%]
4 passed in 3.18s
```

---

## 5. 对规划模块的影响与跟进建议

### 5.1 `TurnScope.curriculum` 改为 `Optional[CurriculumKey] = None` 的影响

- **规划输入边界**：`PlanRequest.curriculum` 与 `CurriculumContext.curriculum` 依然要求完整非空的五字段 `CurriculumKey`，我方 `planning/adapter.py` 的 `_validate_curriculum_key_complete`、`verify_result_ownership`、`export_plan_result` 与 `build_v3_planning_payload` 均严格拒绝空或不完整的培养方案键。
- **编排约束**：RC4 允许未绑定培养方案的学生在 `ChatContext` / `RecentTurn` / `PendingClarification` 中记录 `curriculum=None` 的历史与澄清状态，但**编排层在 `ChatContext.curriculum is None` 时不得触发规划求解**，必须先完成培养方案绑定或澄清。即使误调，规划适配层现有强校验也会直接拦截并报错。

### 5.2 `ChatContext` 计划版本引用与 `validate_plan_proposal` 的影响

- **情景模拟隔离完全一致**：
  - `ChatContext.match_profile_scope` 严格限定 `current_plan.status in ("draft", "confirmed")`、`previous_plan.status == "superseded"`，显式拒绝 `status="simulation"`；
  - `PlanRepository.references` 在 SQL 层强制限定 `simulated = 0`；
  - 这与规划模块情景模拟结果 `is_simulated=True`、`persisted=False` 以及 `PlanningResultPayload.validate_result` 的模拟隔离规则完全吻合，无冲突。
- **版本语义与 D04 后续联调注意点**：
  1. `PlanVersion` 仅承载版本元数据（`plan_id`、`student_id`、`curriculum`、`version`、`status`、`created_at`），不包含课程列表或候选明细；后续若在 `PLAN_UPDATE` 或情景模拟中以 `ChatContext.current_plan` 作为基准方案，编排层需另行从持久化存储加载对应的候选课程明细后再构造 `PlanRequest`。
  2. `PlanRepository.references` 中 `current_plan` 按 `(student_id, session_id, curriculum_fk)` 筛选，而 `previous_plan` 按 `(student_id, curriculum_fk, plan_id)` 且 `version < current.version`（不限 `session_id`）筛选并允许版本号间隔；对规划求解无破坏，但联调时需知晓回退目标可跨会话定位到同计划更早的 `superseded` 版本。
  3. **潜在防线衔接提示**：`PlanningResultPayload.validate_result` 明确规定 `plan_version.status == "confirmed"` 时必须存在候选且不得有 `has_unknown=True` 或 `valid=False`；但当前 `ChatContextBuilder.validate_plan_proposal` 仅校验 `current_plan.status == "draft"`，尚未校验该草稿对应的规划候选是否全量核实（无 `UNKNOWN`）。建议在后续 D04 正式 `CONFIRM_PLAN` 写入事务中补齐该校验，防止带 `UNKNOWN` 检查项的草稿被确认。

### 5.3 我方适配层是否需要跟进改动

- **结论：当前无需改动任何规划模块或适配层代码**。
- 兼容性实测已验证我方 `feature/member4-planning`（`c08a503`）在 RC4 契约下 100% 零改动通过（77 + 17 + 14 + 4 全绿）。后续待组员 3 就 Q1–Q3 给出书面定论及 D04 编排接线启动后，再做针对性增量调整。

---

## 6. 未能核验事项与 `verification.md` 核对

### 6.1 本机缺依赖导致的未能核验事项

本机验收环境为 `D:\anaconda3\python.exe`（Python 3.13.5），未安装 `fastapi`、`httpx`、`uvicorn`、`ruff`、`pymupdf` 等依赖，且按约束未安装任何依赖。以下项目**本机未能运行核验**，均如实标注：

1. **`tests/test_d01_review.py`（全部用例未运行）**：收集阶段因 `backend/app/main.py:5` 导入 `fastapi` 报 `ModuleNotFoundError: No module named 'fastapi'` 中断，无法独立核验 RC4 的 `contracts-schema.json`、`openapi.json` 快照比对与 Mock HTTP 请求/响应契约用例。
2. **`artifacts/contracts-v3-rc4/verification.md` 声明的全量测试与构建结果**：
   - `verification.md` 第 3 行声明“RC3 基线为 `1cdbe9b...`，锁定环境全量运行 263 项通过”，`artifacts/contracts-v3-rc4/pytest.txt` 记录 RC4 锁定环境（Python 3.13.4 + `artifacts/contracts-v3-rc4/environment.txt` 所列依赖，含 `fastapi==0.120.1`、`httpx==0.28.1`、`uvicorn==0.38.0`）运行结果为 `267 passed in 10.91s`（较 RC3 增加 `tests/test_contracts_rc4.py` 的 4 条用例）；
   - 上述 263/267 全量回归、8 个 Uvicorn HTTP 场景实测、前端 Vue 生产构建（Node/Vite）、以及依赖完整环境与组员 1 外部快照的 `scripts/verify_member1_rc4.py` 44 条投影复验，**本机均无法复现，未作独立核验**。
3. **非规划域独立测试**：`tests/test_d01.py`、`tests/test_d02_persistence.py`、`tests/test_d03_memoryguard.py`、`tests/test_contracts_rc1.py`、`tests/test_curriculum_importer.py`、`tests/test_curriculum_sources.py`、`tests/test_integration_prep.py`、`tests/test_intent_schema.py`、`tests/test_qwen_provider.py` 等非本次验收范围或依赖缺失包的测试未执行。

> **跟进（2026-12-06）**：上述缺依赖事项已在按仓库锁定清单 `constraints-contracts.txt` 安装依赖后复现核验，结果见第 9 节；本节保留验收当时的原始记录。

### 6.2 `verification.md` 对组员 4 基线与未推送提交的核对问题

`artifacts/contracts-v3-rc4/verification.md` 第 26 行原文如下：

> 组员4：远程公布的组员4规划分支头为 `3ef50491df46a3d9f798b4a040ccb287c4c64a06`，本地历史还有规划 D7 `531f67a` 和规划修订 `0278d48`。需增量确认结构化规划、当前与历史版本引用以及模拟隔离。

经本机仓库核实，存在两项需澄清的不一致：

1. **规划分支基线已过期**：我方远端 `origin/feature/member4-planning` 最新头已于 `2026-12-06 16:04:17 +0800` 更新为 `c08a503bcb6891d6508be5d9cf35b0143fbcc238`（`c08a503`，已修复 RC3 验收中识别的 4 项参考版防线，规划单测 73 → 77），`3ef5049` 为修复前旧头；
2. **提及的两个规划提交状态不明**：
   - `531f67a`（完整 SHA `531f67ac4dd6b90d2f50c9771fe158c0911f4bc2`，`2026-12-04` 提交 `feat(planning): 修复截断与两步放宽，补充跨方案回归和评测准备`）实际是 `feature/member4-planning` 早已并入 `3ef5049` 与 `c08a503` 的早期祖先提交，并非超前于 `3ef5049` 的新提交；
   - **`0278d48` 在本机仓库及全部远端分支/标签中均不存在**（`git cat-file -t 0278d48` 返回 `fatal: Not a valid object name 0278d48`），应为组员 3 本地未推送提交。

---

## 7. 需组员 3 答复的问题清单

1. **【沿用 Q1】`source="qwen"` / `"system"` 且无教务核验证据的已修课程映射口径**：请明确书面规定适配层应**直接拒绝报错**（我方当前实现）还是**降级为未确认 `USER_DECLARED`**。
2. **【沿用 Q2】`PlanningResultPayload` 缺失的 7 个规划辅助字段与 5 个情景元数据字段取舍**：请明确后续是否在公共契约补充（或扩展 `ScenarioResultPayload`），还是确认编排与前端仅消费当前字段、其余 12 个字段仅留存规划内部导出。
3. **【沿用 Q3】`planning.adapter` 兼容入口与 `ScopeError` 桥接的长期归属**：请明确 `completed_input`、`prerequisite_input`、`planning_payload` 三个函数签名及抛出 `backend.app.db.connection.ScopeError` 是否作为长期冻结接口由 `planning/adapter.py` 维护，或由 `backend/app/` 自行承接桥接以解耦异常依赖。
4. **【RC4 新增】`verification.md` 中的旧头引用与本地未推送提交说明**：
   - 请说明组员 3 本地未推送提交 `0278d48`（以及文档中并列提到的“规划 D7 `531f67a`”）具体来源、修改了哪些文件、是否影响 `planning/` 或公共契约、计划推送还是废弃；
   - 请将对组员 4 的核验基线从旧头 `3ef5049` 更新为最新远端头 `c08a503`。
5. **【RC4 新增 / D04 联调建议】`CONFIRM_PLAN` 正式确认事务的 `UNKNOWN` 门禁**：`ChatContextBuilder.validate_plan_proposal` 当前仅检查 `current_plan.status == "draft"`，请确认在后续 D04 正式确认写入事务中是否同步校核草稿候选无 `has_unknown=True` 且全量 `valid=True`，以与 `PlanningResultPayload.validate_result` 的确认规则保持一致。

---

## 8. 总体结论

**验收结论：有条件通过**

- **通过依据**：
  1. RC4（`d0a0d4f`）对 `backend/app/contracts/v3.py` 的增量仅限 `TurnScope.curriculum` 改可选与 `ChatContext` 新增 `student_id` / `current_plan` / `previous_plan` 及校验器，未破坏 RC3 的 M-01 至 M-04 与 `PlanningResultPayload` 契约，且在 `ChatContext` 与 `PlanRepository.references` 中严格保持了非模拟隔离（拒绝 `status="simulation"`、SQL 过滤 `simulated = 0`）；
  2. 在独立临时工作树中实跑 RC4 自带 `tests/test_contracts_rc4.py`（4/4）通过；将我方最新 `feature/member4-planning`（`c08a503`）规划代码与测试覆盖进 RC4 临时工作树后，`tests/planning`（77/77）、`tests/test_contracts_rc3.py`（17/17）、`eval/run_planner_eval.py`（14/14）与 `tests/test_contracts_rc4.py`（4/4）全部零改动通过，证明我方适配层与 RC4 契约完全兼容。
- **放行与正式冻结前提条件**：
  1. 组员 3 就第 7 节第 1–3 项（RC3 遗留的 Q1 / Q2 / Q3）给出明确书面结论；
  2. 组员 3 就第 7 节第 4 项澄清本地未推送提交 `0278d48`（及 `531f67a` 的引用背景）并将组员 4 核验基线更新至 `c08a503`；
  3. 依赖完整的锁定环境 / CI 中持续保持 `tests/test_d01_review.py` 及全量回归绿灯（本机已于 2026-12-06 按 `constraints-contracts.txt` 补齐依赖并完成复现：`test_d01_review` 40/40、我方分支全量 276 项通过，见第 9 节；CI 侧持续保障与 RC4 分支 267 项全量逐项复现仍需组员 3 侧确认），并在后续 D04 正式确认事务中落实对带 `UNKNOWN` 草稿的拦截防线。

---

## 9. 环境复现跟进（2026-12-06）

验收完成后，经组员 4 确认，在本机补齐依赖并对第 6.1 节"未能核验事项"做了复现，记录如下。

### 9.1 依赖安装方式与版本

- **安装依据**：仓库根目录锁定清单 `constraints-contracts.txt`（与 `artifacts/contracts-v3-rc4/environment.txt` 一致），未采用 `requirements.txt` 的宽松范围。
- **安装位置**：anaconda 主目录（`D:\apps\development\anaconda3`）site-packages 对当前用户不可写（提权后仍拒绝访问），故全部以 `pip install --user` 安装至用户目录 `C:\Users\yunz\AppData\Roaming\Python\Python313\site-packages`，**base 环境未做任何改动**。
- **实际生效版本**（解释器 `D:\anaconda3\python.exe`，Python 3.13.5）：`fastapi 0.120.1`、`starlette 0.49.3`、`pydantic 2.12.3`、`pydantic_core 2.41.4`、`httpx 0.28.1`、`uvicorn 0.38.0`、`pytest 8.4.2`、`typing_extensions 4.15.0`。
- **版本漂移教训**：首次按 `requirements.txt` 范围安装了最新版 `fastapi 0.165.2 / starlette 1.10.0`，导致 `tests/test_contracts_rc1.py` 错误映射 9 条用例失败（starlette 1.x 的 `_exception_handler.py` 会对异常实例执行 `exc.__traceback__ = None`，而后端 `AIError` 为冻结 dataclass，触发 `FrozenInstanceError`），`test_d01_review` 的 OpenAPI 快照比对 1 条失败。**按锁定清单重装后全部通过**。后续验收与联调必须使用 `constraints-contracts.txt` 的版本，不得用宽松范围装最新版。

### 9.2 复现实跑结果（主工作树 `feature/member4-planning`，`c08a503`）

1. `D:\anaconda3\python.exe -m pytest tests --ignore=tests/test_qwen_provider.py -q`

```text
........................................................................ [ 52%]
........................................................................ [ 78%]
............................................................             [100%]
276 passed in 9.87s
```

   其中包含：`tests/test_d01_review.py` 全部 40 条（含 `contracts-schema.json` / `openapi.json` 快照比对与 Mock HTTP 契约用例）、`tests/test_contracts_rc1.py` 全部用例（含此前失败的 9 条错误映射）、`tests/planning` 77 条、`tests/test_contracts_rc3.py` 17 条，以及 `test_d01` / `test_d02_persistence` / `test_d03_memoryguard` / `test_curriculum_importer` / `test_curriculum_sources` / `test_integration_prep` / `test_intent_schema` 等全部非规划域测试。

2. `D:\anaconda3\python.exe eval/run_planner_eval.py`

```text
评测完成：共 14 条，通过 14 条，失败 0 条。
```

### 9.3 仍未复现项（如实标注）

- `tests/test_qwen_provider.py`：需联网与 Qwen 凭据，未执行；
- RC4 分支（`d0a0d4f`）自身的 267 项全量回归：本次复现跑在我方分支（`c08a503`，276 项，含我方新增规划测试），RC4 分支全量逐项复现未做（其规划相关子集此前已在临时工作树实测通过，见第 4.2 / 4.3 节）；
- 8 个 Uvicorn HTTP 场景实测、Vue 前端生产构建（需 Node/Vite）、`scripts/verify_member1_rc4.py` 44 条投影复验（需组员 1 外部快照）：仍未复现。

### 9.4 对验收结论的影响

第 8 节前提条件 3 的"本机复现"部分已完成；**总体结论维持"有条件通过"**——Q1 / Q2 / Q3 书面答复、`0278d48` 澄清与基线更新（前提条件 1、2）仍未获组员 3 回应，D04 `UNKNOWN` 门禁建议仍待落实。

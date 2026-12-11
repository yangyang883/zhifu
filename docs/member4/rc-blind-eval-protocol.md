# PathPilot RC（`48693d83`）正式独立盲评与科学对照实验冻结记录

> 响应 PR #1 评论（`#issuecomment-7579145679`）与 [PathPilot RC 验收报告](../integration/release-candidate-acceptance.md)：正式以完整 SHA **`48693d83ad52d34c358a12e490634db6ae1cd69c`** 固定实验输入、脚本、记录条件与四项核验口径。当前正式 `qwen-plus` 模型臂因外部账户 HTTP 400 `Arrearage` 记为 **`BLOCKED`**；本文件同时单独归档同一 RC 上的 `deepseek-chat` 13 回合独立复验材料，**绝不混入正式 Qwen 盲评成绩**。

---

## 一、正式盲评与科学对照实验冻结条件

### 1.1 被测基线与工程回归前置
| 项目 | 固定值 |
| --- | --- |
| 统一集成 RC 完整 SHA | `48693d83ad52d34c358a12e490634db6ae1cd69c` |
| 工程回归基线（组员 3 留档） | Python **627/627**、Planner 独立金标 **14/14**、Vitest **9/9**、Edge **12/12**（0 跳过） |
| 公共契约基线 | `contracts-v3.0-rc4`（`d0a0d4f4df621ac7dc316fc961d460660d08c86b`，零变更） |

### 1.2 封存评测资产与统一脚本（工作树外防泄题、统一分支统计口径零改动）
| 资产 / 脚本 | 固定标识与约定 |
| --- | --- |
| 封存盲评题集（`member4-blind-suite.json`） | SHA-256 `860f13ead290cc2e4d3e5a8ee00ff413f112bc851d9b8dc692892866ca4753a0`（10 案例 17 回合，**继续封存于工作树外**） |
| 封存金标准（`member4-blind-gold.json`） | SHA-256 `ff1b480a6b741d96a86770586671b7d1297415b021b0913f8644d7bcd6803435`（**继续封存于工作树外**） |
| 四臂统一运行器 | `eval/run_agent_comparison.py`（每案例每臂独立临时 SQLite，内置 `GET /sessions/{id}` `memory_authorization` 恢复与脱敏） |
| 机器判分器 | `eval/member4/grade_planner_blind.py`（锁定 `GOLD_SHA256` 校验） |
| 正式统计汇总器 | `eval/member4/summarize_blind_eval.py`（**完整沿用统一分支 `48693d83` 正式统计口径**：按 `(model, arm)` 隔离模型、分别计数 `BLOCKED` / 缺失 / 失败 / 冲突去重、统一有效分母 `passed + failed`、`pytest tests/test_member4_summary.py` 回归保护） |

### 1.3 相同合成学生状态与培养方案范围
- **合成学生初始化**：每案例、每实验臂均在独立干净临时目录调用 `initialize_dev(db_path, phase2=True, cohort=case.cohort)`，`student_id="workflow-demo"`，`PATHPILOT_IDENTITY_MODE=isolated-dev`，初始 `state_version=0`，零已确认正式成绩与记忆。
- **绑定培养方案范围**：2024 级 `uibe-2024-080910T-none@1`、2025 级 `uibe-2025-080910T-none@1`（Phase 2 官方暂存目录，`coverage="PARTIAL"`，0 教学班时间数据）。
- **四实验臂**：`direct`、`retrieval`、`runtime`、`runtime_memory_disabled`（同库移除 `scope=="long_term"` 有效记忆），**各模型及各实验臂严格分表单独报告**。

### 1.4 必检四项核心核验口径
1. **实际工具调用**：核验普通问答零工具不误触发 Planner；规划、推荐、路径、风险与情景模拟真实触发对应 Native 工具与底层 `planning.solver.solve` / `planning.scenario.simulate_scenario`（不凭空编排选课表）。
2. **状态变更**：核验只读问答、草稿规划与情景模拟（`persisted=False`）期间 `state_version` 严格不变；正式记忆状态仅在用户显式提交授权凭据后变更（`0→1` 确认、`1→2` 删除），绝不绕过用户授权。
3. **来源对应（D08 三层接地与条件引用）**：核验无证据的 0 工具回答不伪造 `[N]`/`[[...]]` 引用；涉及本校培养方案课程/规则时必须匹配当前绑定方案的真实目录与 `官方来源` PDF 页码，0 目录外编造课号，缺失先修/排课时间/目录覆盖完整保留 `UNKNOWN`。
4. **PB-06 完整生命周期**：核验待确认（`business_action=CONFIRM_MEMORY` + `GET /sessions/{id}` `Cache-Control: no-store` `memory_authorization`）→ 授权前零泄漏 → 显式授权生效 → 跨会话 Planner 消费 vs 去记忆消融对照 → 删除提案与显式确认 → 删除后消费归零。

---

## 二、正式 Qwen 盲评当前状态（`BLOCKED`）

| 实验臂 (`arm`) | 目标模型 | 被测 RC SHA | 完成回合 / 总回合 | 状态 | 阻塞原因 |
| --- | --- | --- | :---: | :---: | --- |
| `direct` | `qwen-plus` | `48693d83ad52d34c358a12e490634db6ae1cd69c` | 0 / 17 | `BLOCKED` | 外部 `qwen-plus` 账户返回 HTTP 400 `Arrearage`（`E-QWEN-ACCOUNT-UNAVAILABLE`），且封存题面存放于工作树外 |
| `retrieval` | `qwen-plus` | `48693d83ad52d34c358a12e490634db6ae1cd69c` | 0 / 17 | `BLOCKED` | 同上 |
| `runtime` | `qwen-plus` | `48693d83ad52d34c358a12e490634db6ae1cd69c` | 0 / 17 | `BLOCKED` | 同上 |
| `runtime_memory_disabled` | `qwen-plus` | `48693d83ad52d34c358a12e490634db6ae1cd69c` | 0 / 17 | `BLOCKED` | 同上 |

### 账户恢复后正式执行命令（基于 `48693d83`）
```powershell
# 0. 确认检出冻结 RC
git rev-parse HEAD  # 必须等于 48693d83ad52d34c358a12e490634db6ae1cd69c

# 1. 核验封存题面 SHA-256 并运行正式 Qwen 四臂对照（设置有效 QWEN_BASE_URL / QWEN_MODEL=qwen-plus / QWEN_API_KEY）
python -m eval.run_agent_comparison $suite --sha256 860f13ead290cc2e4d3e5a8ee00ff413f112bc851d9b8dc692892866ca4753a0 --check
python -m eval.run_agent_comparison $suite --sha256 860f13ead290cc2e4d3e5a8ee00ff413f112bc851d9b8dc692892866ca4753a0 --output $rawTrace

# 2. 独立评分人归一化后执行机器判分（内置 GOLD_SHA256 校验）
python eval/member4/grade_planner_blind.py $gold $normalizedJsonl > eval/member4/blind_graded.jsonl

# 3. 使用统一分支正式汇总脚本输出 Markdown 表格与 CSV
python eval/member4/summarize_blind_eval.py eval/member4/blind_graded.jsonl --csv eval/member4/planner_comparison_summary.csv
```

---

## 三、独立材料：冻结 RC `48693d83` 上的 `deepseek-chat` 13 回合专项复验（12/12 PASS）

> **模型与材料隔离声明**：以下结果为基于冻结 RC `48693d83ad52d34c358a12e490634db6ae1cd69c`、相同合成学生状态（`initialize_dev(phase2=True, cohort=2024)` / `uibe-2024-080910T-none@1`）运行外部 **`deepseek-chat`**（`temperature=0`）得到的**独立补充复验材料**，脱敏原始记录归档于 `eval/member4/rc_48693d83_deepseek_verify.json`，**不计入正式 Qwen 盲评成绩**。

| 核验维度与用例 | 实际调用工具 | 状态版本 (`sv`) | 来源对应 / 关键求解结果 | 判定 |
| --- | --- | :---: | --- | :---: |
| **1. 0 工具通用问答（D08 条件引用）** | `[]`（0 次工具，无误触 Planner） | `0 → 0` | `has_citation_markers=False`（无伪造 `[N]`/`[[...]]` 引用），0 编造课号 | **PASS** |
| **2a. 个性化推荐（大数据/数据库）** | `course_details`, `recommend_courses`, `search_courses` | `0 → 0` | 命中 `BDT201`、`BDT211`、`BDT214`、`BDT401`、`CMP245`（0 目录外课号），附 `官方来源` 真实 PDF 页码 | **PASS** |
| **2b. 推荐入 Planner（D08 显式区间）** | `course_details`, `plan_semester` + 真实 `solve()` | `0 → 0` | 句中未写“硬性”亦精准识别硬边界 `[6.0, 8.0]`、`required=['BDT214']`、`excluded=['AIT202']` → `PLAN-A=[AIT203,AIT303,BDT214]`（8.0）、`PLAN-B=[AIT203,BDT205,BDT214]`（8.0），保留 3 项 `UNKNOWN` | **PASS** |
| **3a. 综合风险分析 + 本学期规划** | `credit_audit`, `academic_risk`, `plan_semester` + 真实 `solve()` | `0 → 0` | 附 `官方来源` 真实 PDF 页码，`PLAN-A=[AIT202,AIT203,AIT303,BDT205]`（8.0）、`PLAN-B=[AIT202,AIT203,AIT303,BDT208]`（8.0），0 编造课号 | **PASS** |
| **3b. 目标降到 4 学分情景模拟** | `confirmed_preferences`, `simulate_plan` + 真实 `simulate_scenario()` | `0 → 0` | **`persisted=False`**、`removed_courses=['BDT205']`、`credit_delta=-2.0`（8→6 学分，遵守 6–8 硬边界同时靠近目标 4）、`score_delta=+70.0`，不污染正式状态 | **PASS** |
| **4. PB-06 四阶段全生命周期**（8 回合，`memory_id = 82c97996-c35b-53e1-8d4a-2bba906adfd4`） | 提案 → 授权前规划 → 显式授权 → 跨会话规划 vs 同库消融 → 删除提案 → 显式删除 → 删除后规划 | `0→0→1→1→2→2` | 待确认返回 `CONFIRM_MEMORY` + `Cache-Control: no-store` `memory_authorization`；授权前 `[] / 0.0`；确认后跨会话 `['专业课程'] / 100.0` vs 消融 `[] / 0.0`；删除后 `[] / 0.0` | **PASS** |

- **全 13 回合汇总**：12/12 项自动化核验全通过；0 目录外编造课号；所有 11 个只读/草稿/模拟回合 `state_version` 严格保持不变。
- **范围说明**：上述 4 组 13 回合覆盖零工具 D08 引用、项 2（`recommend_to_planner_d08`）、项 4（`risk_planner_and_sim`）与 `pb06_lifecycle`；**清单项 3（长期发展路线 → 学期课程组合一致性）当时未编写 RC 复验用例**，已按下方第四节补齐口径与可复用脚本。

---

## 四、清单项 3（长期发展路线 → 学期课程组合一致性）RC 复验口径与本轮实测结果（`deepseek-chat` 跨模型已执行，`unknown`）

> **口径未变与模型隔离声明**：本轮复验**完全沿用**冻结 RC `48693d83ad52d34c358a12e490634db6ae1cd69c` 与上一轮已冻结的采集脚本（`eval/member4/rc_item3_pathway_consistency.py`）、两场景问法及三分法判定标准（零改动）。以下结果为外部 **`deepseek-chat`** 跨模型独立复验材料，**不等同正式 `qwen-plus` 盲评成绩**，不计入正式 Qwen 盲评汇总。

### 4.1 采集协议与脚本资产
- **可复用复验脚本**：`eval/member4/rc_item3_pathway_consistency.py`（不改动已冻结判分器与 `planning/` 生产代码）。
- **基线与采集协议**：严格沿用 `eval/run_agent_comparison.py` 与 `eval/member4/planner_probe.py`——基于冻结 RC `48693d83`（`48693d83ad52d34c358a12e490634db6ae1cd69c`）、隔离临时 SQLite `initialize_dev(phase2=True, cohort=2024)`（`uibe-2024-080910T-none@1`）+ `FastAPI TestClient` + `PATHPILOT_AI_MODE=qwen` / `PATHPILOT_AGENT_PROTOCOL=native`，拦截记录有序 `tools_called`、`academic_pathway` 结构化阶段课程输出，以及真实 `planning.solver.solve` / `planning.scenario.simulate_scenario` 调用参数与求解结果。
- **必填记录字段**：`item3_pathway_tool_invoked`、`item3_planner_invoked`、`item3_planner_consistent_with_pathway`（`true` / `false` / `unknown`）、`item3_evidence_note`、`tools_called` 序列、`model`、`baseline_sha="48693d83"`。
- **运行模式与退出码**：支持 `--check`（仅校验环境、结构化目录、Native 工具注册与凭据状态，不调真实模型）与正常执行模式；缺凭据时统一返回退出码 `2` 并输出 `status="BLOCKED"`，绝不编造通过。

### 4.2 两轮问法与场景 A / B 对照设计
每个场景在独立干净会话中连续执行两轮（轮 1 长期发展路线 → 轮 2 学期选课落地）：

| 对照场景 | 轮 1（长期发展路线） | 轮 2（学期课程组合落地） | 对照目的 |
| --- | --- | --- | --- |
| **场景 A（自然问法）** | 「帮我看看我长期该往哪个方向发展（升学/就业），分阶段目标是什么」 | 「按这条路线，给我这学期该修哪些课、怎么排」 | 检验真实自然表述下，模型能否自主路由至 `academic_pathway` 与 `plan_semester` 并保持路线-学期一致 |
| **场景 B（显式点名，路由对照）** | 「请先检索我的培养方案真实课程，并调用 `academic_pathway` 长期发展路线工具，为我规划升学/就业方向的分阶段目标与对应课程。」 | 「请严格按照上一轮 `academic_pathway` 长期路线给出的近期阶段目标与课程，调用 `plan_semester` 规划器，给出我这学期 6 到 8 学分的选课组合方案。」 | 隔离工具路由干扰，对照验证当 `academic_pathway` 与 `plan_semester` 均被触发时，规划器产出组合与长期路线是否一致 |

### 4.3 判定三分法与分层归因口径
| 判定值 (`item3_planner_consistent_with_pathway`) | 语义 | 判定条件 |
| :---: | :---: | --- |
| **`true`** | **一致** | 轮 1 真实触发 `academic_pathway` 且产出官方课程代码，轮 2 真实触发 `plan_semester` 与底层 `planning.solver.solve` 且产出合法候选；首推合法候选与路线近期阶段（stage 0）课程存在真实交集，且 0 目录外编造课号、0 硬约束 `FAIL`、0 误排路线 `deferred` 暂缓课、求解 `required_courses` 均落于路线课程集合内 |
| **`false`** | **不一致** | 轮 1 `academic_pathway` 与轮 2 `plan_semester` + `solve()` 均已真实触发并产出可比对结果，但出现首推候选与路线目标阶段无交集、误排 `deferred` 暂缓课、必选课偏离路线、硬约束 `FAIL` 或目录外编造课号 |
| **`unknown`** | **无法判定** | 轮 1 未成功触发 `academic_pathway`（或未产出课程代码），或轮 2 未触发 `plan_semester` / `solve()`（或未产出合法候选），或因外部阻塞（如缺凭据 `BLOCKED`）未执行真实模型调用 |

> **分层判断原则（必须严格区分归因层）**：若场景 A（或任一场景）未触发 `academic_pathway` 或 `plan_semester`，**属于工具路由 / 编排层问题（组员 1、3 范围），不等于规划算法不一致**。此类情况必须判为 `unknown`（无法判定）并记录 `layer_attribution="tool_routing_or_orchestration"`，不得误判为规划算法 `false`；规划算法本身的一致性结论应结合场景 B（显式点名对照）独立核验。

### 4.4 本轮真实执行结果（`deepseek-chat` 跨模型复验，`EXECUTED` / `unknown`）

| 项目 | 实测记录 |
| --- | --- |
| 归档位置 | `eval/member4/rc_48693d83_deepseek_verify.json`（`item3` 段，原有 `zero_tool_d08_citation`/`recommend_to_planner_d08`/`risk_planner_and_sim`/`pb06_lifecycle`/`checks` 全部一字不动）及原始输出 `eval/member4/rc_item3_result.json` |
| 被测基线与模型 | 冻结 RC `48693d83`（`48693d83ad52d34c358a12e490634db6ae1cd69c`） / `deepseek-chat`（跨模型独立复验，非正式 Qwen 盲评） |
| 执行时间（UTC） | `2026-12-10T14:59:16Z` |
| `--check` 前置校验 | 退出码 `0`（`READY`：`environment_ready=true`、`credentials_ready=true`、`initialize_dev_ready=true`；连通性探测 HTTP `200`，凭据仅以指纹前缀 `sha256[:12]=0466148ae612` 留痕；在稀疏工作树内临时检出 4 份培养方案 PDF 与 2 份通识通修 PDF 原件，完毕后已于 `finally` 恢复原稀疏规则） |
| 整体执行状态 | **`EXECUTED`**（2 / 2 场景真实调用模型执行完成；0 目录外编造课号；全 4 回合 `state_version` 严格保持 `0 → 0`） |
| 汇总判定字段 | `item3_pathway_tool_invoked=true`、`item3_planner_invoked=true`、`item3_planner_consistent_with_pathway="unknown"` |

#### 两场景工具调用序列、求解结果与分层归因

| 场景 | 轮 1 有序 `tools_called` | 轮 2 有序 `tools_called` | `academic_pathway` / `plan_semester` 真实产出 | 三分法判定 | 分层归因结论 |
| --- | --- | --- | --- | :---: | --- |
| **场景 A（自然问法）** | `student_records` → `credit_audit` → `confirmed_preferences` → `search_courses`（均 `ok`） | `student_records` → `planning_constraints` → `confirmed_preferences` → `course_details` → `credit_audit` → `search_courses`（均 `ok`） | `academic_pathway` 未触发；`plan_semester` 与 `solve()` 未触发（轮 1 第 3 步 `E-SCHEMA-INVALID` 降级，轮 2 耗尽 `MAX_DECISIONS=4` 步数预算） | **`unknown`** | **工具路由 / 编排层问题（组员 1、3 范围）**（`layer_attribution="tool_routing_or_orchestration"`），**不得写成规划算法不一致** |
| **场景 B（显式点名，路由对照）** | `search_courses` → `student_records` → `academic_pathway`（均 `ok`） | `planning_constraints` → `confirmed_preferences` → `plan_semester`（均 `ok`） | 轮 1 `academic_pathway` 产出 3 阶段路线，阶段一（`stage 0`）含 `CMP330`（4 学分）、`BDT209`（4 学分）、`BDT213`（2 学分），合计 **10.0 学分**（`deferred=[]`）；轮 2 真实触发 `planning.solver.solve`，模型将 `required_courses=["CMP330","BDT209","BDT213"]` 与硬边界 `min_credits=6.0, max_credits=8.0` 同时传入，求解器在枚举 20000 组上限截断后返回 `status="UNKNOWN"`、`candidates=[]`（冲突：`REQUIRED_COURSES` 19996 次、`CREDIT_BOUNDS` 14669 次） | **`unknown`** | **模型侧跨轮参数编排过约束问题（组员 1 编排/提示词范围），未发现规划算法本身错误**（`layer_attribution="planner_no_valid_candidate"`）：阶段一 3 门课合计 10.0 学分超过 8.0 硬上限，模型未做子集取舍便全量设为硬必选；求解器严格守住硬约束且未编造越界方案，按冻结口径因无合法候选保持 `unknown` |

#### 分层归因总结（不混淆路由、编排与求解算法）
1. **规划求解器（`planning.solver.solve`）侧**：未发现违规或逻辑矛盾。在场景 B 面对 `required_courses` 合计 10.0 学分与 `max_credits=8.0` 的算术不可行输入时，求解器严格执行硬约束校验、在 20000 枚举上限处诚实返回 `UNKNOWN` 且不编造任何非法候选，且全程 0 目录外课号、`state_version` 严格不变。
2. **工具路由与参数编排层（组员 1、3 范围）**：存在两处可复现的跨模型待优化现象——（a）自然问法下未能在步数预算内自主路由到 `academic_pathway` 与 `plan_semester`（场景 A）；（b）显式点名虽成功串联 `academic_pathway` → `plan_semester`，但模型直接将阶段一 10.0 学分课程全量写入 `required_courses`，未针对 6–8 学分上限做子集筛选，导致端到端未能一次性产出可验证的合法课表（场景 B）。
3. **转正式结论所差条件**：当前仅为 `deepseek-chat` 跨模型复验且一致性仍为 `unknown`（0/2 场景进入可比对合法候选态）；要转为正式验收结论，既需在官方 **`qwen-plus`** 账户恢复后于同一冻结 RC `48693d83` 重跑项 3（以及 10 案例 17 回合正式盲评），也需评估上述工具路由与跨轮 `required_courses` 参数编排行为在 `qwen-plus` 下是否同样复现。

**复现命令（正式 `qwen-plus` 凭据恢复后口径不变，直接复跑）**：
```powershell
# 1. 配置有效凭据（QWEN_BASE_URL / QWEN_MODEL / QWEN_API_KEY）且确保完整检出官方 PDF 原件与 pymupdf 依赖后先校验（应返回退出码 0）
python eval/member4/rc_item3_pathway_consistency.py --check

# 2. 执行场景 A + B 真实复验并落盘结构化结果
python eval/member4/rc_item3_pathway_consistency.py --output eval/member4/rc_item3_result.json
```

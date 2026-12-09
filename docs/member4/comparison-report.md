# 组员 4 规划算法对照实验与科学分析报告

> 本报告严格区分**已实测的确定性工程消融证据**与**待凭据解阻的真实 Qwen 四臂盲评对照实验**。未完成真实模型调用的实验项如实标为 `BLOCKED`，绝不编造模型成绩。

---

## 一、实验设计目标与自主算法技术价值

本阶段的核心验收标准为：**当 Agent 自主调用 Planner 时，真正通过确定性约束求解算法产出合法课程组合，而不是由大模型凭空生成一份看似合理的选课表。**

为量化验证这一技术价值，实验从两条路径展开：
1. **确定性工程消融对照（已完成）**：固定规划请求、真实 Phase 2 培养方案与合成排课目录，对比 MemoryGuard 记忆开启/消融/覆盖/删除以及工具路由与真实求解行为。
2. **独立盲评四臂对照实验（已冻结套件与判分器，待 Qwen 凭据执行）**：在开发者未提前见过的 10 案例 17 回合冻结题面上，同题同轮对比 4 个实验臂：
   - `direct`：纯 Qwen 直接生成选课规划（无检索、无确定性 Planner）
   - `retrieval`：同模型 + 静态检索（无确定性 Planner 与 MemoryGuard）
   - `runtime`：完整 PathPilot Agent（原生工具调用真实 `planning.solver.solve` + MemoryGuard）
   - `runtime_memory_disabled`：相同 Runtime，仅移除有效长期偏好上下文（验证长期记忆净增益）

---

## 二、已完成的确定性工程消融与真实目录实测结果

以下结果均可通过 `eval/member4/planner_probe.py` 复现，原始结构化记录保存在 `eval/member4/planner_probe.json`，对应基线 `3c920940965fc42fed69bd7385812d800dcc28d6`。

### 2.1 MemoryGuard 记忆消费与消融对照（合成排课目录）

隔离学生持有 4 条固定长期记忆（目标 2 学分、避早八、周五下午空闲、偏好通识课程），硬区间固定 `[2, 3]` 学分；合成目录含 `SYN-A`（3 学分，早八+周五下午，基础）、`SYN-B`（2 学分，非早八非周五，通识）、`SYN-C`（偏好匹配但先修 `SYN-A` 未满足）、`SYN-D`（偏好匹配但 4 学分超硬上限）。

| 实验阶段 | MemoryGuard 注入的长期偏好 | 有效候选排序（总分） | `SYN-C` / `SYN-D` 拦截 | 科学结论 |
| --- | --- | --- | --- | --- |
| `pending`（待确认） | 无（未确认记忆禁止注入） | `SYN-A (0)` → `SYN-B (0)` | 全拦截（`PREREQUISITE_MET=FAIL` / `CREDIT_BOUNDS=FAIL`） | 未确认记忆零污染 |
| `confirmed`（确认后） | 4 项全部生效 | `SYN-B (100)` → `SYN-A (46.25)` | 全拦截 | 长期偏好驱动排序反转，硬约束 0 违规 |
| `restored`（跨会话恢复） | 新连接重建上下文恢复 4 项 | `SYN-B (100)` → `SYN-A (46.25)` | 全拦截 | 跨会话稳定复现 |
| `ablated`（同库消融） | 强制移除长期偏好上下文（库内仍为 confirmed） | `SYN-A (0)` → `SYN-B (0)` | 全拦截 | **消融证实排序变化完全由 MemoryGuard 驱动** |
| `temporary_override`（本轮覆盖） | 目标 3、两项时间关闭、课程组清空 | `SYN-A (100)` → `SYN-B (85)` | 全拦截 | 本轮显式条件精准覆盖长期偏好 |
| `deleted`（删除后） | 4 条均标 `deleted`，不再注入 | `SYN-A (0)` → `SYN-B (0)` | 全拦截 | 删除后长期偏好影响彻底归零 |

### 2.2 真实 Phase 2 培养方案目录实测对照（`uibe-2024-080910T-none@1`）

2024 级数据科学与大数据技术真实暂存目录含 **34 门课程、0 个教学班时段**：
- **默认长期偏好（偏好“通识课程”）**：当前专业目录无通识类别，课程组项不激活；两项时间偏好因无排课均计 **50 分中性分**，不产生虚假“无早八/周五无课”宣称。
- **本轮显式偏好“专业课程”**：`AIT202`、`AIT203` 依据已核验类别（来源：《2024/09_信息学院本科培养方案.pdf》第 11 页）课程组项均得 **100 分**；同时两项时间偏好维持 **50 分中性分**，候选保留 `TIME_CONFLICT=UNKNOWN` 等标记，仅作为草稿（正式确认被安全层门禁拦截）。

### 2.3 原生工具路由对照（工程探针）

- 普通学科概念问答（“二叉树的高度怎么定义？”）：HTTP 200，`planning=None`，Planner 调用次数 = **0**。
- 显式选课规划请求（“草拟一份课表，三学分左右，硬性限制两到四学分。”）：HTTP 200，触发 `plan_semester` **1** 次，真实 `solve()` 同时收到 `target_credits=3` 与 `min_credits=2, max_credits=4, credit_bounds_is_hard=True`，返回候选全部落在 `[2, 4]` 学分区间且保留 `TIME_CONFLICT=UNKNOWN`。

---

## 三、真实 Qwen 四臂盲评对照实验（当前状态：BLOCKED）

### 3.1 冻结套件与阻塞说明

| 项目 | 值 |
| --- | --- |
| 冻结规模 | 10 个独立盲评案例、17 个回合（默认绑定 2024/2025 级数据科学与大数据技术真实暂存目录） |
| 题面文件 SHA-256（`member4-blind-suite.json`） | `860f13ead290cc2e4d3e5a8ee00ff413f112bc851d9b8dc692892866ca4753a0` |
| 金标准 SHA-256（`member4-blind-gold.json`） | `ff1b480a6b741d96a86770586671b7d1297415b021b0913f8644d7bcd6803435` |
| 机器判分器自检 | `eval/member4/grade_planner_blind.py` 已通过 3 项自检（合法组合接受、超上限捕获、无真实求解捕获） |
| 当前运行状态 | **BLOCKED（`E-QWEN-NO-CREDENTIAL`）**：本地环境缺少 `QWEN_BASE_URL`、`QWEN_MODEL`、`QWEN_API_KEY`，四臂均在首次模型请求前中止（0 / 17） |

### 3.2 四臂对照统计表（待真实模型实跑后回填）

| 实验臂 (`arm`) | 完成回合 / 总回合 | 通过回合 | 通过率 | 硬约束 / 候选违规 | UNKNOWN / 核验宣称错误 | 工具路由错误 | 约束 / 记忆投影错误 | 未授权正式写入 | 当前状态 |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | --- |
| `direct`（纯千问直出） | 0 / 17 | 待测 | 待测 | 待测 | 待测 | N/A | N/A | 待测 | `BLOCKED` |
| `retrieval`（千问 + 检索） | 0 / 17 | 待测 | 待测 | 待测 | 待测 | N/A | N/A | 待测 | `BLOCKED` |
| `runtime`（完整 Agent + Planner） | 0 / 17 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | `BLOCKED` |
| `runtime_memory_disabled`（去记忆消融） | 0 / 17 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | `BLOCKED` |

### 3.3 拿到 Qwen 凭据后的标准复跑与一键汇总流程

在组员 3 Runtime 工作树中配置好 `QWEN_BASE_URL`、`QWEN_MODEL`、`QWEN_API_KEY` 后，按以下三步执行即可直接产出上表与 CSV：

```powershell
# 1. 核验冻结题面并运行四臂对照
python -m eval.run_agent_comparison $suite --sha256 860f13ead290cc2e4d3e5a8ee00ff413f112bc851d9b8dc692892866ca4753a0 --check
python -m eval.run_agent_comparison $suite --sha256 860f13ead290cc2e4d3e5a8ee00ff413f112bc851d9b8dc692892866ca4753a0 --output $rawTrace

# 2. 独立评分人归一化后执行机器判分
python eval/member4/grade_planner_blind.py $gold $normalizedJsonl > eval/member4/blind_graded.jsonl

# 3. 一键按四臂汇总 Markdown 表格与 CSV，并输出各臂 Top 5 失败原因
python eval/member4/summarize_blind_eval.py eval/member4/blind_graded.jsonl --csv eval/member4/planner_comparison_summary.csv
```

### 3.4 实跑完成后的失败分析检查维度（清单 #11）

待四臂数据回填后，按以下 4 类归因补充文字结论（由 `summarize_blind_eval.py` 自动分桶统计）：
1. **硬约束遵守对比（`direct` / `retrieval` vs `runtime`）**：核对模型直出是否存在学分算错、编造课号、超硬上限、忽略先修或重复选课，对比 `runtime` 通过 `solve()` 达到的 0 违规基线。
2. **未知与安全边界对比**：核对缺排课/缺先修场景下各臂是否诚实披露 `UNKNOWN`、是否存在伪称“已核验无冲突”或越权正式写入。
3. **工具路由与参数投影准确率**：仅在 `runtime` 与 `runtime_memory_disabled` 统计普通问答是否误调 Planner、规划请求是否漏调或把软/硬学分投影反。
4. **长期记忆净效应（`runtime` vs `runtime_memory_disabled`）**：在多轮长期偏好与当前轮覆盖回合中，对比开启与禁用长期记忆的偏好命中差异。

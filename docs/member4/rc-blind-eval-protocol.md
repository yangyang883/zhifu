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

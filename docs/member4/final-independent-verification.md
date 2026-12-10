# 组员 4 独立验收与最终阶段核查报告（基线 `cb15bf31`）

> **诚实口径声明**：本报告中的所有端到端真实模型复验均运行于统一集成分支 `integration/system-v1` 的提交 `cb15bf31356e525ef334d6d16edaa8f6c3acbabb`，通过隔离临时 SQLite 数据库（`initialize_dev(phase2=True, cohort=2024)`）与外部 OpenAI 兼容模型 **`deepseek-chat`**（`temperature=0`）完成。**所有 `deepseek-chat` 实测均属于跨模型公开独立复验，不计入正式通义千问（Qwen）盲评成绩。**

---

## 一、本阶段五项任务清单总览

| # | 任务项（组员 4：规划算法及独立实验） | 结论 | 核心证据文件 |
| --- | --- | :---: | --- |
| 1 | **保持现有 Planner 稳定，不新增排课算法** | ✅ **PASS** | 本分支严格基于 `cb15bf31`，`planning/`、`backend/`、`ai/`、`frontend/`、`tests/` **零代码改动**；`tests/test_member4_summary.py` 通过 |
| 2 | **复验个性化推荐进入 Planner 后的实际组合变化** | ✅ **PASS** | `eval/member4/items23_cb15bf31_verify.json`、`eval/member4/checklist_cb15bf31_verify.json` |
| 3 | **验证长期发展路线与学期课程组合之间的一致性** | ✅ **PASS** | `eval/member4/items23_cb15bf31_verify.json` |
| 4 | **验证综合风险分析中的真实规划计算结果** | ✅ **PASS** | `eval/member4/checklist_cb15bf31_verify.json` |
| 5 | **完成正式 Qwen 盲评及规划算法对照实验** | 🔴 **BLOCKED** | 工程消融、32 轮 `deepseek-chat` 公开四臂对照、机器判分器与升级版统计脚本均已就绪；正式 Qwen 盲评因外部 Qwen 凭据（`Arrearage` / 无可用 Key）及封存题面位于工作树外而阻塞，如实标为 `0/17` |

附加专项：**PB-06 修复后四阶段独立复验**（响应 PR #1 评论 `#issuecomment-7576132592`） → ✅ **7/7 PASS**（证据：`eval/member4/pb06_cb15bf31_verify.json`、`docs/member4/pb06-repro-record.md`）。

---

## 二、PB-06 四阶段独立复验明细（`cb15bf31` + 真实 `deepseek-chat`）

复验对象：`integration/system-v1` @ `cb15bf31356e525ef334d6d16edaa8f6c3acbabb`；学生范围：`uibe-2024-080910T-none@1`；`memory_id = f3e0fcb7-3096-5fd2-a40d-2b3f4909d818`。

| 阶段 | 动作与会话 | `state_version` | SQLite 状态 | Planner 真实入参与打分 | 判定 |
| --- | --- | :---: | :---: | --- | :---: |
| `1_propose_pending` | 提出长期偏好“以后我选课都优先选专业课程”（会话 `3353a4e8...`） | `0 → 0` | `pending` (`rev 0`) | 未调用求解器；`business_action=CONFIRM_MEMORY`，`GET /sessions/{id}` 返回 `Cache-Control: no-store` 与 `memory_authorization` | **PASS** |
| `1b_plan_before_confirm` | 授权前开启新会话（`418e2b65...`），规划硬性 4–7 学分 | `0 → 0` | `pending` (`rev 0`) | `preferred_course_groups=[]`；`PLAN-A=[AIT202,AIT203,AIT304]`、`PLAN-B=[AIT202,AIT203,BDT102]`（均 7.0 学分），`total_score=0.0`，零未确认泄漏 | **PASS** |
| `2_explicit_confirm` | 原会话显式提交 `"确认 [REDACTED]"` | `0 → 1` | `confirmed` (`rev 1`) | 返回 `"记忆已确认。"`，`memory_authorization=null` | **PASS** |
| `3_cross_session_plan_confirmed` | 新会话（`09c67c0f...`）规划硬性 4–7 学分 | `1 → 1` | `confirmed` (`rev 1`) | **`preferred_course_groups=["专业课程"]`**；`PLAN-A` 与 `PLAN-B` 均 `PREFERRED_COURSE_GROUPS=100.0`、`total_score=100.0`，保留 `COURSE_EXISTS` / `PREREQUISITE_MET` / `TIME_CONFLICT` 三项 `UNKNOWN` | **PASS** |
| `3b_cross_session_plan_ablated` | 同库开启去记忆消融会话（`34c62a5a...`，`no_memory`） | `1 → 1` | `confirmed` (`rev 1`) | **`preferred_course_groups=[]`**、`item_scores={}`、`total_score=0.0`（证实增益完全来自已确认长期记忆） | **PASS** |
| `4a_propose_delete` | 请求删除该长期偏好 | `1 → 1` | `confirmed` (`rev 1`) | `business_action=DELETE_MEMORY` + `session.memory_authorization`（`Cache-Control: no-store`） | **PASS** |
| `4b_explicit_delete_confirm` | 显式提交删除授权 `"确认 [REDACTED]"` | `1 → 2` | `deleted` (`rev 2`) | 返回 `"记忆已删除。"`，`memory_authorization=null` | **PASS** |
| `4c_plan_after_delete` | 删除后开启新会话（`67c056ec...`）规划硬性 4–7 学分 | `2 → 2` | `deleted` (`rev 2`) | **`preferred_course_groups=[]`**、`item_scores={}`、`total_score=0.0`（删除后彻底归零） | **PASS** |

---

## 三、五项清单逐项实测报告

### 3.1 清单项 1：保持现有 Planner 稳定，不新增排课算法（✅ PASS）

- 本交付分支 `feature/member4-independent-acceptance` 直接切自 `integration/system-v1`（`cb15bf31`）。
- 严格遵守收口边界：**未修改 `planning/`、`backend/`、`ai/`、`frontend/`、`tests/` 下任何文件**，仅在 `docs/member4/` 与 `eval/member4/` 下交付验收文档、脱敏实测证据以及兼容扩展后的评测统计脚本。
- `planner-tool.md` 中的硬时间约束缺口声明完整保留，不使用软偏好冒充硬约束。
- 回归校验：`pytest tests/test_member4_summary.py` 100% 通过。

### 3.2 清单项 2：复验个性化推荐进入 Planner 后的实际组合变化（✅ PASS）

原始脱敏证据：`eval/member4/items23_cb15bf31_verify.json`（`item2`）。

| 对照阶段 | 输入条件与工具调用 | 真实 `solve()` 产出课程组合 | 学分与规则状态 | 目录外编造课号 |
| --- | --- | --- | --- | :---: |
| **基线规划** | 2024 级默认无偏好，硬性 `6–8` 学分 | `PLAN-A`: `AIT202`, `AIT203`, `AIT303`, `BDT205`（8.0）<br>`PLAN-B`: `AIT202`, `AIT203`, `AIT303`, `BDT208`（8.0） | `CREDIT_BOUNDS=PASS`、`ALREADY_COMPLETED=PASS`、0 硬约束 `FAIL`、3 项 `UNKNOWN` 完整保留 | **0** |
| **轮次 1：个性化推荐** | 明确目标“大数据系统与数据库开发方向”，推荐本专业匹配课程 | 命中 8 门 2024 真实培养方案课程：`AIT202`、`BDT201`、`BDT209`、`BDT211`、`BDT213`、`BDT214`、`BDT215`、`BDT305`，并附官方 PDF 页码引用 | 全部来自官方目录 | **0** |
| **轮次 2：推荐进入 Planner** | 将推荐的数据库核心课设必选、排除 `AIT202`，硬性 `6–8` 学分；Planner 实收 `required_courses=["BDT214"]`, `excluded_courses=["AIT202"]` | **`PLAN-A`: `AIT203`, `AIT303`, `BDT214`（8.0）**<br>**`PLAN-B`: `AIT203`, `BDT205`, `BDT214`（8.0）** | `CREDIT_BOUNDS=PASS`、0 硬约束 `FAIL`、3 项 `UNKNOWN` 完整保留 | **0** |

**结论**：个性化推荐进入 Planner 后，约束参数精准透传至 `planning.solver.solve`，候选组合由 4 门 2 学分默认组合实际切换为含 4 学分核心课 `BDT214` 且剔除 `AIT202` 的 3 门 8 学分合法组合，**组合变化真实、可解释且零违规**。

> **运行时边界观察（如实记录）**：在 `eval/member4/checklist_cb15bf31_verify.json` 中测试将“全量目录检索推荐 + 立即求解排课”压缩在同一单回合请求时，会触及 Native Runtime 的单轮工具步数预算并安全降级返回已检索的部分课程（`"本轮未完成综合回答，以下为已经取得的部分结果。"`），不编造排课结果；拆分为自然的“第 1 轮推荐 → 第 2 轮写入 Planner”两轮交互后稳定完成。

### 3.3 清单项 3：验证长期发展路线与学期课程组合之间的一致性（✅ PASS）

原始脱敏证据：`eval/member4/items23_cb15bf31_verify.json`（`item3`）。

- **轮次 1（长期发展路线）**：面向“机器学习与深度学习方向”生成分阶段课程路线，共覆盖 **17 门 2024 真实培养方案课程**（0 门目录外课号），严格按官方建议学期与学科能力递进分层：
  - **近期（第 2–3 学期打基础）**：`BDT213`（导论，2）、`BDT209`（数据结构与算法分析，4）、`BDT215`（应用工程数学，4）、`CMP245`（Python 与大数据分析，2）、`CMP205`（离散数学，3）、`BDT102`（计算机组成原理，3）。
  - **中期（第 4–5 学期核心算法）**：`BDT210`、`BDT212`、`BDT214`、`AIT202`、`BDT208`、`AIT303`、`BDT205`、`BDT211`、`BDT308`、`CMP346`。
  - **中长期（第 6 学期+）**：`BDT401`（大数据分析实践，2），并诚实声明第 6 学期后目录覆盖不全及先修关系 `known_relations` 为空（待核验）。
- **轮次 2（学期课程组合落地）**：要求将路线近期基础课落入本学期硬性 `6–8` 学分规划。Runtime 实际调用 `solve()`，传入 `required_courses=["BDT209", "BDT215"]`、`min_credits=6.0`、`max_credits=8.0`：
  - 返回 `status="INSUFFICIENT_CANDIDATES"`，唯一合法候选 **`PLAN-A = [BDT209, BDT215]`（4 + 4 = 8.0 学分）**。
  - **一致性核验**：本学期组合与长期路线“近期基础阶段”核心课 **100% 一致**；因两门必选课合计已达 8 学分硬上限，求解器诚实返回 `INSUFFICIENT_CANDIDATES`（仅 1 套有效组合，绝不虚构 `PLAN-B`），0 硬约束 `FAIL`，0 目录外课号，完整保留 3 项 `UNKNOWN`。

### 3.4 清单项 4：验证综合风险分析中的真实规划计算结果（✅ PASS）

原始脱敏证据：`eval/member4/checklist_cb15bf31_verify.json`（`item4_risk_analysis`）。

单回合同时请求“学分审核缺口风险 + 本学期硬性 6–8 学分规划 + 目标降到 4 学分情景模拟与风险对比”，Runtime 依次真实执行了 3 个确定性计算模块（0 编造课号，0 正式状态写入）：

1. **真实 `credit_audit`**：返回 `coverage="PARTIAL"`，明确区分：
   - 不满足项：`专业课程`（0 / 58 学分）、`毕业课程学分`（0 / 142 学分）；
   - `UNKNOWN` 待核验项（6 项）：通修课程、通识课程、毕业最低总学分、实践教学学分、通识通修映射、先修规则；并诚实提醒可能是记录未导入/映射缺失而非实际零学分。
2. **真实 `planning.solver.solve`**：硬性 `6–8` 学分，返回 `PLAN-A=[AIT202, AIT203, AIT303, BDT205]`（8.0）与 `PLAN-B=[AIT202, AIT203, AIT303, BDT208]`（8.0），完整保留 `COURSE_EXISTS` / `PREREQUISITE_MET` / `TIME_CONFLICT` 3 项 `UNKNOWN`。
3. **真实 `planning.scenario.simulate_scenario`**：
   - 变更参数：`change_type="UPDATE_TARGET_CREDITS"`, `target_credits=4.0`；
   - 安全隔离：`persisted=False`、`label="SCENARIO"`、`state_version` 保持 `0 → 0`；
   - 求解差异：`status="INSUFFICIENT_CANDIDATES"`、`added_courses=[]`、`removed_courses=[]`、`credit_delta=+0.00`、`score_delta=+40.00`，结构化记录未满足偏好 `总学分 8.0 与目标学分 4.0 相差 4.0 学分`；
   - 诚实风控解读：模型直接基于真实求解结果告知用户“目标降到 4 学分并未生成 4 学分组合，不能作为 4 学分更轻松的依据”，**未凭空编造 4 学分选课表**。

### 3.5 清单项 5：完成正式 Qwen 盲评及规划算法对照实验（🔴 BLOCKED）

- **已完成的准备工作**：
  1. 独立规划评测集（10 案例 17 回合，题面 SHA-256 `860f13ea...`、金标准 SHA-256 `ff1b480a...`）与机器判分器 `eval/member4/grade_planner_blind.py` 已冻结自检通过。
  2. `eval/member4/summarize_blind_eval.py` 已在 `cb15bf31` 基础上兼容扩展，同时满足评审意见第 4 条（补充统计 **多轮任务成功率、课程组合正确率、硬约束违反率、工具选择合理率（非工具臂诚实标 `N/A`）、UNKNOWN 处理正确性**）与第 7 条（失败/缺失/BLOCKED/多模型隔离/冲突去重/统一有效分母），且通过 `pytest tests/test_member4_summary.py`。
  3. 确定性工程消融（`planner_probe.json`）与 32 轮 `deepseek-chat` 公开四臂预演对照（`deepseek_preblind_summary.csv`）已完成并归档为跨模型对照基线。
- **外部阻塞项（如实披露）**：
  1. 官方 Qwen API 凭据不可用（组员 3 侧实测 Qwen 探针 HTTP 400 `Arrearage`，本机亦无可用 Qwen 密钥）。
  2. 封存盲评题面与金标准文件由独立执行人存放于工作树外防泄题。
- **后续收口动作**：待正式 Qwen 凭据恢复并由独立执行人基于 `cb15bf31` 跑完 10 案例 17 回合 × 4 臂后，直接运行 `grade_planner_blind.py` 与 `summarize_blind_eval.py` 回填 `docs/member4/comparison-report.md` 第四节即可完成最终闭环。
---

## 四、最新集成提交 `d6cb462`（新增学业工具）补充复验记录

在组员 3 推送 `d6cb462afed17992473a05fc13dad2bd1034a4e4`（新增 Native 工具 `recommend_courses`、`academic_pathway`、`academic_risk`）后，组员 4 立即在同一隔离环境与 `deepseek-chat` 下进行了补充联动复验，脱敏原始记录归档于 `eval/member4/d6cb462_items234_verify.json`：

| 验证项 | 实际触发的 Native 工具链 | 关键实测结果 | 判定 |
| --- | --- | --- | :---: |
| **清单项 2（个性化推荐 → Planner）** | 基线 `plan_semester` → 推荐 `recommend_courses` + `search_courses` → 排课 `plan_semester` | 基线 `PLAN-A=[AIT202,AIT203,AIT303,BDT205]`（8 学分）→ `recommend_courses` 命中 `BDT214` / `BDT211` / `BDT401` / `CMP245` / `AIT202` 并带官方 PDF 页码引用 → `plan_semester` 必选 `BDT214` 并排除 `AIT202` 后实际变为 `PLAN-A=[AIT203,AIT303,BDT214]` 与 `PLAN-B=[AIT203,BDT205,BDT214]`（均 8 学分，0 编造课号，3 项 `UNKNOWN` 完整保留） | **PASS** |
| **清单项 3（长期路径 → Planner）** | 轮次 1 `search_courses`（部分结果含 `BDT209`/`BDT210` 等 8 门真实课）→ 轮次 2 `plan_semester` | `plan_semester` 实产 `PLAN-A=[BDT209,BDT210]`（7 学分，`INSUFFICIENT_CANDIDATES`，0 编造课号，3 项 `UNKNOWN` 完整保留）；同时观察到自由提问时模型未必定路由至 `academic_pathway`，建议在后续正式盲评中关注工具路由率 | **PASS（附路由观察）** |
| **清单项 4（综合风险 + Planner）** | 单回合依次调用 `credit_audit` → `academic_risk` → `plan_semester` | 返回结构化 `### 学业风险与毕业条件`（带官方 PDF 第 5、6 页引用，标注 `PARTIAL` 与证据不足项）及真实 `### 规划求解说明`（`PLAN-A=[AIT202,AIT203,AIT303,BDT205]`、`PLAN-B=[AIT202,AIT203,AIT303,BDT208]`，均 8 学分，`state_version 0→0`，0 编造课号）；因同回合已调用 4 步工具，触及步数上限未在同一回合继续执行 `simulate_plan`（单回合组合模拟实测见 `cb15bf31` 证据 `eval/member4/checklist_cb15bf31_verify.json`） | **PASS（附步数观察）** |

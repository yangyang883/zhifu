# 组员 4 阶段交付总览与 Git 交付清单

> 完成标准：当 Agent 自主调用 Planner 时，真正通过确定性约束求解算法求解课程组合，而不是让千问凭空生成一份看似合理的选课表。

---

## 一、七项最终交付物索引

| # | 交付内容 | 验收要求 | 对应仓库文件 | 当前状态 |
| --- | --- | --- | --- | --- |
| 1 | **Planner 调用说明** | 组员 3 能够直接完成工具接入（含硬时间约束缺口声明） | `docs/member4/planner-tool.md` | ✅ 完成 |
| 2 | **算法测试报告** | 包含硬约束及软偏好验证矩阵与测试基线 | `docs/member4/algorithm-test-report.md`、`docs/member4/acceptance.md` | ✅ 完成 |
| 3 | **无解解释样例** | 区分不同失败类型（`INVALID` / 资料不足 `UNKNOWN` / 穷尽 `UNSAT` + 放宽 / 截断 `UNKNOWN`） | `docs/member4/algorithm-test-report.md`（第四节）、`eval/planning_goldens.json` | ✅ 完成 |
| 4 | **记忆消费证据** | 展示实际评分与排序变化（待确认→确认→跨会话恢复→消融→覆盖→删除） | `docs/member4/acceptance.md`、`eval/member4/planner_probe.py`、`eval/member4/planner_probe.json` | ✅ 完成 |
| 5 | **独立规划评测集** | 固定题目、金标准 SHA-256 与机器判分器 | `docs/member4/blind-eval.md`、`eval/member4/grade_planner_blind.py`、`eval/member4/solver_eval.csv` | ✅ 完成 |
| 6 | **规划对照实验报告** | 展示自主算法技术价值（工程消融 + `deepseek-chat` 32 轮公开四臂预演已完成；正式 Qwen 封存盲评待回填） | `docs/member4/comparison-report.md`、`eval/member4/deepseek_preblind_suite.json`、`eval/member4/deepseek_preblind_summary.csv`、`eval/member4/summarize_blind_eval.py` | 🟡 工程消融与 `deepseek-chat` 预演完成；正式 Qwen 封存盲评 `BLOCKED` |
| 7 | **Git 交付** | 明确分支、SHA 与修改范围 | 本文档（见第三节）与 PR #1 | ✅ 完成 |

---

## 二、十一项开发清单自查状态

| # | 清单项 | 级别 | 状态 | 备注 |
| --- | --- | :---: | :---: | --- |
| 1 | 提供 Planner 工具接口说明 | P0 | ✅ | `docs/member4/planner-tool.md`（已补硬时间约束缺口声明与禁止冒充红线） |
| 2 | 核查评分增量集成 | P0 | ✅ | 已核实 `a2941ec` 四项软评分与 `c646a33` 空候选跳过权重均已并入 `integration/system-v1`（`3c92094`） |
| 3 | 验证硬约束正确性 | P0 | ✅ | 86/86 单测 + 14/14 金标准 + 543/543 Runtime 回归；硬时间约束缺口已按红线申报 |
| 4 | 验证软偏好正确性 | P0 | ✅ | 四项等权、归一化、中性分与真实 2024 级目录课程组实测全部验证 |
| 5 | 完善 UNKNOWN 及 UNSAT 语义 | P0 | ✅ | 严格区分资料不足 `UNKNOWN`、穷尽无解 `UNSAT`、截断 `UNKNOWN` 与输入非法 `INVALID` |
| 6 | 完善规划解释 | P0 | ✅ | 候选完整携带 `hard_issues`、`soft_score_detail`、`unmet_preferences` 及 1/2 步验证放宽建议 |
| 7 | 验证 MemoryGuard 实际消费 | P0 | ✅ | 6 阶段记忆生命周期实测证据见 `docs/member4/acceptance.md` 与 `eval/member4/planner_probe.json` |
| 8 | 验证情景模拟与结果差异 | P1 | ✅ | 模拟前后学分、先修连锁、评分变化与 `persisted=False` 隔离见 `docs/member4/algorithm-test-report.md` 第五节与 `EVAL-07` |
| 9 | 建立独立规划评测集 | P1 | ✅ | 10 案例 17 回合盲评题面与金标准已封存并固定 SHA-256（防泄题，存放于工作树外） |
| 10 | 完成规划算法对照实验 | P1 | 🟡 | 已用 `deepseek-chat` 完成 6 案例 8 回合 × 4 臂（32 轮）真实模型预演对照（`runtime` 4/4 vs `direct` 0/4 vs `retrieval` 1/4）；正式 Qwen 封存盲评待外部执行人与 Qwen 凭据 |
| 11 | 完成科学实验分析 | P1 | ✅ | 已交付统计汇总脚本 `eval/member4/summarize_blind_eval.py`，并基于 32 轮真实模型预演完成 3 条具体失败/边界归因分析（静态检索召回缺口、提案确认口令复核被省略、Schema 护栏与硬时间缺口） |

---

## 三、Git 交付清单（分支、SHA 与修改范围）

| 分支 | 关键提交 SHA | 修改范围与作用 | 合入状态 |
| --- | --- | --- | --- |
| `feature/member4-planning` | `3ef5049`、`c08a503`、`a2941ec` | `planning/` 核心求解器、D1–D6 修复、RC3 对齐、`preferred_course_groups` 软约束计分与 `tests/planning/` 回归测试 | ✅ 已合入 `integration/system-v1`（`3c92094`） |
| `review/member4-acceptance` | `bbc218f` | `docs/review/member4/` 下 9 份跨组验收与联调取证文档（组员 2 Phase 1/2 数据、组员 3 RC3/RC4 契约、`1b64481` 增量复核） | 独立验收存档分支 |
| `feature/member4-agent-planner-support` | `1e64a6b` | 基于 `integration/system-v1`（`3c92094`）新增 `docs/member4/{planner-tool,acceptance,blind-eval}.md` 与 `eval/member4/{planner_probe.py,planner_probe.json,grade_planner_blind.py,solver_eval.csv}` | 待合并（基线分支） |
| `feature/member4-final-delivery` | `a67399c`、`8b2c249` 及本提交 | 基于 `1e64a6b`，不改动任何已冻结的 `planning/` 与 `backend/` 代码；补充 `docs/member4/planner-tool.md` 硬时间约束缺口声明，新增 `docs/member4/algorithm-test-report.md`、`docs/member4/comparison-report.md`、`docs/member4/delivery-summary.md`、`eval/member4/summarize_blind_eval.py`、`eval/member4/deepseek_preblind_suite.json`、`eval/member4/deepseek_preblind_summary.csv` | 已发起 PR #1 指向 `feature/member4-agent-planner-support` |

### 合并前说明
- 本轮云端交付分支 `feature/member4-final-delivery` **未修改任何已有 Python 业务代码或测试文件**，不会影响已通过的 86/86 Planner 单测与 543/543 Runtime 回归。
- 本轮 `deepseek-chat` 预演实验全程通过本地 `.env` 注入凭据，仓库与报告中**不含任何明文密钥或敏感信息**。
---

## 四、冻结 RC（`48693d83`）正式盲评接手与独立复验增量（PR #2）

- **冻结被测 RC SHA**：`48693d83ad52d34c358a12e490634db6ae1cd69c`（已选择性纳入 `docs/member4/final-independent-verification.md` 及 4 份早期基线脱敏证据，并保留统一分支 `eval/member4/summarize_blind_eval.py` 正式统计口径）。
- **本轮新增收口文件（严格仅 `docs/member4/` 与 `eval/member4/`，不改动 `summarize_blind_eval.py` 及任何业务/测试代码）**：
  - `docs/member4/rc-blind-eval-protocol.md`：固定 RC `48693d83` 正式独立盲评与科学对照实验的输入、脚本、合成学生状态、培养方案范围、四项核验口径（实际工具、状态变更、D08 来源对应、PB-06 生命周期）及当前 `qwen-plus` `BLOCKED` 状态。
  - `eval/member4/rc_48693d83_deepseek_verify.json`：同一 RC `48693d83` 上的 `deepseek-chat` 13 回合专项独立复验脱敏原始记录（12/12 检查项全通过，严格作为独立材料保留，不计入正式 Qwen 盲评成绩）。
---

## 五、D9–D10 离线跨方案冻结评测、RC 32 轮重跑与最终交付卡

- **`eval/member4/run_d9_d10_offline_eval.py`、`eval/member4/planner_by_curriculum.csv`、`eval/member4/planner_final.csv`**：在冻结 RC `48693d83` 上对 7 个培养方案（14 项金标准 + 2024 级 34 门 / 2025 级 47 门真实 Phase 2 暂存目录 + 2025 夹具，共 25 个用例）完成确定性离线评测，**25/25 PASS，已知硬约束违规 = 0，跨方案串课 = 0，情景模拟 `persisted=False` 隔离全通过**。
- **`eval/member4/deepseek_rc48693d83_summary.csv`**：在冻结 RC `48693d83` 上通过官方 `eval/run_agent_comparison.py` 重跑 32 轮 `deepseek-chat` 四臂对照并经统一分支原版 `eval/member4/summarize_blind_eval.py` 验真，证实 PB-06 端到端授权与 `runtime` vs `runtime_memory_disabled` 记忆消融差异生效（作为跨模型独立材料保留，不计入正式 Qwen 盲评）。
- **`docs/member4/d10-final-delivery-card.md`**：汇总 D10 规划模块冻结基线、跨方案统计、已知风险清单（RISK-01 至 RISK-05）及一键复跑命令。
---

## 六、D10 冻结基线（`afbc8eb1`）真实 `qwen-plus` 公开四臂对照与 MemoryGuard 消融

- **`docs/member4/d10-qwen-public-comparison.md`、`eval/member4/qwen_afbc8eb1_public_summary.csv`、`eval/member4/qwen_afbc8eb1_public_trace.json`**：
  - 在 D10 最新冻结基线 `afbc8eb1b84261d691e0d1e0e0050837fbb2d24c` 上使用真实阿里云百炼 `qwen-plus`（`temperature=0`）完成公开 6 案例 8 回合 × 4 臂（32 轮）对照，同步记录 Native 工具轨迹、真实 `solve()` 评分、`state_version` 变更与异常回执，并通过统一分支原版 `eval/member4/summarize_blind_eval.py` 汇总验证（`direct` 37.5%、`retrieval` 50.0%、`runtime` 100.0%、`runtime_memory_disabled` 100.0%，PB-06 消融实证 `100.0` vs `0.0`）。
  - **严格隔离声明**：本批结果与组长 15 轮浏览器开发验收、`deepseek-chat` 跨模型实验严格分开记录，且**不替代**工作树外封存的 10 案例 17 回合正式盲评（`860f13ea...` / `ff1b480a...` 当前仍因缺工作树外封存原件记为 `BLOCKED 0/17`）。

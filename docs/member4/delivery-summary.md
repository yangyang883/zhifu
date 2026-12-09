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
| 6 | **规划对照实验报告** | 展示自主算法技术价值（工程消融已完成；真实 Qwen 四臂待凭据实跑回填） | `docs/member4/comparison-report.md`、`eval/member4/summarize_blind_eval.py` | 🟡 工程消融完成；真实 Qwen 四臂 `BLOCKED`（缺 `QWEN_API_KEY`） |
| 7 | **Git 交付** | 明确分支、SHA 与修改范围 | 本文档（见第三节） | ✅ 完成 |

---

## 二、十一项开发清单自查状态

| # | 清单项 | 级别 | 状态 | 备注 |
| --- | --- | :---: | :---: | --- |
| 1 | 提供 Planner 工具接口说明 | P0 | ✅ | `docs/member4/planner-tool.md`（已补硬时间约束缺口声明与禁止冒充红线） |
| 2 | 核查评分增量集成 | P0 | ✅ | 已核实 `a2941ec` 四项软评分与 `c646a33` 空候选跳过权重均已并入 `integration/system-v1`（`3c92094`） |
| 3 | 验证硬约束正确性 | P0 | ✅ | 86/86 单测 + 14/14 金标准 + 543/543 Runtime 回归；硬时间约束缺口已按红线申报 |
| 4 | 验证软偏好正确性 | P0 | ✅ | 四项等权、归一化、中性分、真实 2024 级目录课程组实测全部验证 |
| 5 | 完善 UNKNOWN 及 UNSAT 语义 | P0 | ✅ | 严格区分资料不足 `UNKNOWN`、穷尽无解 `UNSAT`、截断 `UNKNOWN` 与输入非法 `INVALID` |
| 6 | 完善规划解释 | P0 | ✅ | 候选完整携带 `hard_issues`、`soft_score_detail`、`unmet_preferences` 及 1/2 步验证放宽建议 |
| 7 | 验证 MemoryGuard 实际消费 | P0 | ✅ | 6 阶段记忆生命周期实测证据见 `docs/member4/acceptance.md` 与 `eval/member4/planner_probe.json` |
| 8 | 验证情景模拟与结果差异 | P1 | ✅ | 模拟前后学分、先修连锁、评分变化与 `persisted=False` 隔离见 `docs/member4/algorithm-test-report.md` 第五节与 `EVAL-07` |
| 9 | 建立独立规划评测集 | P1 | ✅ | 10 案例 17 回合盲评题面与金标准已封存并固定 SHA-256（防泄题，存放于工作树外） |
| 10 | 完成规划算法对照实验 | P1 | 🔴 | 真实 Qwen 四臂受 `E-QWEN-NO-CREDENTIAL` 阻塞（0/17），具备凭据后按 `comparison-report.md` 命令一键补跑 |
| 11 | 完成科学实验分析 | P1 | 🟡 | 已交付统计汇总与失败归因脚本 `eval/member4/summarize_blind_eval.py` 与分析框架，待实跑 JSONL 回填 |

---

## 三、Git 交付清单（分支、SHA 与修改范围）

| 分支 | 关键提交 SHA | 修改范围与作用 | 合入状态 |
| --- | --- | --- | --- |
| `feature/member4-planning` | `3ef5049`、`c08a503`、`a2941ec` | `planning/` 核心求解器、D1–D6 修复、RC3 对齐、`preferred_course_groups` 软约束计分与 `tests/planning/` 回归测试 | ✅ 已合入 `integration/system-v1`（`3c92094`） |
| `review/member4-acceptance` | `bbc218f` | `docs/review/member4/` 下 9 份跨组验收与联调取证文档（组员 2 Phase 1/2 数据、组员 3 RC3/RC4 契约、`1b64481` 增量复核） | 独立验收存档分支 |
| `feature/member4-agent-planner-support` | `1e64a6b` | 基于 `integration/system-v1`（`3c92094`）新增 `docs/member4/{planner-tool,acceptance,blind-eval}.md` 与 `eval/member4/{planner_probe.py,planner_probe.json,grade_planner_blind.py,solver_eval.csv}` | 待合并（基线分支） |
| `feature/member4-final-delivery` | 本分支最新提交 | 基于 `1e64a6b`，不改动任何已冻结的 `planning/` 与 `backend/` 代码；补充 `docs/member4/planner-tool.md` 硬时间约束缺口声明，新增 `docs/member4/algorithm-test-report.md`、`docs/member4/comparison-report.md`、`docs/member4/delivery-summary.md`、`eval/member4/summarize_blind_eval.py` | 已发起 PR 指向 `feature/member4-agent-planner-support` |

### 合并前说明
- 本轮云端交付分支 `feature/member4-final-delivery` **未修改任何已有 Python 业务代码或测试文件**，不会影响已通过的 86/86 Planner 单测与 543/543 Runtime 回归。
- 待确认 PR 无误并合入 `feature/member4-agent-planner-support` 后，即可统一交付组员 3 合入 `integration/system-v1` / `main`；后续拿到 Qwen 凭据跑完四臂盲评，只需补填 `docs/member4/comparison-report.md` 中的对照数据表即可收官。

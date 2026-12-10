# 组员 4 阶段交付总览与 Git 交付清单

> 完成标准：当 Agent 自主调用 Planner 时，真正通过确定性约束求解算法求解课程组合，而不是让千问凭空生成一份看似合理的选课表。组员 4 现已进入功能开发收口阶段，不继续重构 Planner，后续聚焦独立验收、PB-06 修复复验与正式 Qwen 盲评分析。

---

## 一、七项最终交付物索引

| # | 交付内容 | 验收要求 | 对应仓库文件 | 当前状态 |
| --- | --- | --- | --- | --- |
| 1 | **Planner 调用说明** | 组员 3 能够直接完成工具接入（含硬时间约束缺口声明） | `docs/member4/planner-tool.md` | ✅ 完成 |
| 2 | **算法测试报告** | 包含硬约束及软偏好验证矩阵与测试基线 | `docs/member4/algorithm-test-report.md`、`docs/member4/acceptance.md` | ✅ 完成 |
| 3 | **无解解释样例** | 区分不同失败类型（`INVALID` / 资料不足 `UNKNOWN` / 穷尽 `UNSAT` + 放宽 / 截断 `UNKNOWN`） | `docs/member4/algorithm-test-report.md`（第四节）、`eval/planning_goldens.json` | ✅ 完成 |
| 4 | **记忆消费证据** | 展示实际评分与排序变化，并留存 PB-06 完整复现记录 | `docs/member4/acceptance.md`、`eval/member4/planner_probe.py/.json`、`docs/member4/pb06-repro-record.md` | ✅ 完成 |
| 5 | **独立规划评测集** | 固定题目、金标准 SHA-256 与机器判分器 | `docs/member4/blind-eval.md`、`eval/member4/grade_planner_blind.py`、`eval/member4/solver_eval.csv` | ✅ 完成 |
| 6 | **规划对照实验报告** | 展示自主算法技术价值（工程消融 + `deepseek-chat` 预演留档；正式 Qwen 盲评待回填） | `docs/member4/comparison-report.md`、`eval/member4/deepseek_preblind_suite.json`、`eval/member4/deepseek_preblind_summary.csv`、`eval/member4/summarize_blind_eval.py` | 🟡 统计脚本与预演已完成；正式 Qwen 盲评待跑后补齐 |
| 7 | **Git 交付** | 明确分支、SHA 与修改范围（仅含 `docs/member4/` 与 `eval/member4/`） | 本文档（见第三节）与 PR #1 | ✅ 完成 |

---

## 二、十一项开发清单自查状态

| # | 清单项 | 级别 | 状态 | 备注 |
| --- | --- | :---: | :---: | --- |
| 1 | 提供 Planner 工具接口说明 | P0 | ✅ | `docs/member4/planner-tool.md`（硬时间约束缺口声明保留，不再扩展新算法） |
| 2 | 核查评分增量集成 | P0 | ✅ | 已核实 `a2941ec`、`c646a33` 并入 `integration/system-v1`（`3c92094`） |
| 3 | 验证硬约束正确性 | P0 | ✅ | 86/86 单测 + 14/14 金标准 + 543/543 Runtime 回归 |
| 4 | 验证软偏好正确性 | P0 | ✅ | 四项等权、归一化、中性分与真实 2024 级目录课程组实测全部验证 |
| 5 | 完善 UNKNOWN 及 UNSAT 语义 | P0 | ✅ | 严格区分资料不足 `UNKNOWN`、穷尽 `UNSAT`、截断 `UNKNOWN` 与 `INVALID` |
| 6 | 完善规划解释 | P0 | ✅ | 含硬约束明细、软分明细、未满足偏好与 1/2 步验证放宽建议 |
| 7 | 验证 MemoryGuard 实际消费 | P0 | ✅ | 6 阶段记忆生命周期探针验证通过；PB-06 P0 集成缺陷完整复现已归档至 `docs/member4/pb06-repro-record.md` 待组员 3 修复后复验 |
| 8 | 验证情景模拟与结果差异 | P1 | ✅ | `EVAL-07` 与模拟前后学分、先修连锁、评分变化及只读隔离已记录 |
| 9 | 建立独立规划评测集 | P1 | ✅ | 10 案例 17 回合封存盲评题面与金标准 SHA-256 已固定 |
| 10 | 完成规划算法对照实验 | P1 | 🟡 | 已完成 `deepseek-chat` 32 轮跨模型初步对照留档；正式 Qwen 盲评待凭据跑完后补齐 |
| 11 | 完成科学实验分析 | P1 | ✅ | `eval/member4/summarize_blind_eval.py` 已完成加固并通过边界自测（统一分母、缺失/`BLOCKED`/异常行严禁判通过、拒绝混模、覆盖 5 项核心指标） |

---

## 三、Git 交付清单（分支、SHA 与修改范围）

| 分支 | 关键提交 SHA | 修改范围与作用 | 合入状态 |
| --- | --- | --- | --- |
| `feature/member4-planning` | `3ef5049`、`c08a503`、`a2941ec` | `planning/` 核心求解器、D1–D6 修复、RC3 对齐、`preferred_course_groups` 软约束计分与 `tests/planning/` 回归测试 | ✅ 已合入 `integration/system-v1`（`3c92094`） |
| `review/member4-acceptance` | `bbc218f` | `docs/review/member4/` 下 9 份跨组验收与联调取证文档 | 独立验收存档分支 |
| `feature/member4-agent-planner-support` | `1e64a6b` | 基于 `integration/system-v1`（`3c92094`）交付 `docs/member4/{planner-tool,acceptance,blind-eval}.md` 与 `eval/member4/*` | 待合并（PR #1 目标分支） |
| `feature/member4-final-delivery` | `a67399c`、`8b2c249`、`f5c41c7` 及本提交 | 严格限定在 `docs/member4/` 与 `eval/member4/` 内，零业务代码修改；含 `planner-tool.md` 缺口声明、`algorithm-test-report.md`、`pb06-repro-record.md`、`comparison-report.md`、`delivery-summary.md`、加固版 `summarize_blind_eval.py` 与 `deepseek_preblind_*` 预演产物 | 已发起 PR #1 指向 `feature/member4-agent-planner-support` |

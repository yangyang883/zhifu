# 组员 4 D9–D10 规划模块冻结说明与最终交付卡

> **范围与边界声明**：本文档对应 10 天任务清单中组员 4 的 D9（分方案离线评测与规则开关对照）与 D10（冻结数据重跑、规划模块说明与已知风险冻结）交付要求。为严守 RC 冻结纪律，本文件归档于 `docs/member4/`，**未改动任何 `planning/`、`backend/`、`ai/`、`frontend/`、`tests/` 及统一分支 `eval/member4/summarize_blind_eval.py` 文件**。

---

## 一、冻结版本与工程回归基线

| 项目 | 冻结基线值 |
| --- | --- |
| 统一集成 RC 完整 SHA | `48693d83ad52d34c358a12e490634db6ae1cd69c` |
| 公共契约版本 | `contracts-v3.0-rc4`（`d0a0d4f4df621ac7dc316fc961d460660d08c86b`，零变更） |
| 规划模块单元测试 | `pytest tests/planning/ -q` → **86/86 PASS** |
| 黄金评测集（`eval/planning_goldens.json`） | `python eval/run_planner_eval.py` → **14/14 PASS** |
| 跨方案离线冻结矩阵（`eval/member4/run_d9_d10_offline_eval.py`） | **25/25 PASS**（7 个培养方案，已知硬约束违规 = **0**，跨方案串课 = **0**） |
| 全仓工程回归（组员 3 RC 留档） | Python **627/627**、Vitest **9/9**、Edge **12/12**（0 跳过） |

---

## 二、D9/D10 分培养方案确定性评测汇总（`eval/member4/planner_by_curriculum.csv`）

原始逐案明细见 `eval/member4/planner_final.csv`（共 25 例），可复跑脚本见 `eval/member4/run_d9_d10_offline_eval.py`：

| 培养方案 (`curriculum_id`) | 目录类型 | 证据状态 | 课程数 | 通过 / 总数 | 可行 | 无解 (`UNSAT`) | 非法拦截 (`INVALID`) | 情景模拟 | 已知硬约束违规 | 跨方案串课 | 保留 `UNKNOWN` 用例数 |
| --- | --- | :---: | ---: | :---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: |
| `uibe-2024-080910T-none` | 真实 Phase 2 暂存 | `PARTIAL` | 34 | **5 / 5** | 4 | 0 | 1（跨方案 `ACA101` 拦截） | 1（`persisted=False`） | **0** | **0** | 4 |
| `uibe-2025-080910T-none` | 真实 Phase 2 暂存 | `PARTIAL` | 47 | **5 / 5** | 4 | 0 | 1（跨方案 `AIT202` 拦截） | 1（`persisted=False`） | **0** | **0** | 4 |
| `sim-cs-2024` | 合成金标准 | `VERIFIED` | 5 | **9 / 9** | 5 | 3 | 1 | 1（`persisted=False`） | **0** | **0** | 2 |
| `sim-fin-2024` | 合成金标准 | `PARTIAL` | 3 | **2 / 2** | 2 | 0 | 0 | 0 | **0** | **0** | 2 |
| `sim-fair-2025` | 合成金标准 | `VERIFIED` | 2 | **2 / 2** | 2 | 0 | 0 | 0 | **0** | **0** | 2 |
| `sim-two-2024` | 合成金标准 | `VERIFIED` | 3 | **1 / 1** | 0 | 1（两步放宽验证） | 0 | 0 | **0** | **0** | 0 |
| `sim-ds-2025` | 合成夹具 | `VERIFIED` | 4 | **1 / 1** | 1 | 0 | 0 | 0 | **0** | **0** | 1 |

**关键结论**：
- 2024 级（34 门）与 2025 级（47 门）真实暂存目录下，硬性上下限（6–8 学分）、固定学分（6–6 学分）、软偏好（`PREFERRED_COURSE_GROUPS=100.0` + 缺排课早八中性分 `50.0`，总分 `75.0`）、跨方案隔离（异届课号直接 `INVALID` 拒绝）与情景模拟（`label="SCENARIO"`, `persisted=False`, `credit_delta=-2.0`, `score_delta=+70.0`）全部通过。

---

## 三、冻结 RC `48693d83` 真实模型四臂对照摘要（跨模型独立材料：`deepseek-chat`）

> **口径隔离声明**：本节为在冻结 RC `48693d83` 上通过官方 `eval/run_agent_comparison.py` 重跑公开预演 6 案例 8 回合 × 4 臂（32 轮，`deepseek-chat`, `temperature=0`）并经统一分支 `eval/member4/summarize_blind_eval.py` 汇总验证的**跨模型独立材料**，**不计入正式 Qwen 盲评成绩**。详细对比见 `docs/member4/comparison-report.md` §3.4 与 `eval/member4/deepseek_rc48693d83_summary.csv`。

| 实验臂 (`arm`) | 完成回合 | 报错 / 授权失败 | 4 道可行规划题产出方案 | 真实 Planner 调用 | 知识题误调 | 编造课号 | 硬约束 `FAIL` | 必要 `UNKNOWN` 保留 | PB-06 授权确认 | PB-06 跨会话消费长期偏好 | 统一脚本通过率 |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: |
| `direct` | 8 / 8 | 1（无记忆授权） | 0 / 4 | N/A | 0 | 0 | N/A | N/A | N/A | N/A | 37.5% |
| `retrieval` | 8 / 8 | 1（无记忆授权） | 1 / 4 | N/A | 0 | 0 | N/A | N/A | N/A | N/A | 50.0% |
| `runtime` | 8 / 8 | **0** | **3 / 4** | **3 / 4** | **0** | **0** | **0** | **6 / 6** | **True** | **True**（读取“专业课程”） | **87.5%** |
| `runtime_memory_disabled` | 8 / 8 | **0** | **3 / 4** | **3 / 4** | **0** | **0** | **0** | **6 / 6** | **True** | **False**（显式声明“已确认偏好：无”） | **87.5%** |

- **PB-06 闭环对比提升**：相较旧基线 `6de5222`（PB-06 Step 1 报 `no_authorization`），冻结 RC `48693d83` 上官方运行器已顺利恢复 `memory_authorization` 完成授权确认，并在 Step 2 清晰展现出 **`runtime`（消费已确认长期偏好“专业课程”）vs `runtime_memory_disabled`（同库去记忆消融，诚实声明“已确认偏好：无”）** 的端到端真实差异。
- **单轮多工具预算观察（`PB-03-exact-2025`）**：RC `48693d83` 引入更多学业工具后，面对含“推荐”措辞的规划提问，`deepseek-chat` 在前 4 步先执行了检索/推荐工具并触及 `MAX_DECISIONS=4` 步数预算，安全降级返回部分真实课程（0 编造、未伪造 Planner 结果），与项 3 场景 A 的步数预算观察一致。

---

## 四、规划模块冻结已知风险清单（Known Risks Register）

| 风险编号 | 风险类别 | 现状与边界说明 | 当前处置与对应文档 |
| --- | --- | --- | --- |
| **RISK-01** | **硬时间约束接口缺口** | 底层 `HardConstraints` 尚无硬性时间槽约束（如“必须保证周五全天没课”），且当前真实培养方案目录无教学班上课时间（0 条排课记录） | 严禁用 `SoftPreferences` 软评分冒充硬约束；回答层诚实披露无法验证并保留 `TIME_CONFLICT=UNKNOWN`（见 `docs/member4/planner-tool.md`） |
| **RISK-02** | **目录与先修覆盖 `PARTIAL`** | 2024/2025 真实暂存目录为 `PARTIAL` 且无完整先修/排课时间 | 候选强制保留 `COURSE_EXISTS` / `PREREQUISITE_MET` / `TIME_CONFLICT` 为 `UNKNOWN`，业务安全层禁止直接正式确认 |
| **RISK-03** | **大目录下确定性不可行 `UNSAT → UNKNOWN` 语义降级** | 当必选学分和超过硬上限（如 34 门目录下 `10.0 > 8.0`），`solve()` 已早停但 `explain_infeasible()` 朴素枚举撞 20,000 截断覆写顶层状态为 `UNKNOWN`，阻断放宽建议且放大放宽耗时（~60s） | 已完成 6 用例+`VERIFIED` 复现取证与 3 方案评审稿，**待组长在方案 C（推荐）/ 方案 A 间拍板后实施**（见 `docs/member4/required-credits-over-cap-probe.md`、`docs/member4/unsat-unknown-fix-proposal.md`） |
| **RISK-04** | **单轮多工具步数预算（`MAX_DECISIONS=4`）** | 复合提问（推荐/路线 + 排课）在单回合连续触发检索与查询工具时可能触顶安全降级返回部分结果 | 拆分为自然两轮交互稳定通过；建议后续正式盲评同步观测工具选择合理率（见 `eval/member4/rc_item3_result.json`、`eval/member4/deepseek_rc48693d83_summary.csv`） |
| **RISK-05** | **正式 Qwen 封存盲评阻塞** | 最终集成环境 `qwen-plus` 返回 HTTP 400 `Arrearage`，且封存盲评题集与金标准存放工作树外 | 正式 Qwen 四臂诚实标为 `BLOCKED`（`0/17`）；冻结协议与复跑命令已锁定在 `docs/member4/rc-blind-eval-protocol.md`，待账户恢复后执行回填 |

---

## 五、标准一键复跑命令汇总

```bash
# 1. 规划模块单元测试（86 项）与 14 项黄金用例
pytest tests/planning/ -q
python eval/run_planner_eval.py

# 2. D9/D10 跨方案离线冻结评测（生成 planner_by_curriculum.csv 与 planner_final.csv）
python eval/member4/run_d9_d10_offline_eval.py

# 3. 必选学分超上限 UNSAT/UNKNOWN 语义缺陷最小复现探针
python eval/member4/probe_required_credits_over_cap.py

# 4. 账户恢复后执行冻结 RC 48693d83 正式 Qwen 四臂盲评（题面与金标准位于工作树外）
python -m eval.run_agent_comparison $suite --sha256 860f13ead290cc2e4d3e5a8ee00ff413f112bc851d9b8dc692892866ca4753a0 --output $rawTrace
python eval/member4/grade_planner_blind.py $gold $normalizedJsonl > eval/member4/blind_graded.jsonl
python eval/member4/summarize_blind_eval.py eval/member4/blind_graded.jsonl --csv eval/member4/planner_comparison_summary.csv
```

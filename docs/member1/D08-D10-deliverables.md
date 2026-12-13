# 组员1｜D8 / D9 / D10 交付补齐说明

| 项 | 内容 |
| --- | --- |
| 日期 | 2026-12-13 |
| 分支 | `feature/member1-d8-d10-deliverables`（独立分支，未向任何共享分支追加提交） |
| 基线 | `origin/integration/system-v1` = `458b39476192b32e5ff0d49846e1f34e423d009e`（含组员2 数据切换后的最新集成点） |
| 环境 | Python 3.13.14 · qwen-plus · Prompt `pathpilot-intent-v1.2.9` · `QWEN_TIMEOUT=32` |
| 结论 | 清单 D8/D9/D10 中组员1 名下**缺失的三类交付物已补齐**；实测数字与失败类别如实记录，未修任何已知缺陷 |

## 一、为什么补这三块

对照《PathPilot 10天开发任务清单_V3》D8/D9/D10 的"必须提交的文件/证据"，此前缺：

| 清单要求 | 此前状态 | 本次交付 |
| --- | --- | --- |
| D8 `tests/regression/*`、`tests/ai/regressions_multi_cohort.json` | 不存在 | 已建，19 项全过 |
| D9 `eval/intent_cases.json`、`eval/results/baseline_ai.csv`、`eval/results/intent_by_curriculum.csv` | 全部不存在 | 已建，54 用例 × 2 臂 = 108 次真实调用 |
| D10 `ai/README.md`、`artifacts/live_final_2024_2025.json` | 不存在 | 已建，8/8 真实 HTTP 200 |

## 二、D8：多届回归集

- `tests/ai/regressions_multi_cohort.json`：18 条用例，覆盖 2024/2025 两届、5 个专业（`080910T` / `080717T` / `110209W` / `120102` / `080907T`）、6 个领域（credit / name / category / status / simulated / protocol）。
- `tests/regression/test_regressions_multi_cohort.py`：读同一份 JSON 驱动，另加一条覆盖度自检（必须同时含两届、≥4 专业、六个领域齐全）。

判据对应关系：

| 清单判据 | 回归用例 |
| --- | --- |
| 真实解析与 JSON Schema 兼容 | `pr-json-form-recovered` / `pr-kwargs-form-recovered` / `pr-invalid-arguments-rejected` |
| 无法核实不造答 | `rc-2024-ds-unknown-code-kept`（未知代码不删不确认）/ `rc-2024-ai-credit-none-kept` / `rc-2025-ds-status-incomplete-kept` |
| 模型幻觉课程代码 | `rc-2024-ds-credit-mismatch` / `rc-2024-ai-name-mismatch` |
| Qwen 不得绕过业务约束 | `pr-business-action-rejected`（`propose_action` 正文一律 `E-SCHEMA-INVALID`）/ `pr-unregistered-rejected` |
| 模拟不得写成已修（P0） | `rc-2025-ds-simulated-p0` / `rc-2025-ai-simulated-as-plan-kept` |

实测：`pytest tests/regression -q` → **19 passed in 0.30s**。

## 三、D9：多轮意图评测（纯 Qwen vs Qwen+历史）

- `eval/intent_cases.json`：**54 条**用例（下限 40），其中多轮用例 6 条；每条带 `cohort` / `major_code` / `history` / `expect`。
- `eval/run_intent_eval.py`：两臂 `direct`（只给本轮）与 `history`（注入 `recent_turns`），逐例判 operation / status / 目标学分 / 约束键 / 是否生成长期记忆；跑前先校验用例（`--dry-run`）。
- 产物：`eval/results/baseline_ai.csv`、`eval/results/intent_by_curriculum.csv`、`eval/results/baseline_ai.meta.json`。

实测（真实 qwen-plus，`QWEN_TIMEOUT=32`，108 次调用，8m41s）：

| 项 | 值 |
| --- | --- |
| 总体 | **90/108 = 83.3%** |
| 样本 | 54 用例 × 2 臂 |
| 多轮用例 | 6 条 |
| 模型 / Prompt | `qwen-plus` / `pathpilot-intent-v1.2.9` |

按 cohort×major（两臂结果一致）：

| 届 | 专业 | direct | history |
| --- | --- | --- | --- |
| 2024 | 080910T 数据科学与大数据技术 | 15/19 (78.95%) | 15/19 |
| 2024 | 080717T 人工智能 | 5/5 (100%) | 5/5 |
| 2024 | 110209W 电子商务 | 3/3 (100%) | 3/3 |
| 2024 | 120102 信息管理与信息系统 | 3/3 (100%) | 3/3 |
| 2025 | 080910T 数据科学与大数据技术 | 7/11 (63.64%) | 7/11 |
| 2025 | 080717T 人工智能 | 5/6 (83.33%) | 5/6 |
| 2025 | 080907T 智能科学与技术 | 4/4 (100%) | 4/4 |
| 2025 | 120102 信息管理与信息系统 | 3/3 (100%) | 3/3 |

**两臂逐组完全一致**。已单独验证历史确实注入（`render_turn_context` 在 history 臂输出"最近对话"段），所以这不是对照失效，而是本批用例上"历史"没有改变意图判定——模型主要依赖当前句与方案上下文。这一点如实记录，不据此宣称多轮无增益。

### 失败类别（18 条 = 9 用例 × 2 臂）

| 类别 | 用例 | 期望 → 实际 | 性质 |
| --- | --- | --- | --- |
| 判定分歧 | `c2025-ds-01`、`c2025-mt-01`（4 条） | CREATE_PLAN → UPDATE_GOAL | 语句同时含规划与目标，用例期望偏严 |
| 真实缺陷 | `sw-04`、`cl-02`（4 条） | 期望澄清 → 实际 `ok` | **只给年级/专业时未澄清** |
| 真实缺陷 | `cl-03`（2 条） | 期望 error → 实际 SWITCH_CURRICULUM ok | **跨届混用未拒绝** |
| 真实缺陷 | `c2025-mt-03`（2 条） | ADD_CONSTRAINT → `E-SCHEMA-INVALID` | **多轮追加约束触发协议校验失败** |
| 评测设置限制 | `mem-02`、`mem-03`（4 条） | 期望 CONFIRM/DELETE_MEMORY → CLARIFY | 未注入后端 `pending_memory`，澄清属合理反应 |
| 分类分歧 | `cq-01`（2 条） | COURSE_QUERY → CLARIFY | "先修要求在哪里看"被判为需澄清 |

上述三条真实缺陷只登记、不在本分支修复（组员3 已明确"停止新增功能，缺陷修复按分配配合"）。

## 四、D10：配置冻结 + 两届不同专业真实多轮

- `ai/README.md`：模块职责、冻结配置样例、两个 `prompt_version` 的区别、密钥安全、复验命令、已知限制。
- `scripts/member1/d10_two_cohort_live.py`：两届 × 两专业，独立空库、独立会话，真实 `/chat/turn`。
- `artifacts/live_final_2024_2025.json`：逐轮 `request_id` / `intent_source` / `model` / `prompt_version` / 回答摘要 / 耗时。

实测：

| 项 | 值 |
| --- | --- |
| HTTP 200 | **8/8** |
| `intent_source=qwen` | **8/8** |
| `mock_turns` | **0** |
| 届别 | 2024、2025（两届齐全） |
| 专业 | `080910T`、`080717T`、`080907T` |
| 模型 | `qwen-plus` |
| 耗时 | 4045–15146 ms |

身份绑定方式已在证据 `authorization` 字段注明：开发夹具把 `workflow-demo` 改绑到目标方案（`fixture_rebind=true`），**未执行任何正式动作**（确认 / 回滚 / 记忆写入）。

## 五、复验

```bash
# D8
python -m pytest tests/regression -q

# D9（先校验用例，再真实调用）
python eval/run_intent_eval.py --dry-run
QWEN_TIMEOUT=32 python eval/run_intent_eval.py --live

# D10
QWEN_TIMEOUT=32 python scripts/member1/d10_two_cohort_live.py

# 全量
python -m pytest -q
```

全量实测：**748 passed in 58.73s**（基线 729 + 新增 19）。

## 六、边界与限制

1. **不改产品行为**：本分支只新增评测数据、驱动脚本、证据与文档，未改 `ai/*` 与 `backend/*` 的运行逻辑。
2. **不修已知缺陷**：D9 暴露的三条真实缺陷只登记，等组员3 分配后再动。
3. **依赖差异**：`pymupdf==2.2` 是硬依赖（连带 `onnxruntime`、`numpy`、`pymupdf-layout`），缺失时规则检索降级，不计为通过。
4. **密钥**：证据与终端只含 `sha256[:12]` 指纹与 `request_id`，不含任何密钥本体。

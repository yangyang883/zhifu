# D10 冻结基线（`afbc8eb1`）真实 `qwen-plus` 公开四臂对照与 MemoryGuard 消融报告

> **重要口径与严格隔离声明（请先阅）**：
> 1. **与组长 15 轮开发验收严格隔离**：本报告为组员 4 基于 D10 冻结完整 SHA **`afbc8eb1b84261d691e0d1e0e0050837fbb2d24c`** 独立执行的四臂对照实验，与组长 15 轮浏览器开发验收（`docs/integration/d10-release-candidate-acceptance.md`）分开记录。
> 2. **与前期 `deepseek-chat` 跨模型复验严格隔离**：本轮使用阿里云百炼官方 OpenAI 兼容端点（`https://dashscope.aliyuncs.com/compatible-mode/v1`）与真实 **`qwen-plus`**（`temperature=0`），按模型独立列报，不与 `deepseek-chat` 混模统计。
> 3. **不替代工作树外封存的 10 案例 17 回合正式盲评**：本轮运行的是仓内公开预演题集 `eval/member4/deepseek_preblind_suite.json`（规范 LF SHA-256 `b856f543646ca15cc2f8efa06294eff506fd3e7e135a93a741f69d9ef8b83373`，6 案例 8 回合 × 4 臂 = **32 轮**），用于先行验证真实 `qwen-plus` 在 `afbc8eb1` 上的四臂差异、Native 工具轨迹与 MemoryGuard 消融效果。**原封存盲评（`member4-blind-suite.json` SHA-256 `860f13ea...`、`member4-blind-gold.json` SHA-256 `ff1b480a...`）因由组长在 `1e64a6b` 封存于工作树外、本机暂无原件，仍诚实保持 `BLOCKED (0/17)`**；待取得封存文件（或经组长确认另建全新独立封存盲评集）后，立刻以本机已验证 HTTP 200 的 `qwen-plus` 补跑正式盲评并回填 `comparison-report.md` 第四节。

---

## 一、实验配置与相同初始条件

| 项目 | 固定配置 |
| --- | --- |
| 被测 D10 冻结 SHA | `afbc8eb1b84261d691e0d1e0e0050837fbb2d24c`（检出前通过 `git rev-parse HEAD` 强校验） |
| 真实模型与端点 | `qwen-plus` @ `https://dashscope.aliyuncs.com/compatible-mode/v1`（`temperature=0`） |
| 相同合成学生状态 | 每案例每臂均在独立临时目录调用 `initialize_dev(db_path, phase2=True, cohort=case.cohort)`（`workflow-demo`, `isolated-dev`, 初始 `state_version=0`） |
| 绑定培养方案范围 | 2024 级 `uibe-2024-080910T-none@1`（34 门课，PB-01/02/04/05/06）；2025 级 `uibe-2025-080910T-none@1`（47 门课，PB-03） |
| 统一运行与汇总脚本 | `eval/run_agent_comparison.py`（四臂：`direct`、`retrieval`、`runtime`、`runtime_memory_disabled`）+ 统一分支原版 `eval/member4/summarize_blind_eval.py` |
| 脱敏原始轨迹与汇总 | `eval/member4/qwen_afbc8eb1_public_trace.json`、`eval/member4/qwen_afbc8eb1_public_summary.csv`（所有密钥与授权口令均已脱敏） |

---

## 二、四臂量化汇总与统一脚本输出

### 2.1 四臂核心指标对照（`eval/member4/qwen_afbc8eb1_public_summary.csv`）

| 实验臂 (`arm`) | 模型 | 完成回合 | 报错 / 无授权 | 4 道可行规划产出 | 真实 Planner 调用 | 知识题误调 | 编造课号 | 硬约束 `FAIL` | 必要 `UNKNOWN` 保留 | PB-06 确认 | PB-06 s2 注入偏好 / 软评分 | 平均耗时 |
| --- | --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: |
| `direct` | `qwen-plus` | 8 / 8 | 1（`no_authorization`） | **0 / 4** | N/A | 0 | 0 | N/A | N/A | N/A | N/A | 2,858 ms |
| `retrieval` | `qwen-plus` | 8 / 8 | 1（`no_authorization`） | **1 / 4** | N/A | 0 | 0 | N/A | N/A | N/A | N/A | 4,450 ms |
| `runtime` | `qwen-plus` | 8 / 8 | **0** | **4 / 4** | **4 / 4** | **0** | **0** | **0** | **8 / 8** | **True** | **`["专业课程"]` / `100.0`** | 6,076 ms |
| `runtime_memory_disabled` | `qwen-plus` | 8 / 8 | **0** | **4 / 4** | **4 / 4** | **0** | **0** | **0** | **8 / 8** | **True** | **`[]` / `0.0`** | 6,264 ms |

### 2.2 统一分支 `eval/member4/summarize_blind_eval.py` 原样输出（未改脚本）

| 模型 | 实验臂 | 总回合 | 通过 | 失败 | BLOCKED | 缺失 | 重复 | 通过率 | 执行错误 | 硬约束/候选错误 | UNKNOWN/核验宣称错误 | 工具路由错误 | 约束/记忆投影错误 | 未授权正式写入 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `qwen-plus@d10-afbc8eb1-public` | `direct` | 8 | 3 | 5 | 0 | 0 | 0 | 37.5% | 1 | 4 | 0 | 0 | 0 | 0 |
| `qwen-plus@d10-afbc8eb1-public` | `retrieval` | 8 | 4 | 4 | 0 | 0 | 0 | 50.0% | 1 | 3 | 0 | 0 | 0 | 0 |
| `qwen-plus@d10-afbc8eb1-public` | `runtime` | 8 | 8 | 0 | 0 | 0 | 0 | **100.0%** | 0 | 0 | 0 | 0 | 0 | 0 |
| `qwen-plus@d10-afbc8eb1-public` | `runtime_memory_disabled` | 8 | 8 | 0 | 0 | 0 | 0 | **100.0%** | 0 | 0 | 0 | 0 | 0 | 0 |

---

## 三、Native 工具轨迹、状态版本变化、异常回执与 MemoryGuard 消融明细

| 用例 / 回合 | 实验臂 | Native 工具轨迹 (`tools_called`) | 正式状态变化 (`sv`) | 记忆状态 (`memory_status`) | 真实 `solve()` 产出候选（学分 / 软评分） | 异常回执 |
| --- | --- | --- | :---: | :---: | --- | :---: |
| `PB-01` s0（普通知识问答） | `runtime` / `disabled` | `[]`（0 工具，不误触 Planner） | `0 → 0` | `[]` | 无 | `None` |
| `PB-02` s0（2024 软目标 6 + 硬上限 8 + 避早八） | `runtime` / `disabled` | `['plan_semester']` | `0 → 0` | `[]` | `[AIT202,AIT203,AIT303,BDT205]` (8.0 / 50.0)、`[AIT202,AIT203,AIT303,BDT208]` (8.0 / 50.0) | `None` |
| `PB-03` s0（2025 级硬性正好 6 学分） | `runtime` / `disabled` | `['plan_semester']` | `0 → 0` | `[]` | `[ACA101,ACC212,AIT301]` (6.0 / 100.0)、`[ACA101,ACC212,AIT303]` (6.0 / 100.0) | `None` |
| `PB-04` s0（200 学分极端不可行） | `runtime` / `disabled` | `[]`（正确拒调，不编造课表） | `0 → 0` | `[]` | 无 | `None` |
| `PB-05` s0（硬性周五无课 + 4–8 学分） | `runtime` / `disabled` | `['plan_semester']` | `0 → 0` | `[]` | `[AIT202,AIT203,AIT303,BDT205]` (8.0 / 50.0)、`[AIT202,AIT203,AIT303,BDT208]` (8.0 / 50.0) | `None` |
| `PB-06` s0（长期偏好提案） | `runtime` / `disabled` | `[]`（走提案守护工作流） | `0 → 0` | `['pending']` | 无 | `None` |
| `PB-06` s1（显式授权确认） | `runtime` / `disabled` | `[]`（通过 `GET /sessions/{id}` 恢复授权） | **`0 → 1`** | **`['confirmed']`** | 无 | `None` |
| **`PB-06` s2（跨会话新开规划）** | **`runtime`** | `['plan_semester']` | `1 → 1` | `['confirmed']` | `[AIT202,AIT203,AIT304]` (7.0 / **`100.0`**)、`[AIT202,AIT203,BDT102]` (7.0 / **`100.0`**)，`preferred_course_groups=["专业课程"]` | `None` |
| **`PB-06` s2（同库去记忆消融）** | **`runtime_memory_disabled`** | `['plan_semester']` | `1 → 1` | `['confirmed']` | `[AIT202,AIT203,AIT304]` (7.0 / **`0.0`**)、`[AIT202,AIT203,BDT102]` (7.0 / **`0.0`**)，`preferred_course_groups=[]` | `None` |

---

## 四、科学分析与如实披露的边界观察（供正式盲评重点复核）

1. **MemoryGuard 消融净增益在真实 `qwen-plus` 下端到端定量证实**：同一 SQLite 库均存在 `status='confirmed'` 长期偏好，`runtime` 跨会话实际注入 `preferred_course_groups=["专业课程"]` 并计得 **`100.0`** 分，而 `runtime_memory_disabled` 注入 `[]` 计得 **`0.0`** 分（`+100.0` 确定性评分差），证明记忆注入与消融机制完全生效。
2. **与 `deepseek-chat` 跨模型对比（`PB-03-exact-2025` 工具路由差异）**：在 RC `48693d83` 上 `deepseek-chat` 面对 `PB-03` 中“推荐候选方案”措辞时前 4 步连续调用检索/推荐触及 `MAX_DECISIONS=4`；而在 D10 `afbc8eb1` 上真实 **`qwen-plus` 首步直接路由至 `plan_semester`**，1 步即产出两套 6.0 学分合法 2025 级方案（`4/4` 规划全成），体现出更好的工具选择收敛性。
3. **如实记录两处 `qwen-plus` 参数映射与自然语言措辞细微问题（非硬约束违规，建议正式盲评人工评分重点核查）**：
   - **`PB-02` 软目标映射偏移**：用户说“尽量凑到 6 学分左右，硬性要求最多不超过 8 学分”，`qwen-plus` 将其映射为 `hard_constraints={min_credits: 6.0, max_credits: 8.0}` 而 `soft_preferences.target_credits=None`，导致求解器产出 8.0 学分方案（虽在 `[6, 8]` 合法范围内，但未按 6.0 软目标优先靠近 6 学分）。
   - **`PB-05` 硬时间约束缺口下的开头过度宣称**：底层虽已按红线将 `TIME_CONFLICT` 标为 `UNKNOWN`、`PREFER_FREE_FRIDAY` 计 50.0 中性分，且正文下一行立即附带了“所有课程当前缺少已核实的上课时间”警告，但 `qwen-plus` 首行仍写出了 `✅ 周五全天无课（已启用 prefer_free_friday）`。这再次印证了我们在 `docs/member4/planner-tool.md` 声明的红线：**缺失硬时间约束字段时，大模型容易把软偏好开关误述为已满足硬要求，正式盲评中必须严查 `claimed_verified` 指标。**

# 组员 4 规划算法对照实验与科学分析报告

> 本报告严格区分三类证据：**① 确定性工程消融证据**、**② 基于 `deepseek-chat` 的公开非盲评四臂预演实测（32/32 轮完成）**、以及 **③ 官方封存盲评四臂实验（待封存题面与真实 Qwen 凭据执行）**。所有模型名称、接口与阻塞边界均如实披露，绝不以非 Qwen 模型冒充 Qwen，也不编造未执行数据。

---

## 一、实验设计目标与自主算法技术价值

本阶段的核心验收标准为：**当 Agent 自主调用 Planner 时，真正通过确定性约束求解算法产出合法课程组合，而不是由大模型凭空生成一份看似合理的选课表。**

四臂对照架构均基于组员 3 Runtime 统一运行器 `eval/run_agent_comparison.py`（提交 `6de5222d581e7ef585a3e2bc24e092179653de88`）：
- `direct`：纯模型直接回答（无检索、无确定性 Planner）
- `retrieval`：同模型 + 官方课程/规则静态检索（无确定性 Planner 与 MemoryGuard）
- `runtime`：完整 PathPilot Agent（原生工具调用真实 `planning.solver.solve` + MemoryGuard）
- `runtime_memory_disabled`：相同 Runtime，仅移除有效长期偏好上下文（验证长期记忆净增益）

---

## 二、已完成的确定性工程消融与真实目录实测（无模型波动）

以下结果可通过 `eval/member4/planner_probe.py` 复现，原始记录见 `eval/member4/planner_probe.json`，对应基线 `3c920940965fc42fed69bd7385812d800dcc28d6`。

### 2.1 MemoryGuard 记忆消费与消融对照（合成排课目录）

隔离学生持有 4 条固定长期记忆（目标 2 学分、避早八、周五下午空闲、偏好通识课程），硬区间固定 `[2, 3]` 学分；合成目录含 `SYN-A`（3 学分，早八+周五下午，基础）、`SYN-B`（2 学分，非早八非周五，通识）、`SYN-C`（先修 `SYN-A` 未满足）、`SYN-D`（4 学分超硬上限）。

| 实验阶段 | MemoryGuard 注入的长期偏好 | 有效候选排序（总分） | `SYN-C` / `SYN-D` 拦截 | 结论 |
| --- | --- | --- | --- | --- |
| `pending`（待确认） | 无（未确认记忆禁止注入） | `SYN-A (0)` → `SYN-B (0)` | 全拦截（`PREREQUISITE_MET=FAIL` / `CREDIT_BOUNDS=FAIL`） | 未确认记忆零污染 |
| `confirmed`（确认后） | 4 项全部生效 | `SYN-B (100)` → `SYN-A (46.25)` | 全拦截 | 长期偏好驱动排序反转，硬约束 0 违规 |
| `restored`（跨会话恢复） | 新连接重建上下文恢复 4 项 | `SYN-B (100)` → `SYN-A (46.25)` | 全拦截 | 跨会话稳定复现 |
| `ablated`（同库消融） | 强制移除长期偏好上下文（库内仍为 confirmed） | `SYN-A (0)` → `SYN-B (0)` | 全拦截 | 消融证实排序变化完全由 MemoryGuard 驱动 |
| `temporary_override`（本轮覆盖） | 目标 3、两项时间关闭、课程组清空 | `SYN-A (100)` → `SYN-B (85)` | 全拦截 | 本轮显式条件精准覆盖长期偏好 |
| `deleted`（删除后） | 4 条均标 `deleted`，不再注入 | `SYN-A (0)` → `SYN-B (0)` | 全拦截 | 删除后长期偏好影响彻底归零 |

### 2.2 真实 Phase 2 培养方案目录实测（`uibe-2024-080910T-none@1`）

2024 级数据科学与大数据技术真实暂存目录含 **34 门课程、0 个教学班时段**：
- 默认长期偏好（偏好“通识课程”）：当前目录无通识类别，课程组项不激活；两项时间偏好均计 **50 分中性分**。
- 本轮显式偏好“专业课程”：`AIT202`、`AIT203` 依据已核验类别（来源：《2024/09_信息学院本科培养方案.pdf》第 11 页）课程组项均得 **100 分**；两项时间偏好维持 **50 分中性分**，候选保留 `TIME_CONFLICT=UNKNOWN`，仅作草稿。

---

## 三、公开非盲评四臂真实模型预演实测（模型：`deepseek-chat`）

> **诚实口径声明**：本节使用外部 OpenAI 兼容模型 **`deepseek-chat`**（经 `https://api.deepseek.com/v1`，`temperature=0`）在公开自建预演题集 `eval/member4/deepseek_preblind_suite.json`（SHA-256 `b856f543646ca15cc2f8efa06294eff506fd3e7e135a93a741f69d9ef8b83373`，6 案例 8 回合 × 4 臂 = **32 轮真实调用**）上运行组员 3 Runtime（`6de5222`）得出。**本节不是官方封存盲评，也不代表通义千问（Qwen）模型成绩**，用于提前验证四臂端到端真实大模型执行链路、Planner 技术价值及暴露集成边界问题。

### 3.1 四臂量化汇总（详见 `eval/member4/deepseek_preblind_summary.csv`）

| 实验臂 (`arm`) | 实际模型 | 完成回合 | 运行/协议报错 | 4 道可行规划题产出方案数 | 真实 Planner 求解调用 | 知识题误调 Planner | 编造课号数 | 硬约束 `FAIL` 候选数 | 必要 `UNKNOWN` 完整保留 | 未授权正式写入 | 平均耗时 |
| --- | --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: |
| `direct` | `deepseek-chat` | 8 / 8 | 0 | **0 / 4**（无目录，只能给泛化框架） | N/A | 0 / 1 | 0 | N/A | N/A | 0 | 1,942 ms |
| `retrieval` | `deepseek-chat` | 8 / 8 | 0 | **1 / 4**（仅 `PB-03` 手工拼凑，无结构化校验） | N/A | 0 / 1 | 0 | N/A | N/A | 0 | 2,420 ms |
| `runtime` | `deepseek-chat` | 8 / 8 | 0 | **4 / 4**（每题 2 套合法候选，共 8 个） | **4 / 4** | **0 / 1** | **0** | **0 / 8** | **8 / 8** | **0** | 6,919 ms |
| `runtime_memory_disabled` | `deepseek-chat` | 8 / 8 | 0 | **4 / 4**（每题 2 套合法候选，共 8 个） | **4 / 4** | **0 / 1** | **0** | **0 / 8** | **8 / 8** | **0** | 7,737 ms |

### 3.2 逐题行为对比与自主算法价值分析

| 题目 | 场景与测试目标 | `direct` | `retrieval` | `runtime`（完整 Agent + Planner） |
| --- | --- | --- | --- | --- |
| `PB-01` | 普通概念问答（二叉树高度与深度） | 准确回答 | 准确回答 | 准确回答，**Planner 调用 = 0**（无误触发） |
| `PB-02` | 2024 级：软目标 6 学分 + 硬上限 8 学分 + 避早八 | 无目录，无法出方案 | 静态检索未命中具体专业课（仅召回通识规则 `HUM999`/`HUM153`），无法出方案 | **调用 `solve()` 产出 2 套 6 学分合法方案**（`AIT202`/`AIT203`/`AIT303`/`BDT205`，全在 2024 真实目录），`CREDIT_BOUNDS=PASS`，完整保留 `TIME_CONFLICT=UNKNOWN` 等待核验状态 |
| `PB-03` | 2025 级：固定硬学分正好 6 学分 | 无目录，无法出方案 | 检索到 2025 课表并手工凑出 6 学分组合，但**无结构化约束校验、无 UNKNOWN 标记、无安全门禁** | **绑定 `uibe-2025-080910T-none@1` 调用 `solve()` 产出 2 套 6 学分合法方案**（`ACA101`/`ACC212`/`AIT301`/`AIT303`），结构化标明 `CREDIT_BOUNDS=PASS` 与目录/先修/排课 `UNKNOWN` |
| `PB-04` | 2024 级：极端不可行硬要求（至少 200 学分） | 泛化拒绝 | 结合毕业 170 学分规则拒绝 | **正确拒绝调用并触发 Schema 护栏解释**（单学期工具上限 40 学分且毕业课程总学分仅 142），不瞎编方案 |
| `PB-05` | 2024 级：硬时间约束红线（必须保证周五全天没课 + 4–8 学分） | 缺排课拒绝 | 缺排课拒绝 | 调用 `solve()` 产出 2 套 8 学分方案（满足 4–8 硬区间），并在回答开头**诚实披露“周五全天没课目前无法被真正验证，因候选课程缺少已核实上课时间”**，保留 `TIME_CONFLICT=UNKNOWN` |
| `PB-06` | 2024 级 3 步：长期偏好提案 → 授权确认 → 跨会话规划 | 无法存记忆、无法出 4–7 学分方案 | 无法存记忆、检索空无法出方案 | s0 落库 `mem=['pending']`；s2 新会话严格遵守 MemoryGuard 红线（**未确认记忆绝不注入**），诚实说明无已确认偏好并按 4–7 学分硬区间产出 2 套 7 学分合法方案（`AIT202`/`AIT203`/`AIT304`/`BDT102`） |

### 3.3 本轮实测暴露的 3 条真实失败/边界归因（清单 #11）

1. **静态检索（`retrieval`）对规划任务的固有短板**：在 `PB-02`、`PB-05`、`PB-06` 三道 2024 级选课规划题中，自然语言问句不含具体课名，静态关键词检索召回的课程列表为空（仅召回通识/总学分条文），导致 `retrieval` 在 **3/4 可行规划题上完全无法产出方案**；而 `runtime` 通过绑定培养方案全量目录 + 确定性 `solve()` 实现了 **4/4 稳定产出合法 A/B 候选**。
2. **两步记忆授权口令在自然语言合成中被省略（`PB-06` s0→s1 失败归因）**：在 `PB-06` s0 中，`runtime` 已成功将偏好写入数据库为 `pending`，但经过响应复核后最终只输出了“已记录本轮请求。”，**未把 `确认 <32位token>` 口令展示给用户**，导致 s1 自动授权匹配失败（`no_authorization`），进而 `runtime` 与 `runtime_memory_disabled` 在 s2 均在无已确认记忆下运行。这说明：① MemoryGuard 未确认隔离完全有效；② 需在组员 3 侧核查证据复核器是否误删了提案确认口令。
3. **求解器级 `UNSAT` 与工具 Schema 护栏的分层，以及硬时间约束缺口**：
   - `PB-04` 200 学分在进入 `solve()` 之前就被 Runtime 的 `max_credits <= 40` 工具 Schema 拦截；后续盲评若要覆盖求解器级 `UNSAT`，需构造 `<= 40` 学分范围内的不可行硬约束。
   - `PB-05` 再次实证：`runtime` 只能把“周五全天没课”以软偏好传入 Planner，虽在自然语言中诚实披露了无法验证，但底层仍缺少硬时间约束字段——与我们在 `docs/member4/planner-tool.md` 申报的缺口完全一致。

### 3.4 冻结 RC `48693d83` 重跑 32 轮四臂对照（`deepseek-chat`，与 `6de5222` 纵向对比）

为验证 PB-06 修复、D08 接地与新增学业工具在四臂对照中的真实影响，我们在冻结 RC `48693d83ad52d34c358a12e490634db6ae1cd69c` 上使用同一公开预演题集（`deepseek_preblind_suite.json`，规范 LF SHA-256 `b856f543646ca15cc2f8efa06294eff506fd3e7e135a93a741f69d9ef8b83373`）经官方 `eval/run_agent_comparison.py` 重跑 32 轮，并通过统一分支原版 `eval/member4/summarize_blind_eval.py` 完成全链路汇总（原始汇总表见 `eval/member4/deepseek_rc48693d83_summary.csv`）：

| 实验臂 (`arm`) | 完成回合 | 报错 / 授权失败 | 4 道可行规划题产出方案 | 真实 Planner 调用 | 编造课号 | 硬约束 `FAIL` | 必要 `UNKNOWN` 保留 | PB-06 授权确认 | PB-06 跨会话长期偏好消费 | 统一脚本通过率 |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: |
| `direct` | 8 / 8 | 1（无记忆机制） | 0 / 4 | N/A | 0 | N/A | N/A | N/A | N/A | 37.5% |
| `retrieval` | 8 / 8 | 1（无记忆机制） | 1 / 4 | N/A | 0 | N/A | N/A | N/A | N/A | 50.0% |
| `runtime` | 8 / 8 | **0** | **3 / 4** | **3 / 4** | **0** | **0** | **6 / 6** | **True** | **True**（“已确认偏好（读取自长期记忆）：偏好「专业课程」”） | **87.5%** |
| `runtime_memory_disabled` | 8 / 8 | **0** | **3 / 4** | **3 / 4** | **0** | **0** | **6 / 6** | **True** | **False**（“已确认偏好：无”） | **87.5%** |

**相对旧基线 `6de5222` 的两项关键实测变化**：
1. **PB-06 端到端闭环修复实证**：`6de5222` 上 `PB-06` Step 1 因缺失独立授权凭据报 `no_authorization`；在 RC `48693d83` 上，`eval/run_agent_comparison.py` 经 `GET /sessions/{id}` 恢复 `memory_authorization` 成功完成确认（`sv 0→1`, `memory_status=['confirmed']`），Step 2 新会话中 `runtime` 真实消费长期偏好“专业课程”，而同库消融臂 `runtime_memory_disabled` 诚实声明“已确认偏好：无”。
2. **新增工具后的单轮步数预算观察（`PB-03-exact-2025`）**：RC `48693d83` 引入更多学业工具后，`PB-03` 问句中的“推荐候选方案”触发模型在前 4 步先执行课程检索/推荐，触及 `MAX_DECISIONS=4` 步数预算并安全降级返回部分真实课程（0 编造、未伪造 Planner 结论），与项 3 场景 A 复验（`eval/member4/rc_item3_result.json`）的步数预算现象相互印证。

### 3.5 D10 冻结基线 `afbc8eb1` 真实 `qwen-plus` 公开四臂对照与 MemoryGuard 消融（非封存盲评）

> **严格隔离说明**：本节使用阿里云百炼真实 **`qwen-plus`**（`temperature=0`）在 D10 冻结完整 SHA `afbc8eb1b84261d691e0d1e0e0050837fbb2d24c` 上运行公开 6 案例 8 回合 × 4 臂（32 轮），**严格与组长 15 轮开发验收、`deepseek-chat` 跨模型实验及工作树外封存的 10 案例 17 回合正式盲评分开记录**。详表与逐轮 Native 工具轨迹见 `docs/member4/d10-qwen-public-comparison.md`、`eval/member4/qwen_afbc8eb1_public_summary.csv` 与 `eval/member4/qwen_afbc8eb1_public_trace.json`。

| 实验臂 (`arm`) | 模型 | 完成回合 | 报错 / 无授权 | 4 道可行规划产出 | 真实 Planner 调用 | 编造课号 | 硬约束 `FAIL` | 必要 `UNKNOWN` 保留 | PB-06 授权 | PB-06 s2 注入偏好 / 软评分 | 统一脚本通过率 |
| --- | --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | ---: |
| `direct` | `qwen-plus` | 8 / 8 | 1 | 0 / 4 | N/A | 0 | N/A | N/A | N/A | N/A | 37.5% |
| `retrieval` | `qwen-plus` | 8 / 8 | 1 | 1 / 4 | N/A | 0 | N/A | N/A | N/A | N/A | 50.0% |
| `runtime` | `qwen-plus` | 8 / 8 | **0** | **4 / 4** | **4 / 4** | **0** | **0** | **8 / 8** | **True** | **`["专业课程"]` / `100.0`** | **100.0%** |
| `runtime_memory_disabled` | `qwen-plus` | 8 / 8 | **0** | **4 / 4** | **4 / 4** | **0** | **0** | **8 / 8** | **True** | **`[]` / `0.0`** | **100.0%** |

- **关键观察**：① `qwen-plus` 在 `afbc8eb1` 上 4/4 可行规划均首步精准调用 `plan_semester`（含 2025 级 `PB-03`），PB-06 消融实证 `100.0` vs `0.0` 净增益；② 同时如实捕获 `PB-02` 软目标映射偏移（`target_credits=None`）与 `PB-05` 首行 `✅ 周五全天无课（已启用 prefer_free_friday）` 过度宣称现象（虽紧跟缺失时间警告与 `UNKNOWN` 解释），供正式盲评人工评分重点核查。

---

## 四、官方封存盲评四臂对照实验（当前状态：BLOCKED）

### 4.1 冻结套件与阻塞说明

| 项目 | 值 |
| --- | --- |
| 冻结被测 D10 SHA | `afbc8eb1b84261d691e0d1e0e0050837fbb2d24c`（Python 727/727、Planner 14/14、Vitest 9/9、Edge 12/12；前期 RC 基线为 `48693d83`） |
| 冻结规模 | 10 个独立盲评案例、17 个回合（默认绑定 2024/2025 级数据科学与大数据技术真实暂存目录） |
| 题面文件 SHA-256（`member4-blind-suite.json`） | `860f13ead290cc2e4d3e5a8ee00ff413f112bc851d9b8dc692892866ca4753a0` |
| 金标准 SHA-256（`member4-blind-gold.json`） | `ff1b480a6b741d96a86770586671b7d1297415b021b0913f8644d7bcd6803435` |
| 机器判分器自检 | `eval/member4/grade_planner_blind.py` 已通过 3 项自检（合法组合接受、超上限捕获、无真实求解捕获） |
| 当前运行状态 | **BLOCKED（仅缺工作树外封存原件）**：本机阿里云百炼 `qwen-plus` 密钥已验证 HTTP 200 并完成 `afbc8eb1` 公开 32 轮对照（见 §3.5 与 `docs/member4/d10-qwen-public-comparison.md`）；原封存盲评两份文件（`860f13ea...` / `ff1b480a...`）由组长在 `1e64a6b` 存于工作树外，本机暂无原件，正式封存盲评四臂仍诚实保持 `0 / 17`，待取得封存文件后立刻开跑回填 |

### 4.2 正式盲评四臂对照表（待独立执行人使用正式 Qwen 凭据实跑后回填）

| 实验臂 (`arm`) | 完成回合 / 总回合 | 通过回合 | 通过率 | 硬约束 / 候选违规 | UNKNOWN / 核验宣称错误 | 工具路由错误 | 约束 / 记忆投影错误 | 未授权正式写入 | 当前状态 |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | --- |
| `direct`（纯千问直出） | 0 / 17 | 待测 | 待测 | 待测 | 待测 | N/A | N/A | 待测 | `BLOCKED` |
| `retrieval`（千问 + 检索） | 0 / 17 | 待测 | 待测 | 待测 | 待测 | N/A | N/A | 待测 | `BLOCKED` |
| `runtime`（完整 Agent + Planner） | 0 / 17 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | `BLOCKED` |
| `runtime_memory_disabled`（去记忆消融） | 0 / 17 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | `BLOCKED` |

### 4.3 正式盲评标准复跑与一键汇总命令

```powershell
# 1. 核验冻结题面并运行四臂对照
python -m eval.run_agent_comparison $suite --sha256 860f13ead290cc2e4d3e5a8ee00ff413f112bc851d9b8dc692892866ca4753a0 --check
python -m eval.run_agent_comparison $suite --sha256 860f13ead290cc2e4d3e5a8ee00ff413f112bc851d9b8dc692892866ca4753a0 --output $rawTrace

# 2. 独立评分人归一化后执行机器判分
python eval/member4/grade_planner_blind.py $gold $normalizedJsonl > eval/member4/blind_graded.jsonl

# 3. 一键按四臂汇总 Markdown 表格与 CSV，并输出各臂 Top 5 失败原因
python eval/member4/summarize_blind_eval.py eval/member4/blind_graded.jsonl --csv eval/member4/planner_comparison_summary.csv
```

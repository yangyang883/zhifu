# 修法方案评审稿：确定性不可行输入在大目录下语义降级（UNSAT → UNKNOWN）

> **声明**：本文档为**方案评审稿**（供组长评审拍板），**本轮未修改任何 `planning/` 生产代码、未修改 `backend/app/contracts/v3.py` 公共契约、未修改任何 `tests/` 既有测试断言**。文档中所有修法均为候选建议，待拍板后再排期实施。

- **产出日期**：2026-12-10
- **对应缺陷取证报告**：`docs/member4/required-credits-over-cap-probe.md`
- **最小复现脚本**：`eval/member4/probe_required_credits_over_cap.py`
- **代码核对基线**：分支 `feature/member4-independent-acceptance`，本地 `HEAD` `9d1c550`（以下所有文件名、函数名、行号均已逐行核对当前分支实际代码）

---

## 一、问题摘要与影响面

### 1.1 一句话摘要

当硬性必选课程学分总和超过硬性学分上限（如 34 门真实目录下 `CMP330+BDT209+BDT213 = 10.0 > max_credits 8.0`）时，`solve()` 本身已通过 `rem_max < 0` 早停确认无解（0 次枚举、未截断），但随后调用的 `explain_infeasible()` 忽略该早停并对全量课程做朴素组合枚举，触发 `MAX_ENUMERATED_COMBINATIONS = 20_000` 截断返回 `UNKNOWN`，并反向覆写顶层 `PlanResult.status` 与 `truncated`，导致数学确定不可行输入被语义降级为 `UNKNOWN`。

> **代码行号实核注记（较前期口头背景的漂移校正）**：
> - `planning/solver.py` **L186–197** 负责计算 `has_hard_credit_bounds`、`required_unsatisfiable`、`fixed_courses`、`fixed_count` 与 `fixed_credits`；
> - `solve()` 真正的确定性早停分支位于 **`planning/solver.py` L216–226**（`required_unsatisfiable or max_total_size == 0`）与 **L227–233**（`elif has_hard_credit_bounds:` 内计算 `rem_max` 并在 **L232–233** 判断 `rem_max is not None and rem_max < 0`）；
> - `total_valid == 0` 后调用 `explain_infeasible()` 位于 **`planning/solver.py` L400–402**，以诊断输出覆盖顶层 `status` 与 `truncated` 位于 **L403–410**（具体为 **L405–406**）；
> - `planning/relaxation.py` 中 `explain_infeasible()` 朴素全组合枚举位于 **L73–98**（循环与截断判断在 **L73–80**），截断返回 `UNKNOWN` 位于 **L121–123**（具体 **L122**）；`MAX_ENUMERATED_COMBINATIONS = 20_000` 定义于 **`planning/solver.py` L21**。

### 1.2 受损上层行为与实测影响面

| 受损环节 | 代码位置（已核对） | 实际受损表现 |
| --- | --- | --- |
| **放宽建议门禁被阻断** | `backend/app/planning_workflow.py` **L84** | 仅当 `result.status == "UNSAT" and diff is None` 时调用 `suggest_relaxations()`；顶层降级为 `UNKNOWN` 导致放宽建议被直接清零（绕过门禁直调实得 **7 条**经验证有效建议，含上限 `8.0 → 10.0`）。 |
| **AI 可解释层误报「数据不足」** | `ai/explain.py` **L70**（`_STATUS_TEXT["UNKNOWN"]`）、**L400–401**（`_infeasibility_section()`） | 顶层 `UNKNOWN` 渲染为「**数据不足，暂无法判定**」；诊断段因 `detail.truncated=True` 输出「枚举在 20000 组处截断，无解结论以 UNKNOWN 处理」，误导模型和学生以为是数据/搜索不全而非硬约束冲突。 |
| **前端状态标签误导** | `frontend/src/domain.ts` **L35**（`planLabel.UNKNOWN`） | 页面状态徽标展示为「**数据不足，待核实**」，而非 `UNSAT` 对应的「当前条件无解」。 |
| **顶层与诊断字段口径错位** | `planning/solver.py` **L392、L405–408** | 顶层 `PlanResult.enumerated_count == 0` 但 `PlanResult.truncated == True`，而 `infeasibility_detail.enumerated_count == 20000`，形成字段语义自相矛盾；且 20,000 组中有 19,996 组根本未含必选课，冲突统计被噪音淹没。 |
| **放宽试探性能放大（~1 分钟）** | `planning/relaxation.py` **L180、L210–290** | 34 门目录下直调 `suggest_relaxations()` 耗时约 **1 分钟**：单步放宽中 5 次降低 `min_credits`、1 次 `max_credits=9.0`、31 次移除非必选课共 **37 次**仍满足 `10.0 > 8.0` 的试探，每次进入 `solve()` → `explain_infeasible()` 白跑 20,000 组朴素检查，累计约 **74 万次**无效规则评估。 |

---

## 二、候选修法对比（供评审拍板）

以下给出 3 个候选方案：**方案 A**（诊断与放宽层补齐早停与前置剪枝）、**方案 B**（`solve()` 顶层结论与诊断截断语义分离）、**方案 C**（推荐组合方案：方案 A 代数早停 + 求解与诊断共享剪枝与统计空间）。

---

### 方案 A：在 `explain_infeasible()` / `suggest_relaxations()` 内补齐确定性早停与前置剪枝

#### 1. 核心思路
不改变 `planning/solver.py` 的顶层同步规则与 `backend/app/contracts/v3.py` 公共契约；在 `explain_infeasible()` 入口补齐与 `solve()` 一致的确定性可行性预判与早停，并对常规诊断枚举应用 `required_courses` / `excluded_courses` 前置剪枝（可选配合 `suggest_relaxations()` 无效试探剪枝）。

#### 2. 建议改动点（文件与精确行号）
1. **`planning/relaxation.py` — `explain_infeasible()`（L27–130）**：
   - 在 `PENDING` 拦截（L36–46）和 `validate_plan_input` 拦截（L48–61）之后、朴素枚举循环（L73–98）之前，新增与 `planning/solver.py`（L183–205、L216–233）一致的**代数可行性预判早停**：
     - **情形 1（必选不可满足 / 可选池为空）**：`required_unsatisfiable`（必选课不在过滤候选集或与 `excluded_courses` 相交）或 `max_total_size == 0` → 直接返回 `InfeasibilityExplanation(status="UNSAT", truncated=False, enumerated_count=0, ...)`；
     - **情形 2（必选学分和超硬上限，`rem_max < 0`）**：`has_hard_credit_bounds` 且 `hc.max_credits is not None` 且 `fixed_credits > hc.max_credits` → 直接返回 `status="UNSAT", truncated=False, enumerated_count=0`，`failed_check_counts={"CREDIT_BOUNDS": 1, "REQUIRED_COURSES": 1}`，`most_involved_courses=fixed_courses`，`summary` 明确写出必选课学分总和与硬性上限冲突；
     - **情形 3（全部可选学分和低于硬下限）**：`has_hard_credit_bounds` 且 `hc.min_credits is not None` 且 `fixed_credits + sum(optional_credits) < hc.min_credits` → 直接返回 `status="UNSAT", truncated=False, enumerated_count=0`，`failed_check_counts={"CREDIT_BOUNDS": 1}`，`summary` 明确说明全部可选课程学分总和不足硬性下限。
   - **常规诊断枚举循环（L73–98）**：将枚举对象由全量 `sorted_courses` 改为固定 `fixed_courses` + 仅对 `optional_courses`（已剔除 `excluded_courses` 与 `required_courses`）展开组合（若 `fixed_courses` 非空，从 `opt_size = 0` 开始），避免把 20,000 额度浪费在必然违反 `REQUIRED_COURSES` / `EXCLUDED_COURSES` 的无效组合上。
2. **`planning/relaxation.py` — `suggest_relaxations()`（L144–416，可选性能增强）**：
   - 核心提速已自动来自 `explain_infeasible()` 早停（37 次无效 `solve()` 试探均在毫秒级返回）；
   - 可选进一步在单步尝试（L210–235 `RELAX_CREDIT_MIN`、L277–290 `REMOVE_CANDIDATE_COURSE`）中跳过对确定性冲突无效的试探（例如 `fixed_credits > max_credits` 时，调低 `min_credits` 或移除非必选课不可能消除该冲突）。
3. **`planning/solver.py`（可选重构，L183–205、L216–233）**：
   - 将必选/排除/学分代数预判逻辑抽为模块内共享辅助函数供 `solver.py` 与 `relaxation.py` 共用，避免两处逻辑日后漂移；`solver.py` L400–410 无需改变语义。

#### 3. 关键指标评估
- **是否触及公共契约**：**否**（`backend/app/contracts/v3.py` 零改动，完全满足 `validate_result()` L496–503）。
- **是否需要改既有测试断言**：**是，仅 1 处**——`tests/planning/test_unsat.py` **L268–290** 的 `req-trunc-sync-002`（原因见第四节）。
- **性能影响**：34 门真实目录下，`solve()` 由秒级降至 **< 5 ms**；`suggest_relaxations()` 由当前约 **60 秒**降至 **< 1 秒**（消除约 74 万次无效组合检查）。

#### 4. 优缺点与风险
- **优点**：
  - 改动集中、侵入面极小，不涉及公共契约和跨组（AI/后端/前端）联调；
  - 直击本次缺陷根因，同时消除 34 门目录约 1 分钟的性能瓶颈与顶层/诊断字段错位；
  - 摘要精准指出「必选学分超上限」，消除 19,996 次无关组合噪音。
- **缺点与风险**：
  - **残余边界未全覆盖**：仅覆盖「代数显式不可行」及「固定必选/剔除排除后组合数 ≤ 20,000」的无解场景。若大目录中存在**无必选课（或少量必选课）、靠 `_enumerate_with_hard_credit_pruning()` 前瞻剪枝后组合数很少（`solve()` 穷尽无解 `truncated=False`，例如全部时间冲突），但 `explain_infeasible()` 常规循环未做同等硬学分剪枝而跑超 20,000 组**的场景，仍可能再次出现 `UNSAT → UNKNOWN` 降级。
  - **统计口径注意点**：若在 `explain_infeasible()` 常规循环中直接用学分上下限前瞻剪枝跳过超界组合，可能导致 `failed_check_counts` 丢失 `"CREDIT_BOUNDS"`（会破坏 `tests/planning/test_unsat.py` **L64** 等对学分失败项的断言）；因此若加学分剪枝，需确保对被学分剪枝淘汰的分支仍保留 `CREDIT_BOUNDS` 归因记录。

---

### 方案 B：在 `solve()` 顶层保留「已确定不可行」结论，不被 `explain_infeasible()` 截断覆盖

#### 1. 核心思路
在语义上区分两件事：① **求解是否已穷尽并证明不可行**（`solve()` 自身 `truncated == False` 且 `total_valid == 0`）；② **无解原因诊断枚举是否被截断**（`explain_infeasible()` 统计采样触顶）。只要 `solve()` 自身已穷尽且目录非 `PENDING`，顶层 `PlanResult.status` 锁定为 `"UNSAT"`、顶层 `truncated` 保持 `False`，不被 `explain_infeasible()` 的截断状态反向覆盖。

#### 2. 建议改动点（文件与精确行号）
1. **`planning/solver.py`（L379–410）**：
   - 在 L403–410 更新 `empty_result` 时，若 `context.catalog_evidence_state != "PENDING"` 且 `solve()` 自身 `truncated == False`，不再用 `infeasibility.status` / `infeasibility.truncated` 覆写顶层 `status` 与 `truncated`。
2. **契约冲突连带改动（二选一，不可绕过）**：
   - 仅改 `solver.py` L405–406 会产出 `PlanResult(status="UNSAT", truncated=False)` + `InfeasibilityExplanation(status="UNKNOWN", truncated=True)`，经 `planning/adapter.py`（L482–517）构造 `PlanningResultPayload` 时，会**直接被 `backend/app/contracts/v3.py` L498–503 `validate_result()` 抛出 `ValidationError` 拦截**（详见第三节）。
   - **子路线 B1（正式扩展公共契约）**：
     - 修改 `backend/app/contracts/v3.py`：`InfeasibilityPayload`（L421–431）新增字段（如 `diagnostic_truncated: bool = False`）或重定义 `truncated` 语义，并放宽 `PlanningResultPayload.validate_result()`（L498–503）；
     - 同步修改 `planning/contracts.py`（`InfeasibilityExplanation` L290–300）、`planning/adapter.py`（L482–487）、`ai/explain.py`（**L400–401** 当前写死 `if detail.truncated: ... 无解结论以 UNKNOWN 处理`）、`tests/test_contracts_rc3.py`（L58–75）。
   - **子路线 B2（不改契约，强行覆写诊断字段）**：
     - 在 `solver.py` L403–410 强行把 `infeasibility` 的 `status` 改为 `"UNSAT"`、`truncated` 改为 `False`，仅在 `summary` 文本中保留「诊断采样已截断」提示。

#### 3. 关键指标评估
- **是否触及公共契约**：
  - 子路线 B1：**是（RC 公共契约破坏/扩展性变更）**，需组长及后端/AI/前端全组评审确认；
  - 子路线 B2：**否**，但结构化字段 `infeasibility.truncated=False` 与文本事实矛盾。
- **是否需要改既有测试断言**：**是**——`tests/planning/test_unsat.py` **L268–290**（`req-trunc-sync-002`）必改；子路线 B1 还需同步评估 `tests/test_contracts_rc3.py`（L58–75）及 `ai/explain.py` 相关单测。
- **性能影响**：**无改善（34 门目录 `suggest_relaxations()` 仍约 1 分钟）**。每次 `total_valid == 0` 仍会在 `explain_infeasible()` 中白跑 20,000 次朴素组合检查，生产对话接口依然存在明显延迟/超时风险。

#### 4. 优缺点与风险
- **优点**：
  - 从状态机层面保证任何 `solve()` 自身已穷尽的 `UNSAT`（不仅限代数早停，也含剪枝后复杂时间冲突等）都不会被诊断层反向降级。
- **缺点与风险**：
  - **性能缺陷未修复**：约 1 分钟的放宽建议耗时原封不动存在；
  - **诊断质量未改善**：34 门场景下 `failed_check_counts` 仍被 19,996 次不含必选课的无关组合污染，无解原因可读性差；
  - **契约与跨组成本高（B1）或字段失真（B2）**：单独采用性价比低。

---

### 方案 C（补充推荐）：方案 A 代数早停 + 求解与诊断共享剪枝/统计空间（零契约变更根治版）

#### 1. 核心思路
综合方案 A 的**代数早停、性能优势、零契约变更**与方案 B 的**杜绝「求解已穷尽却被诊断截断」**目标，从根源消除 `solve()` 与 `explain_infeasible()` 两套枚举空间的撕裂：
1. **第一层（同方案 A）**：抽取共享约束预判辅助函数，在 `solve()` 与 `explain_infeasible()` 中共同执行代数确定不可行早停（`required_unsatisfiable`、`rem_max < 0`、`max_possible_credits < min_credits`），直接返回 `status="UNSAT", truncated=False, enumerated_count=0`。
2. **第二层（消除非代数场景的两套空间撕裂）**：注意 `planning/solver.py` **L319–335** 在求解阶段已经对经过 `required/excluded/hard_credit` 剪枝后的全部 `combos_to_evaluate` 逐一执行过 `check_hard_constraints()`，却在 `if not valid: continue` 时将所有失败明细丢弃，随后又在 `explain_infeasible()` 中从零重跑未剪枝的全组合枚举。改为：
   - 在 `solve()` 枚举校验循环（L319–335）中**顺手累计失败统计**（`failed_check_counts`、`course_fail_counts`、`conflict_pair_counts`；若硬性学分剪枝跳过了部分组合，按需记录剪枝归因标记），当 `total_valid == 0` 时直接基于**本次求解同一套枚举空间**生成 `InfeasibilityExplanation`（`truncated` 天然与 `solve()` 一致，无二次重跑开销）；
   - 对外部单独调用 `explain_infeasible(result, request, context)` 的公开 API 保持签名兼容：先跑第一层代数早停，未命中时再走与 `solve()` 同口径的前置剪枝枚举（`fixed_courses` + `optional_courses`，并同步 `truncated` 口径）。
3. **第三层（放宽试探轻量化）**：`suggest_relaxations()`（L180）内部重算仅需知道 `valid_candidate_count >= 1`（见 L181），可在 `solve()` 增加默认保持兼容的可选内部参数（或跳过已命中代数早停时的无效单步试探），进一步压低大图放宽耗时。

#### 2. 建议改动点（文件与精确行号）
- **`planning/solver.py`**：
  - 抽取公共约束预判函数（源自 L183–205、L216–233）；
  - L319–335 在 `not valid` 分支增量记录失败检查项、涉及课程与时间冲突对（仅内存 `Counter`，无额外规则检查开销）；
  - L379–410 在 `total_valid == 0` 时，若非 `PENDING` 目录，直接使用代数早停结果或当轮求解已收集的失败统计构造 `InfeasibilityExplanation`（避免二次 20,000 组重跑），天然保证 `PlanResult.status == infeasibility.status` 且 `PlanResult.truncated == infeasibility.truncated` 且 `PlanResult.enumerated_count == infeasibility.enumerated_count`。
- **`planning/relaxation.py`**：
  - `explain_infeasible()`（L27–130）补齐同一套代数早停与 `fixed_courses`/`optional_courses` 剪枝，供独立调用方使用；
  - `suggest_relaxations()`（L144–416）受益于毫秒级早停，并可选跳过对已知代数矛盾无效果的单步试探（L210–235、L277–290）。

#### 3. 关键指标评估
- **是否触及公共契约**：**否**（`backend/app/contracts/v3.py` 零改动；且 `PlanResult` 与 `InfeasibilityPayload` 的 `status`/`truncated`/`enumerated_count` 三项严格对齐，天然满足 `validate_result()` L496–503）。
- **是否需要改既有测试断言**：**是，仅 1 处**——`tests/planning/test_unsat.py` **L268–290** 的 `req-trunc-sync-002`（详见第四节）；同时需核对 `tests/planning/test_unsat.py` **L64**（确保在学分剪枝下 `"CREDIT_BOUNDS"` 仍被准确统计）。
- **性能影响**：最优。34 门真实目录 `solve()` 降至 **< 5 ms**，`suggest_relaxations()` 由 ~60 秒降至 **< 0.5 秒**；即使是对非代数无解的大目录，也彻底消除了 `solve()` 之后再跑一遍 20,000 次 `explain_infeasible()` 的双倍耗时。

#### 4. 优缺点与风险
- **优点**：
  - 零公共契约变更，不触动后端/AI/前端代码；
  - 同时根治「代数确定不可行」与「剪枝后非代数确定不可行」两类降级；
  - 彻底消除 `PlanResult.enumerated_count` 与 `infeasibility_detail.enumerated_count` 错位及重复枚举开销。
- **缺点与风险**：
  - 相比方案 A 改动略大（需同时触及 `solver.py` 与 `relaxation.py`），在学分前瞻剪枝跳过的分支上需要谨慎处理 `CREDIT_BOUNDS` 计数归因（例如 `tests/planning/test_unsat.py` L43–65 中 2 门课总和 7 学分且冲突：单门课被学分剪枝跳过、2 门组合因时间冲突淘汰，若 `solver` 剪枝跳过了单门课且未记录学分剪枝统计，则会漏记 `"CREDIT_BOUNDS"`——因此凡命中硬学分前瞻剪枝时需补记 `CREDIT_BOUNDS` 剪枝次数，并在回归测试中覆盖）。

---

### 方案横向对比与拍板建议

| 维度 | 方案 A（诊断早停+必选/排除剪枝） | 方案 B（顶层保护；B1改契约 / B2覆写） | 方案 C（推荐：A 早停 + 求解/诊断共享空间） |
| --- | --- | --- | --- |
| 修复「必选超上限 → UNKNOWN」 | 是 | 是 | 是 |
| 修复「剪枝后非代数无解被诊断降级」 | 部分（仍可能受硬学分剪枝差异影响） | 是 | 是 |
| 34 门目录 `suggest_relaxations()` 耗时（当前 ~60s） | **< 1s** | **无改善（仍 ~60s）** | **< 0.5s** |
| 触及 `contracts/v3.py` 公共契约 | **否** | B1 **是（RC 变更）** / B2 否（字段失真） | **否** |
| 触及 `ai/explain.py` / 前端 | **否** | B1 **是** / B2 否 | **否** |
| 改动既有测试断言 | 仅 `req-trunc-sync-002`（1 处） | `req-trunc-sync-002`（B1 另涉 RC3 契约测试） | 仅 `req-trunc-sync-002`（1 处） |
| 顶层与诊断 `enumerated_count` 一致性 | 早停场景一致；常规场景可能仍差一倍 | 错位持续存在 | **全场景严格一致** |
| 实现复杂度 | 低 | B1 高 / B2 低 | 中 |

**建议拍板结论**：
- **首选方案 C**：零公共契约变更、不跨组阻塞 RC 集成、同时根治代数与非代数两类语义降级并将 34 门放宽耗时从 ~60s 压至亚秒级；
- **备选方案 A**：若组长要求当前阶段以最小代码改动快速止血（仅改 `planning/relaxation.py`），可先落地**方案 A**，将「求解/诊断共享统计」作为后续优化项；
- **不建议单独采用方案 B**：既不解决 ~60s 性能问题，又面临公共契约冲突（B1）或字段语义失真（B2）。

---

## 三、契约影响面专项分析

### 3.1 `backend/app/contracts/v3.py` 对 `truncated` 与 `status` 的硬性要求

核对当前分支 `backend/app/contracts/v3.py`：
- `ContractModel`（**L29–30**）配置了 `ConfigDict(extra="forbid")`，**不允许任何未声明字段透传**；
- `InfeasibilityPayload`（**L421–431**）仅包含 `status: Literal["UNSAT", "UNKNOWN"]`、`truncated: bool = False`、`enumerated_count: int`、`summary: str`、`failed_check_counts`、`top_conflict_pairs`、`most_involved_courses`、`is_simulated`；
- `PlanningResultPayload.validate_result()`（**L484–516**，核心在 **L496–503**）强制执行以下 **3 条不变式**：
  1. **顶层截断禁令（L496–497）**：
     ```python
     if self.planning_status == "UNSAT" and (self.truncated or self.plan_candidates):
         raise ValueError("UNSAT requires exhaustive enumeration with no candidates")
     ```
     → 顶层为 `UNSAT` 时，`self.truncated` **必须为 `False`** 且 `plan_candidates` 为空。
  2. **顶层与诊断状态强一致（L498–500）**：
     ```python
     self.infeasibility.status != self.planning_status
     ```
     → 只要存在 `infeasibility`，其 `status` **必须严格等于** `planning_status`（不能出现顶层 `UNSAT` + 诊断 `UNKNOWN`）。
  3. **诊断截断禁令（L501–503）**：
     ```python
     (self.infeasibility.truncated and self.planning_status == "UNSAT")
     ```
     → 顶层为 `UNSAT` 时，**连 `infeasibility.truncated` 也禁止为 `True`**！

此外，契约消费端与 RC3 测试同样绑定了上述不变式：
- `tests/test_contracts_rc3.py` **L58–75**（`test_truncated_unknown_and_exhaustive_unsat_are_distinct`）显式断言：`truncated=True` 时构造 `planning_status="UNSAT"` 必须抛出 `ValidationError`；
- `ai/explain.py` **L400–401** 在渲染 `InfeasibilityPayload` 时写死：`if detail.truncated: lines.append(f"枚举在 {detail.enumerated_count} 组处截断，无解结论以 UNKNOWN 处理。")`。

### 3.2 各方案对公共契约的合规性逐条核对

| 契约条款 | 方案 A | 方案 B（不改契约直接改 `solver.py`） | 方案 B1（扩展契约） | 方案 B2（强行覆写诊断字段） | 方案 C |
| --- | --- | --- | --- | --- | --- |
| L496–497（`UNSAT` 时顶层 `truncated=False`） | **合规** | 合规 | 合规 | 合规 | **合规** |
| L499（`infeasibility.status == planning_status`） | **合规** | **违反（抛 `ValidationError`）** | 需改校验 | 形式合规（强制改写） | **合规** |
| L501（`UNSAT` 时 `infeasibility.truncated=False`） | **合规** | **违反（抛 `ValidationError`）** | 需改契约与校验 | 形式合规（但与摘要事实矛盾） | **合规** |
| `ai/explain.py` L400–401 渲染一致性 | **合规** | 冲突 | 需同步修改 | 形式合规 | **合规** |

### 3.3 如何在不破坏契约的前提下表达「结论 UNSAT 但诊断枚举被截断」？

1. **首选做法（不改契约，消除分裂前提 — 对应方案 A / C）**：
   - 在现有 `contracts/v3.py` 语义下，`truncated` 表达的是「可行性搜索未穷尽」；只要采用**方案 A（代数早停）**或**方案 C（求解与诊断共享剪枝/统计空间）**：
     - 对代数确定不可行输入，求解与诊断均在 0 组合处确定早停，**根本不存在诊断枚举截断**，直接合法输出 `planning_status="UNSAT"`、`truncated=False`、`infeasibility.status="UNSAT"`、`infeasibility.truncated=False`；
     - 对非代数确定不可行输入，方案 C 直接复用 `solve()` 穷尽阶段（≤ `max_combinations`）已遍历的全部组合失败统计，同样**不发生诊断截断**，全链路完全符合现有契约。
2. **若未来确需结构化表达「求解确定 UNSAT，但附加统计采样被截断」**：
   - 在现有契约下无法用 `infeasibility.truncated=True` 表达（会被 L501 直接拒绝），唯一不违约的临时表达仅能在 `infeasibility.summary` 文本内注明「原因分布基于采样统计」，但该做法缺乏结构化字段且易与下游理解偏差；
   - 若要以结构化字段正式表达（例如在 `InfeasibilityPayload` 新增 `diagnostic_truncated: bool = False`，放宽 `validate_result()` L501，并同步更新 `ai/explain.py` L400–401 与前端类型定义 `frontend/src/types/contracts.ts`），**明确属于 RC 公共契约变更（`backend/app/contracts/v3.py`）**，**必须由组长与全组（后端、AI、前端、规划）共同确认拍板，绝不由组员 4 单方面修改**。

---

## 四、既有测试处置建议（`req-trunc-sync-002`）

### 4.1 现状定位
`tests/planning/test_unsat.py` **L268–290**（位于 `test_truncated_zero_candidates_returns_unknown_and_passes_v3_validation`，L184–290）：
- 夹具构造：7 门课各 2.0 学分、`min_credits=2.0, max_credits=2.0, credit_bounds_is_hard=True`、`required_courses=["SIM-TR06", "SIM-TR07"]`（必选学分和 `4.0 > max_credits 2.0`），`max_combinations=10`。
- 当前断言：`res_sync.truncated is True`、`res_sync.status == "UNKNOWN"`、`res_sync.infeasibility_detail.truncated is True`、`res_sync.infeasibility_detail.status == "UNKNOWN"`，并验证 `planning_payload(res_sync, req_sync).validate_result()` 通过。
- 历史背景：该场景原意是验证「当 `solve()` 自身未截断但 `explain_infeasible()` 截断时，顶层 `truncated` 与 `status` 必须同步，避免撞 `contracts/v3.py` L496–503 报错」，只是当时顺手选用了「必选 4 学分 > 上限 2 学分」作为让 `solve()` 返回 0 组合的夹具，无意中将「确定性不可行被降级为 `UNKNOWN`」固化为断言。

### 4.2 处置建议：**拆分并改写夹具（本轮不修改，待修法落地时同步实施）**

- **不建议「原封不动保留」**：该用例输入（`4.0 > 2.0`）在数学上确定不可行，与本次修复目标直接矛盾。
- **不建议「直接删除」**：删除会丢失对「截断同步 → `UNKNOWN` 且通过 `validate_result()`」这一契约防御机制的回归覆盖。
- **推荐做法（一拆为二）**：
  1. **保留「截断同步 + `validate_result()`」测试语义，更换为真正的非代数截断夹具**：
     - 若选用**方案 A**：保留 `req-trunc-sync-002` 名称或语义，将夹具改为**不触发代数早停**但在小 `max_combinations` 下确实触发诊断截断的场景（例如无必选超上限，而是多门课存在时间冲突/复杂约束且在 `max_combinations=10` 下无法穷尽）；
     - 若选用**方案 C**：由于 `solve()` 与内部诊断共享剪枝空间，不再存在「`solve()` 穷尽但内部 `explain_infeasible()` 截断」路径；可将原测试转为验证两部分：① 外部直调 `explain_infeasible()` 在真截断场景下返回 `UNKNOWN` + `truncated=True`；② `solve()` 自身截断（如已有场景 A `req-trunc-unknown-001`）经 `planning_payload()` / `build_v3_planning_payload()` 均满足 `validate_result()`。
  2. **将原夹具（必选 `4.0 > 2.0`）拆出为独立正向回归用例**：明确断言 `status == "UNSAT"`、`truncated is False`、`infeasibility_detail.status == "UNSAT"`、`infeasibility_detail.truncated is False` 且通过 `validate_result()`。

---

## 五、回归测试清单（修法落地后应新增 / 调整）

| 序号 | 建议用例名 / 归属文件 | 测试场景与输入要点 | 核心断言要点 |
| --- | --- | --- | --- |
| 1 | `test_small_catalog_required_credits_over_cap_returns_unsat`（`tests/planning/test_unsat.py`） | 合成小目录（2/4/5 门，`VERIFIED`），必选学分和 `10.0 > max_credits 8.0` | `status == "UNSAT"`、`truncated is False`、`infeasibility_detail.status == "UNSAT"`、`infeasibility_detail.truncated is False`；`suggest_relaxations()` 非空且均通过重算验证。 |
| 2 | `test_required_credits_boundary_feasible`（`tests/planning/test_unsat.py`） | 边界对照：必选学分和 `== max_credits`（8.0 == 8.0）及 `< min_credits` 但可选课可补足（4.0 → 6.0–8.0） | 分别返回 `INSUFFICIENT_CANDIDATES`（1 候选）与 `OK`（≥2 候选），确认早停条件严格为 `>` 而非 `>=`，不误杀可行解。 |
| 3 | `test_large_catalog_required_credits_over_cap_not_downgraded_to_unknown`（`tests/planning/test_unsat.py`） | 大目录（合成 $N \ge 20$ 与真实 `uibe-2024-080910T-none@1` 34 门），`CMP330+BDT209+BDT213 = 10.0 > 8.0`，`max_combinations=20000` | `status == "UNSAT"`、`truncated is False`、`enumerated_count == 0`、`infeasibility_detail.status == "UNSAT"`、`infeasibility_detail.truncated is False`、`infeasibility_detail.enumerated_count == 0`、`CREDIT_BOUNDS` 与 `REQUIRED_COURSES` 均在 `failed_check_counts` 中。 |
| 4 | `test_large_catalog_over_cap_relaxations_non_empty_and_verified`（`tests/planning/test_unsat.py`） | 34 门真实目录必选超上限场景，经与 `planning_workflow.py` L84 一致的 `status == "UNSAT"` 门禁触发 `suggest_relaxations()` | 返回 ≥1 条经验证建议（应包含 `RELAX_CREDIT_MAX` 将上限 `8.0 → 10.0` 及 `REMOVE_REQUIRED_COURSE`），每条 `verified_valid_candidate_count >= 1`，且重算 `solve()` 确有有效候选；执行耗时远低于旧基线（如 `< 5s`）。 |
| 5 | `test_evidence_state_contrast_verified_partial_pending`（`tests/planning/test_unsat.py`） | 同一 34 门必选超上限请求，分别在 `catalog_evidence_state="VERIFIED"`、`"PARTIAL"`、`"PENDING"` 下求解 | `VERIFIED` 与 `PARTIAL` 均返回 `UNSAT` 且 `truncated is False`；**`PENDING` 必须继续返回 `UNKNOWN`**（防止早停绕过 `PENDING` 数据缺失保护）。 |
| 6 | `test_other_algebraic_unsat_large_catalog`（`tests/planning/test_unsat.py`） | 大目录下另外两类代数不可行：① 必选课与排除课/已通过课冲突（`required_unsatisfiable`）；② 全部可选课总学分 `< min_credits`（硬约束） | 均返回 `UNSAT`、`truncated is False`、`infeasibility_detail.status == "UNSAT"`，不降级为 `UNKNOWN`。 |
| 7 | `test_non_algebraic_true_truncation_remains_unknown`（`tests/planning/test_unsat.py`，衔接原 `req-trunc-unknown-001` 与拆分后的 `req-trunc-sync-002`） | 非代数显式无解（如 7 门课同时间段冲突、`min_credits=10.0`、`max_combinations=10`） | 仍返回 `status == "UNKNOWN"`、`truncated is True`、`infeasibility_detail.status == "UNKNOWN"`、`infeasibility_detail.truncated is True`，摘要包含「在已枚举的组合范围内无解」。 |
| 8 | `test_over_cap_unsat_v3_contract_and_ai_explain_consistency`（`tests/planning/test_unsat.py` 或 `tests/ai/test_explain.py`） | 34 门必选超上限结果经 `planning_payload()` + `build_v3_planning_payload()` + `ai.explain.explain_planning()` 全链路流转 | `PlanningResultPayload.validate_result()` 通过；`GroundedExplanation.planning_status == "UNSAT"`，渲染文案包含「在现有硬性条件下无解」与放宽建议段，**不包含**「数据不足，暂无法判定」，且 `verify_grounding()` 返回空问题列表。 |

---

## 六、验收标准（修法落地后怎样算修好）

修法按评审拍板方案实施后，需同时满足以下 6 项可验证标准方可结项：

1. **核心复现脚本通过**：运行 `$env:PYTHONNOUSERSITE=''; D:\anaconda3\python.exe eval/member4/probe_required_credits_over_cap.py`：
   - 用例 1–3（小目录）保持 `UNSAT`、`truncated=False`；
   - 用例 4–5（可行边界）保持 `INSUFFICIENT_CANDIDATES` / `OK`；
   - **用例 6（真实 34 门 `PARTIAL`）与对照 6b（真实 34 门 `VERIFIED`）均返回 `status="UNSAT"`、`result_truncated=False`、`infeasibility_status="UNSAT"`、`infeasibility_truncated=False`**；
   - 用例 6 经工作流 `UNSAT` 门禁触发的 `workflow_relaxation_count >= 1`（包含 `RELAX_CREDIT_MAX` 上限 `8.0 → 10.0` 等经验证建议）。
2. **性能回归达标**：34 门真实目录必选超上限场景下，单次 `solve()` 耗时 `< 0.1s`，`suggest_relaxations()` 耗时从当前约 `60s` 降至 `≤ 3s`（方案 C 目标 `< 1s`）。
3. **契约零违规**：全部新增与既有场景经 `planning_payload()` / `build_v3_planning_payload()` 均通过 `PlanningResultPayload.validate_result()`；若拍板方案 A 或 C，确认 `backend/app/contracts/v3.py` 零改动。
4. **全量自动化测试无回退**：仓库既有 `pytest` 测试（含 `tests/planning/`、`tests/test_contracts_rc3.py`、`ai/explain` 接地测试等）全部通过（仅按第四节经确认的方案调整 `req-trunc-sync-002`）。
5. **Planner 14 项评测无回退**：运行 `eval/run_planner_eval.py`（对应 `eval/planning_goldens.json` 全部 **14 项**黄金用例）保持 **14/14 PASS**。
6. **上层解释与工作流闭环恢复**：`backend/app/planning_workflow.py` 在 34 门必选超上限请求下正常产出非空 `relaxations`，`ai/explain.py` 输出「在现有硬性条件下无解」及放宽选项，不再误报「数据不足，暂无法判定」。

---

## 七、本轮边界声明

- **本轮产出**：仅新增本方案评审文档 `docs/member4/unsat-unknown-fix-proposal.md`。
- **本轮未改动范围**：未修改任何 `planning/` 生产代码，未修改 `backend/app/contracts/v3.py` 及其他公共契约，未修改 `tests/` 既有测试断言（含 `req-trunc-sync-002`），未改动 `integration/system-v1` 与 `main` 分支。
- **下一步动作**：请组长评审并在**方案 C（推荐）** / **方案 A（最小改动止血）** 之间拍板（同时确认是否维持 `contracts/v3.py` 冻结不变以及对 `req-trunc-sync-002` 的拆分处置），组员 4 将按拍板结论实施代码修改与全量回归验收。

# 核实报告：硬必选课程学分和超过硬学分上限时的求解语义（UNSAT vs UNKNOWN）

- **核实日期**：2026-12-10
- **核实范围**：组员 4 本职范围（`planning/` 求解与输出语义）；**本轮仅核实与取证，未改动任何 `planning/` 生产代码**
- **工作树基线**：分支 `feature/member4-independent-acceptance`，基线提交 `514c30000abebe29792e4b2869f767362462d8a1`
- **复现脚本**：`eval/member4/probe_required_credits_over_cap.py`

---

## 一、问题现象

在 RC `48693d83` 真实模型联调项 3 场景 B（证据见 `eval/member4/rc_item3_result.json` 第 483–510 行）中：

1. `academic_pathway` 给出阶段一三门课程：`CMP330`（4.0 学分）+ `BDT209`（4.0 学分）+ `BDT213`（2.0 学分）= **10.0 学分**。
2. 随后模型调用 `plan_semester`，在 `uibe-2024-080910T-none@1`（34 门课）下传入硬约束：
   `min_credits=6.0, max_credits=8.0, credit_bounds_is_hard=True, required_courses=["CMP330", "BDT209", "BDT213"]`。
3. 该输入在数学上确定性不可行（必选学分和 `10.0 > 8.0`），但求解器返回：
   - `status="UNKNOWN"`、`candidates=[]`、`truncated=True`
   - 无解说明：`在已枚举的组合范围内无解（共枚举 20000 个组合，已触发上限截断）；导致淘汰的硬约束检查项：REQUIRED_COURSES(19996次)、CREDIT_BOUNDS(14669次)`
   - 上层进而将整体结论渲染为「数据不足，暂无法判定」，且未给出放宽建议。

按项目语义口径（见 `docs/member4/planner-tool.md` 第 35–38 行、`docs/member4/algorithm-test-report.md` 第 56–61 行）：硬约束不可满足应返回 `UNSAT` 并可触发经验证的放宽建议；证据不足或搜索未穷尽才返回 `UNKNOWN`。

---

## 二、代码依据（只读定位）

### 1. `planning/solver.py`

- **枚举上限常量**：第 21 行定义 `MAX_ENUMERATED_COMBINATIONS: int = 20_000`；`solve()` 第 153–157 行默认 `max_combinations: int = MAX_ENUMERATED_COMBINATIONS`。
- **存在「必选学分和 vs `max_credits`」的早停分支，且本例在 `solve()` 阶段已命中**：
  - 第 186–197 行：判定 `has_hard_credit_bounds`，将 `required_set` 固定为 `fixed_courses`，计算 `fixed_credits = round(sum(credits_by_code.get(c, 0.0) for c in fixed_courses), 6)`。
  - 第 227–233 行：在 `elif has_hard_credit_bounds:` 分支中计算 `rem_max = None if hc.max_credits is None else round(hc.max_credits - fixed_credits, 6)`；当 `rem_max is not None and rem_max < 0` 时（本例 `8.0 - 10.0 = -2.0 < 0`），直接标记 `size_completion = {size: True for size in size_completion}`，跳过全部枚举。
  - 因此在 `solve()` 枚举阶段结束时（第 316、376 行）：`combos_to_evaluate == []`、`enumerated_count == 0`、`truncated == False`、`total_valid == 0`。
- **为何最终仍返回 `UNKNOWN`（状态被反向覆盖）**：
  - 第 379–410 行：当 `total_valid == 0` 时，`solve()` 先构造 `empty_result`（第 382–399 行，此时 `status="UNSAT"`、`truncated=False`、`enumerated_count=0`），随即在第 400–402 行无条件调用 `explain_infeasible(empty_result, request, context, max_combinations=max_combinations)`。
  - 第 403–410 行用 `explain_infeasible` 的输出覆盖 `PlanResult` 的 `status` 与 `truncated`：
    - 第 405 行：`"status": "UNKNOWN" if infeasibility.status == "UNKNOWN" else "UNSAT"`
    - 第 406 行：`"truncated": infeasibility.truncated`
  - （同时顶层 `enumerated_count` 仍保持 `0`，而 `infeasibility_detail.enumerated_count` 变为 `20000`，形成顶层 `enumerated_count=0` 但 `truncated=True` 的字段错位。）

### 2. `planning/relaxation.py`（根因所在）

- **`explain_infeasible()` 的 `UNKNOWN` / `UNSAT` 判定路径**（第 27–130 行）：
  - 第 36–46 行：`context.catalog_evidence_state == "PENDING" and len(result.candidates) == 0` → 直接返回 `status="UNKNOWN"`（目录未核实缺数据语义；注意不拦截 `PARTIAL`）。
  - 第 48–61 行：`not validation.is_valid` → 返回 `status="UNSAT"`。
  - **第 70–98 行（截断根因）**：`explain_infeasible()` **完全未复用** `solve()` 的 `fixed_courses` / `excluded_courses` / `rem_max < 0` 前置剪枝与早停，而是对全部 `sorted_courses` 做朴素全组合枚举：`for size in range(1, len(sorted_courses) + 1): for combo_tuple in itertools.combinations(sorted_courses, size):`。
  - 第 74–80 行：当 `enumerated >= max_combinations`（20,000）时置 `truncated = True` 并 `break`。在 34 门课的真实目录下，仅 `size=1..4` 就有 $C(34,1)+C(34,2)+C(34,3)+C(34,4)=52,955 > 20,000$，因此必然在 20,000 组处截断；且前 20,000 组中高达 19,996 组根本未同时包含 3 门必选课，徒劳消耗截断额度。
  - 第 121–125 行：以 `status="UNKNOWN" if truncated else "UNSAT"` 返回 `UNKNOWN`，随后被 `solver.py` 第 405–406 行回写至顶层 `PlanResult`。
- **`suggest_relaxations()` 与放宽门禁**：
  - `planning/relaxation.py` 第 144–416 行的 `suggest_relaxations()` 本身不检查 `PlanResult.status`，内置了 `RELAX_CREDIT_MAX`（第 237–258 行）、`REMOVE_REQUIRED_COURSE`（第 260–275 行）、`REMOVE_CANDIDATE_COURSE`（第 277–290 行）等单步/两步放宽并通过重新 `solve()` 验证。
  - 真正执行「`UNSAT` 给放宽建议、`UNKNOWN` 不给放宽建议」门禁的是工作流层 `backend/app/planning_workflow.py` 第 84 行：
    `relaxations = suggest_relaxations(request, catalog) if result.status == "UNSAT" and diff is None else []`。
  - 另核实：当前工作树中不存在名为 `test_unknown_unsat_semantics.py` 的文件；相近测试位于 `tests/planning/test_unsat.py`、`tests/planning/test_unknown_schedule.py`。其中 `tests/planning/test_unsat.py` 第 268–290 行（`req-trunc-sync-002`，源自提交 `c08a503b`）当时为满足 `backend/app/contracts/v3.py` 第 496–503 行 `PlanningResultPayload.validate_result()`（要求 `UNSAT` 不得伴随 `truncated=True`），显式断言了「`solve()` 剪枝后 0 组合未截断，但 `explain_infeasible` 截断 → `solve()` 同步 `truncated=True` 且返回 `UNKNOWN`」，客观上将该降级行为固化进了回归测试。

### 3. `planning/hard_rules.py`、`planning/contracts.py` 与 `planning/validators.py`

- `planning/contracts.py` 第 93–112 行：`HardConstraints` 定义了 `min_credits`、`max_credits`、`credit_bounds_is_hard`、`required_courses`、`excluded_courses`；其 `validate_credit_bounds`（第 103–112 行）仅校验 `min_credits <= max_credits`。
- `planning/validators.py` 第 223–262 行：仅校验 `required_courses` 与 `excluded_courses` 无交集且必选课在目录中存在，未检查必选学分和是否超过 `max_credits`。
- `planning/hard_rules.py`：仅针对**单个候选组合**分别检查 `CREDIT_BOUNDS`（`_check_hard_credit_bounds`，第 591–649 行，由第 696–698 行调用）和 `REQUIRED_COURSES`（第 702–716 行），**没有单独一条请求级「必选课学分和超上限」规则**；该不可行性仅在 `solver.py` 第 231–233 行以 `rem_max < 0` 剪枝体现，却未同步给 `explain_infeasible()`。

---

## 三、6 个用例（含 VERIFIED 对照）实测结果

执行命令（`D:\anaconda3\python.exe`，前缀 `$env:PYTHONNOUSERSITE=''`）：

```powershell
$env:PYTHONNOUSERSITE=''; D:\anaconda3\python.exe eval/member4/probe_required_credits_over_cap.py
```

### 实测汇总表

| 用例 | 目录规模 / 状态 | 必选课及学分和 | 硬上下限 | `status` | 返回候选数 | `result.truncated` | `solve` 枚举数 | `explain` 枚举数 | 工作流放宽建议数（`UNSAT` 门禁） |
| --- | --- | --- | --- | --- | ---: | :---: | ---: | ---: | ---: |
| 用例 1 | 合成 5 门 / `VERIFIED` | 3 门共 `10.0`（`CMP330+BDT209+BDT213`） | `[6, 8]` | **`UNSAT`** | 0 | `False` | 0 | 31 | **7** |
| 用例 2 | 合成 4 门 / `VERIFIED` | 2 门共 `10.0`（`REQ01+REQ02`） | `[6, 8]` | **`UNSAT`** | 0 | `False` | 0 | 15 | **5** |
| 用例 3 | 合成 2 门 / `VERIFIED` | 1 门共 `10.0`（`BIG10`） | `[6, 8]` | **`UNSAT`** | 0 | `False` | 0 | 3 | **3** |
| 用例 4 | 合成 5 门 / `VERIFIED` | 2 门共 `8.0`（`== max` 边界） | `[6, 8]` | **`INSUFFICIENT_CANDIDATES`** | 1 | `False` | 1 | - | 0（可行） |
| 用例 5 | 合成 5 门 / `VERIFIED` | 1 门共 `4.0`（`< min` 可补足） | `[6, 8]` | **`OK`** | 2（有效 7） | `False` | 7 | - | 0（可行） |
| 用例 6 | 真实 `uibe-2024-080910T-none@1` 34 门 / `PARTIAL` | 3 门共 `10.0`（`CMP330+BDT209+BDT213`） | `[6, 8]` | **`UNKNOWN`** | 0 | **`True`** | **0** | **20000** | **0（被 `UNKNOWN` 阻断）** |
| 对照 6b | 同上 34 门改为 `VERIFIED` | 3 门共 `10.0`（`CMP330+BDT209+BDT213`） | `[6, 8]` | **`UNKNOWN`** | 0 | **`True`** | **0** | **20000** | **0（被 `UNKNOWN` 阻断）** |

### 关键实测佐证

1. **小目录（用例 1–3）全部返回 `UNSAT`**：证明核心求解与小规模判定并不缺失 `UNSAT` 语义；且工作流门禁放行后均稳定产出 `RELAX_CREDIT_MAX`（上限 `8.0 → 10.0`）及取消/移除必选课等经重新求解验证的放宽建议。
2. **真实目录（用例 6）逐项精确复刻线上现象**：
   - `infeasibility_failed_checks` 为 `{"CREDIT_BOUNDS": 14669, "REQUIRED_COURSES": 19996}`，与 `eval/member4/rc_item3_result.json` 第 509 行完全一致（一字不差）。
   - 若绕过 `status == "UNSAT"` 门禁直接调用 `suggest_relaxations()`，用例 6 实际可产生 **7 条**经验证单步放宽建议（含「上限 `8.0 → 10.0`」产出 1 个候选、「暂不修 `CMP330`/`BDT209`/`BDT213`」产出 1–17 个候选）。
   - 同时暴露了额外性能副作用：直接调用 `suggest_relaxations()` 耗时约 **1 分钟**，因为移除其余 31 门非必选课后仍满足 `10.0 > 8.0`，每一次试探都在 `explain_infeasible()` 中白跑 20,000 次朴素组合检查（累计约 62 万次检查）。
3. **`VERIFIED` 对照（对照 6b）排除 `PARTIAL` 干扰**：把真实目录 `catalog_evidence_state` 从 `PARTIAL` 改为 `VERIFIED` 后，输出与用例 6 完全相同（仍为 `UNKNOWN`、`truncated=True`、`20000` 组截断），确凿证明降级唯一诱因是 `explain_infeasible()` 缺少早停剪枝导致的规模截断，与目录 `PARTIAL` 无关。

---

## 四、定性结论与归属划分

### 1. 定性结论

- **确认为真实缺陷**。
- **缺陷类别**：**「无解诊断阶段（`explain_infeasible`）缺失与 `solve()` 一致的可行性预判/早停剪枝，导致大规模目录下确定性不可行输入发生语义降级（`UNSAT` → `UNKNOWN`）」**（并非小目录也错的「全盘语义判定缺失」，也不是合理的「预期行为」）。
- **触发条件**：
  - `credit_bounds_is_hard=True` 且 `max_credits is not None` 且 $\sum_{c \in \text{required}} \text{credits}(c) > \text{max\_credits}$；
  - 请求通过 `validate_plan_input`，目录非 `PENDING`；
  - 过滤后待选课程数 $N$ 满足 $2^N - 1 > \text{max\_combinations}$（默认 20,000 时即 $N \ge 15$，所有真实培养方案目录均必然命中）。
  - 注：同类代数确定无解（如必选课已被已修剔除导致 `required_unsatisfiable`，或全部可选课程总学分 `< min_credits`）在 $N \ge 15$ 时也会经同一代码路径被降级为 `UNKNOWN`。
- **预期行为 vs 实际行为**：
  - **预期**：`PlanResult.status == "UNSAT"`、`truncated == False`、`infeasibility_detail.status == "UNSAT"`、`infeasibility_detail.truncated == False`，摘要明确给出必选学分和超过硬性上限的确定性冲突，且 `planning_workflow` 正常调用 `suggest_relaxations()` 输出经验证的放宽建议。
  - **实际**：`status == "UNKNOWN"`、`truncated == True`（顶层 `enumerated_count=0` 与 `infeasibility_detail.enumerated_count=20000` 错位），失败统计被 19,996 次不含必选课的无关组合噪音淹没，工作流层跳过 `suggest_relaxations()` 返回空列表。
- **影响面**：
  1. **误导用户与上层渲染**：`ai/explain.py` 第 70 行将 `UNKNOWN` 渲染为「数据不足，暂无法判定」，`frontend/src/domain.ts` 第 35 行渲染为「数据不足，待核实」；在 RC 实测（`rc_item3_result.json` 第 509 行）中，模型据此向用户解释「不等于证明该组合在现实中不存在」，将数学上确定不可行的约束误报为数据/搜索范围不足。
  2. **阻断放宽建议闭环**：`backend/app/planning_workflow.py` 第 84 行仅在 `UNSAT` 时生成放宽建议，导致用户无法获得求解器已具备能力产出的结构化放宽选项。
  3. **性能放大**：在 `suggest_relaxations()` 等重算路径上引发大量无效的 20,000 组朴素枚举。

### 2. 责任归属划分（严格区分两件事）

| 问题 | 具体表现 | 归属 |
| --- | --- | --- |
| **问题 1：跨轮参数编排过约束** | 模型承接 `academic_pathway` 阶段一（3 门课共 10 学分）与用户「6–8 学分」诉求时，未先做学分核算或拆分/降为软偏好，直接将 3 门课全部塞进硬 `required_courses` 并叠加 `max_credits=8.0` | **组员 1 范围**（Agent 提示词/多轮工具编排） |
| **问题 2：确定性不可行输入被求解器降级为 `UNKNOWN`** | 面对「必选学分和 `10.0 >` 硬上限 `8.0`」这一数学确定不可行输入，在真实目录（34 门课）下返回 `UNKNOWN`（截断）而非 `UNSAT`，阻断放宽建议并导致上层误报「数据不足」 | **组员 4 范围**（`planning/relaxation.py` 与 `planning/solver.py` 求解及无解诊断语义） |

两件事相互独立：即使组员 1 修复了跨轮编排，只要用户未来亲自提出类似硬约束（例如「必选这 3 门课，但这学期最多修 8 学分」），求解器依然会在真实目录下错误返回 `UNKNOWN`。

---

## 五、建议修法（本轮未改生产代码，供下轮排期实施）

1. **在 `planning/relaxation.py` 的 `explain_infeasible()` 中补齐与 `solve()` 一致的代数可行性早停**（位于 `PENDING` 拦截与 `validate_plan_input` 校验之后、朴素组合枚举循环之前）：
   - 计算与 `solver.py` 第 184–205 行一致的 `fixed_courses`、`fixed_credits`、`optional_courses` 与 `has_hard_credit_bounds`；
   - 若 `has_hard_credit_bounds` 且 `hc.max_credits is not None` 且 `fixed_credits > hc.max_credits`：直接返回 `InfeasibilityExplanation(status="UNSAT", truncated=False, enumerated_count=0, ...)`，`failed_check_counts={"CREDIT_BOUNDS": 1, "REQUIRED_COURSES": 1}`，`most_involved_courses=fixed_courses`，并在 `summary` 中明确说明必选课程学分总和超出硬性学分上限；
   - 同理补齐另外两类代数确定无解早停：`required_unsatisfiable`（必选课因已修被剔除或不在可选池）以及 `has_hard_credit_bounds` 且 `hc.min_credits is not None` 且 `fixed_credits + sum(optional_credits) < hc.min_credits`，均直接返回 `status="UNSAT", truncated=False`。
2. **优化 `explain_infeasible()` 常规枚举路径**：对于未命中代数早停、仍需遍历组合统计失败原因的场景，同样固定 `fixed_courses` 并预先排除 `excluded_courses`（仅对 `optional_courses` 展开枚举），避免将 20,000 截断预算浪费在必然违反 `REQUIRED_COURSES` 的无关组合上。
3. **对齐 `planning/solver.py` 统计口径**：当 `explain_infeasible()` 走代数早停返回 `UNSAT` + `truncated=False` 时，顶层 `PlanResult` 自动保持 `status="UNSAT"`、`truncated=False`，完全满足 `backend/app/contracts/v3.py` 第 496–503 行 `PlanningResultPayload.validate_result()`；若常规诊断仍发生截断，同步确保 `PlanResult.enumerated_count` 与 `infeasibility_detail.enumerated_count` 口径清晰无矛盾。
4. **同步调整并补充回归测试**：
   - 审视 `tests/planning/test_unsat.py` 第 268–290 行的 `req-trunc-sync-002`：该测试目前恰好使用「必选 4 学分 > 上限 2 学分」验证截断同步；修复后该输入应断言 `UNSAT` + `truncated=False`，原「截断同步 → `UNKNOWN`」断言应改为构造**非代数显式无解**（例如多门候选课存在复杂时间冲突/组合级约束，在 `max_combinations=10` 内确实无法穷尽判定）的用例。
   - 新增专项回归测试：在大规模目录（如 $N \ge 20$ 或真实 `uibe-2024-080910T-none@1`）下输入必选学分和 `> max_credits`，断言 `status == "UNSAT"`、`truncated is False`、`PlanningResultPayload.validate_result()` 通过，且 `suggest_relaxations()` 返回经验证的放宽建议。

# 组员 4 算法测试报告、无解解释样例与情景模拟差异

> 核验基线：统一分支 `origin/integration/system-v1`（`3c920940965fc42fed69bd7385812d800dcc28d6`）与工具交付分支 `feature/member4-agent-planner-support`（`1e64a6b3cb9c60c5ef8888a56106294f4216de99`）。本文档汇总硬约束、软偏好、UNKNOWN/UNSAT 语义、4 类无解/失败解释样例及情景模拟差异，不改动已冻结的求解器代码。

---

## 一、测试基线与总览

| 验证项 | 范围与说明 | 实测结果 | 证据出处 |
| --- | --- | --- | --- |
| Planner 单元测试套件 | `tests/planning/`（11 个专项测试文件，覆盖 D1–D6、适配层与四项软评分） | **86 / 86 PASS** | `docs/member4/acceptance.md` |
| 独立规划金标准 | `eval/planning_goldens.json`（手推 14 例，覆盖正常 A/B、候选不足、时间冲突/先修无解、UNKNOWN、硬学分、情景模拟、跨方案拒绝、中性分公平性、重修/在修、两步放宽） | **14 / 14 PASS** | `eval/member4/solver_eval.csv` |
| 组员 3 Runtime 全量回归 | Python 3.13.4 + 锁定依赖，含原生工具调用、模拟/UNKNOWN 正式确认门禁、MemoryGuard 与真实目录 | **543 / 543 PASS** | `docs/member4/acceptance.md` |
| 确定性工程探针 | 合成目录 6 阶段记忆生命周期 + 真实 2024 级数科目录（`uibe-2024-080910T-none@1`，34 课/0 排课） | **全部断言通过** | `eval/member4/planner_probe.py` / `planner_probe.json` |

---

## 二、硬约束正确性验证矩阵

所有硬约束均在 `planning/hard_rules.py` 与 `planning/validators.py` 中以纯函数实现，严格遵循三态判定（`PASS` / `FAIL` / `UNKNOWN`），**绝不把含 `FAIL` 的组合混入有效候选，也不把缺失证据的数据默认标为 `PASS`**。

| 硬约束项 | 检查代码 | 验证场景与关键边界 | 预期与实测行为 | 覆盖测试 / 金标准 |
| --- | --- | --- | --- | --- |
| 方案归属隔离 | `CURRICULUM_MISMATCH` / `CROSS_CURRICULUM` / `COURSE_NOT_IN_CURRICULUM` | 请求与上下文五字段键不一致；混入跨方案课程/先修/教学班/已修记录；待选含他方案课程 | 整次请求判 `INVALID`，返回 `candidates=[]` 并在错误中标明课程代码与 `curriculum_id` | `test_plan_input.py`、`test_curriculum_isolation.py`、`EVAL-08` |
| 课程存在性 | `COURSE_EXISTS` | 目录 `VERIFIED` 且课程已核实 → `PASS`；目录 `PENDING`/`PARTIAL` 或课程未核实 → `UNKNOWN`；课程不在目录 → `FAIL` | 严格区分目录未核实与课程不存在，不虚构存在性 | `test_hard_constraints.py`、`EVAL-09` |
| 已修排除与重修归并 | `ALREADY_COMPLETED` | 已核实/已确认 `PASSED` 自动剔除；同课号多条记录（先 `FAILED` 后 `PASSED`）按优先级归并；`FAILED` 允许重修；`IN_PROGRESS` 与未确认 `USER_DECLARED` 不误剔除 | 避免后条覆盖前条，避免把未确认自报当正式通过 | `test_plan_input.py`、`test_hard_constraints.py`、`test_contracts_rc3.py`、`EVAL-12`、`EVAL-13` |
| 先修满足 | `PREREQUISITE_MET` | 缺已通过先修 → `FAIL`；`FAILED` 不满足先修 → `FAIL`；`IN_PROGRESS` / 未确认 `USER_DECLARED` / 缺规则 / 规则未核实 → `UNKNOWN`；已核实空数组 `required_courses=[]` → `PASS` | 严格区分“原文明确无先修”与“未提及/未核实” | `test_hard_constraints.py`、`test_contracts_rc3.py`、`EVAL-02`、`EVAL-04`、`EVAL-12`、`EVAL-13` |
| 时间冲突与多教学班 | `TIME_CONFLICT` | 多教学班回溯寻无冲突组合；重叠时段 → `FAIL` 并输出周几节次；缺已核实教学班时段 → `UNKNOWN` | 绝不补全默认上课时间；不输出假“无冲突课表” | `test_hard_constraints.py`、`test_unknown_schedule.py`、`EVAL-01`、`EVAL-03` |
| 硬学分上下限与固定学分 | `CREDIT_BOUNDS` | `credit_bounds_is_hard=True` 时支持区间 `[min, max]`、硬上限（`max_credits`）与固定学分（`min_credits == max_credits`），并在枚举阶段按剩余最大可提供学分前瞻剪枝 | 超范围组合不计入枚举配额；证据等级固定 `USER_DECLARED`；`min > max` 结构校验拒绝 | `test_candidate_enumeration.py`、`EVAL-06`、`planner_probe.py` |
| 必选/排除课程 | `REQUIRED_COURSES` / `EXCLUDED_COURSES` | 必选与排除存在交集、必选不在目录或已被剔除时前置报错；合法时枚举前先剥离排除课、固定必选底座再枚举 | 避免大候选池下浪费 20,000 组合配额 | `test_plan_input.py`、`test_candidate_enumeration.py`、`EVAL-14` |
| 硬时间约束（硬避早八 / 必须保证周五全天没课） | *未实现（已显式申报缺口）* | 当前 `HardConstraints` 尚未提供硬时间窗口字段，Phase 2 官方目录亦无真实教学班时段 | 按红线在 `docs/member4/planner-tool.md` 明确报告接口与算法缺口，**禁止用软偏好评分冒充硬约束** | `docs/member4/planner-tool.md` |

---

## 三、软偏好评分正确性验证矩阵

软偏好仅用于对通过硬约束筛选的有效候选进行可解释打分与排序（`planning/score.py`），**不淘汰任何硬约束合法候选**。四项等权（每项权重 `1.0`），仅对本轮启用的评分项做归一化（0–100 分）。

| 软偏好项 | 评分键 | 计分公式与证据规则 | 缺证据处理（公平性防反超） | 验证结果 |
| --- | --- | --- | --- | --- |
| 目标学分 | `TARGET_CREDITS` | `max(0, 100 - abs(total_credits - target_credits) * 15)`；未设目标学分时不计入分母 | 目录学分必备，无未知态 | 精确匹配 100 分，差 1 学分 85 分；`test_soft_preferences.py`、`EVAL-01`、`EVAL-10`、`EVAL-11` |
| 避免早八 | `AVOID_EARLY_MORNING` | 第 1–2 节每占 1 节扣 25 分，最低 0 分 | 仅当启用且候选缺已核实排课时按 **50 分中性分**计入并写入 `unknown_items` | 未启用时不污染总分（`EVAL-11`）；启用时缺排课候选不会反超无早八方案，同分时按未知项少优先（`EVAL-10`） |
| 周五下午空闲 | `FREE_FRIDAY_AFTERNOON` | 周五第 5–10 节每占 1 节扣 25 分，最低 0 分 | 同上，缺已核实排课计 **50 分中性分**并写入 `unknown_items` | 真实 2024 级数科目录（0 排课）实测两项时间均稳定输出中性分 50（`planner_probe.json`） |
| 课程类别偏好 | `PREFERRED_COURSE_GROUPS` | 按候选中已核验且 `course_group` 命中偏好列表的课程占比 × 100；**空候选跳过该项与权重** | 候选存在未核验/缺失类别条目时整项按 **50 分中性分**计入 | 合成目录 `SYN-B`（通识）100 vs `SYN-A`（基础）0；真实目录指定“专业课程”后 `AIT202`/`AIT203` 得 100（`test_soft_preferences.py`、`acceptance.md`） |

**候选排序与模拟标注规则**：
- 排序键：`(总分降序, 软评分未知项数升序, 总学分降序, 课程代码字典序)`；A/B 两方案强制课程组合不同，不足 2 个有效组合时诚实返回 `INSUFFICIENT_CANDIDATES`。
- 模拟标记：凡基于模拟排课或模拟课程类别计分，`based_on_simulated_schedule=True` 且 `summary` 显式标注模拟来源，防止被误读为正式排课证据。

---

## 四、UNKNOWN 与 UNSAT 语义及四类无解/失败解释样例

### 4.1 四类失败/无解状态语义对照

| 状态 | 触发条件 | `truncated` | `infeasibility_detail.status` | 是否可调用 `suggest_relaxations` | 是否允许正式确认 |
| --- | --- | --- | --- | --- | --- |
| `INVALID` | 方案键不完整/不一致、跨方案引用、待选不在目录、过滤后为空、必选/排除非法冲突 | `False` | `None`（原因在 `errors`） | 否（需先修正输入） | 禁止 |
| `UNKNOWN`（资料不足） | 课程目录处于 `PENDING` 且无有效候选 | `False` | `UNKNOWN` | 否（缺官方依据，不得编造放宽） | 禁止 |
| `UNSAT`（真正无解） | 已完整穷尽搜索空间，全部组合均违反已核实硬约束 | `False` | `UNSAT` | **是**（仅放宽用户侧约束，每条经重新 `solve()` 验证） | 禁止 |
| `UNKNOWN`（枚举截断） | 达到 `max_combinations` 上限（默认 20,000）且已枚举范围内未找到有效候选 | `True` | `UNKNOWN` | 谨慎（需说明仅代表已枚举范围，未穷尽） | 禁止 |

> 注：即使 `PlanResult.status == "OK"`，只要候选内部存在必要规则 `UNKNOWN`（如真实目录无教学班导致 `TIME_CONFLICT=UNKNOWN`）或 `is_simulated=True`，该候选也仅可作为草稿呈现，由组员 3 业务安全层阻止正式确认。

### 4.2 样例 1：时间冲突叠加硬学分下限导致的穷尽无解（`UNSAT` + 单步放宽）

- **场景来源**：`eval/planning_goldens.json` → `EVAL-03`（`sim-cs-2024`）
- **输入摘要**：待选 `["SIM-CS201"(4学分, 周一3-4节), "SIM-CS203"(3学分, 周一4-5节)]`，硬约束 `min_credits=7.0, max_credits=10.0, credit_bounds_is_hard=True`。
- **核心输出结构**：

```json
{
  "status": "UNSAT",
  "truncated": false,
  "valid_candidate_count": 0,
  "candidates": [],
  "infeasibility_detail": {
    "status": "UNSAT",
    "truncated": false,
    "enumerated_count": 3,
    "summary": "在全部 3 个候选组合中无解；导致淘汰的硬约束检查项：CREDIT_BOUNDS(2次)、TIME_CONFLICT(1次)；高频冲突：SIM-CS201 与 SIM-CS203 已核实上课时间重叠（出现 1 次）；卷入失败最多的课程：SIM-CS201, SIM-CS203。",
    "failed_check_counts": {"CREDIT_BOUNDS": 2, "TIME_CONFLICT": 1},
    "top_conflict_pairs": ["SIM-CS201 与 SIM-CS203 已核实上课时间重叠（出现 1 次）"],
    "most_involved_courses": ["SIM-CS201", "SIM-CS203"]
  }
}
```

- **经验证的放宽建议（`suggest_relaxations`）**：仅调整用户自声明的硬学分下限（绝不破坏校方 `TIME_CONFLICT` 规则），例如 `RELAX_CREDIT_MIN` 将 `min_credits` 从 `7.0` 放宽至 `4.0`，并附重新求解验证结果 `verified_valid_candidate_count >= 1`。

### 4.3 样例 2：多门必选课同时缺先修导致的穷尽无解（`UNSAT` + 两步放宽）

- **场景来源**：`eval/planning_goldens.json` → `EVAL-14`（`sim-two-2024`）
- **输入摘要**：待选 `["SIM-T101"(无先修), "SIM-T201"(缺先修 SIM-T000), "SIM-T202"(缺先修 SIM-T000)]`，硬约束 `required_courses=["SIM-T201", "SIM-T202"]`。
- **核心输出与放宽结果**：
  - 初始 `solve()` 返回 `status="UNSAT"`，`failed_check_counts` 指向 `PREREQUISITE_MET` / `REQUIRED_COURSES`。
  - 单步放宽仅移除其中一门必选课时，另一门仍缺先修，重新求解仍无解，因此单步建议为空。
  - 自动触发两步放宽试探（上限 `MAX_TWO_STEP_RELAXATION_TRIALS=30`），输出经重新求解验证的两步建议：

```json
{
  "suggestion_id": "two-step-drop-req-SIM-T201-SIM-T202",
  "step_count": 2,
  "action_type": "REMOVE_TWO_CANDIDATE_COURSES",
  "description": "本学期暂不修必选课程 SIM-T201 与 SIM-T202（取消两门必选限制）（验证后可产生 1 个有效候选）",
  "removed_courses_count": 2,
  "target_courses": ["SIM-T201", "SIM-T202"],
  "verified_valid_candidate_count": 1
}
```

### 4.4 样例 3：资料不足或搜索截断导致的无法断言无解（`UNKNOWN`）

两类场景严格禁止误判为 `UNSAT`（并受 `contracts-v3` `PlanningResultPayload` 契约强校验保护）：

1. **目录资料未核实（`catalog_evidence_state="PENDING"`）**：
   - `explain_infeasible()` 直接返回 `status="UNKNOWN"`，`summary="培养方案课程目录处于 PENDING（未核实）状态，缺少判定依据，暂无法下无解结论。"`，避免对未核实方案下“无解”断语。
2. **组合数超过预算触发截断（`truncated=True` 且 `valid_candidate_count=0`）**：
   - `explain_infeasible()` 依据 `status="UNKNOWN" if truncated else "UNSAT"` 返回：

```json
{
  "status": "UNKNOWN",
  "truncated": true,
  "enumerated_count": 20000,
  "infeasibility_detail": {
    "status": "UNKNOWN",
    "truncated": true,
    "enumerated_count": 20000,
    "summary": "在已枚举的组合范围内无解（共枚举 20000 个组合，已触发上限截断）；..."
  }
}
```

### 4.5 样例 4：跨方案课程引用导致的非法输入拒绝（`INVALID`）

- **场景来源**：`eval/planning_goldens.json` → `EVAL-08`（`sim-cs-2024` 请求中混入 2025 级课程 `SIM-DS301`）
- **核心输出结构**：

```json
{
  "status": "INVALID",
  "valid_candidate_count": 0,
  "candidates": [],
  "errors": [
    {
      "rule_id": "val-course-not-in-curriculum-SIM-DS301",
      "code": "COURSE_NOT_IN_CURRICULUM",
      "status": "FAIL",
      "message": "待选课程 SIM-DS301 不在当前培养方案（curriculum_id=sim-cs-2024）的课程目录中，禁止跨方案替换或忽略，已拒绝请求。",
      "course_codes": ["SIM-DS301"],
      "evidence_level": "COMPUTED",
      "curriculum_id": "sim-cs-2024"
    }
  ]
}
```

---

## 五、情景模拟与结果差异验证（只读隔离）

`planning.scenario.simulate_scenario(request, context, change)` 在**深拷贝副本**上执行假设改动（支持 `REMOVE_CANDIDATE`、`ADD_CANDIDATE`、`UPDATE_TARGET_CREDITS`、`TOGGLE_PREFERENCE`），返回 `ScenarioResult`，强制 `label="SCENARIO"`、`persisted=False`，绝不修改原始请求、上下文或持久化方案看板。

### 5.1 典型情景差异样例（`EVAL-07`：假设暂未修读先修课 `SIM-CS101`）

| 对比维度 | 基准方案（`baseline_result`） | 模拟方案（`simulated_result`） | 差异输出（`ScenarioDiff`） |
| --- | --- | --- | --- |
| 求解状态 | `OK` | `UNSAT`（`solver_mode="SCENARIO"`） | `求解状态由 OK 变为 UNSAT` |
| 首选课程组合 | `["SIM-CS201", "SIM-CS202"]` | `[]` | `removed_courses: ["SIM-CS201", "SIM-CS202"]`，`added_courses: []` |
| 总学分 | `7.0` | `0.0` | `credit_delta: -7.0` |
| 硬约束连锁变化 | `SIM-CS201` / `SIM-CS202` 先修均 `PASS` | 两门课 `PREREQUISITE_MET` 均变为 `FAIL` | 明确记录“因去掉先修课 `SIM-CS101`，课程 `SIM-CS201`/`SIM-CS202` 的先修检查由 `PASS` 变为 `FAIL`” |
| 持久化与隔离 | 原方案不变 | `label="SCENARIO"`、`persisted=False` | 原始 `request`/`context` 字节级未改动；经 `planning_payload()` 封装后 `is_simulated=True`，禁止正式确认 |

### 5.2 软偏好/目标学分情景切换差异

当假设改动为 `UPDATE_TARGET_CREDITS` 或 `TOGGLE_PREFERENCE`（如切换避早八/周五空闲）时，`ScenarioDiff` 同步输出 `added_courses`、`removed_courses`、`credit_delta` 与 `score_delta`（保留两位小数），并生成中文 `summary` 供 Agent 直接解释“如果这样调整会带来什么变化”。

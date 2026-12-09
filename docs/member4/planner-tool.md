# Planner 工具调用说明

## 调用边界

`planning.solver.solve(request: PlanRequest, context: CurriculumContext, max_combinations: int = 20_000) -> PlanResult` 是确定性枚举入口，也从 `planning` 导出。输入不发生原地修改。让 Agent 在用户请求选课、调整计划或比较情景时调用适当工具。一般概念与学习方法问题可直接回答。服务器负责验证课程代码、获取本人会话的数据、构造下列类型并限定枚举预算。模型可提供本轮业务参数，学生身份、方案版本、规则与证据由服务端提供。

| 字段 | 类型与含义 |
| --- | --- |
| `request_id`, `student_id` | 非空字符串，由服务端绑定并用来校验结果归属。 |
| `request.curriculum`, `context.curriculum` | 两个完全相同的 `CurriculumKey`，含 `cohort`、`major_code`、`program_track`、`curriculum_id`、`curriculum_version`。 |
| `candidate_courses` | `list[str]`，来自当前目录的待选课程代码。多个相同代码自动去重，跨方案数据整体拒绝。必选课必须存在于目录，并要进入可枚举池才可能满足。 |
| `completed_courses` | `list[CompletedCourse]`，包含课程代码、来源、确认状态和实际修读状态。使用同学生、同完整方案键记录。 |
| `hard_constraints` | `HardConstraints`。可选的非负 `min_credits` 与 `max_credits`，下限应不大于上限，两端含端点。`credit_bounds_is_hard=True` 才启用学分硬过滤。约束还包括 `required_courses`、`excluded_courses` 两个字符串列表，禁止交集。 |
| `soft_preferences` | `SoftPreferences`。可选的非负 `target_credits: float`、`avoid_early_morning: bool`、`prefer_free_friday: bool`、`preferred_course_groups: list[str]`。后两类时间与课程组按证据评分，软目标不淘汰候选。 |
| `is_simulated`, `scenario_note` | 请求模拟标志默认真，备注为可空字符串。结合目录来源设置模拟标志。情景调用 `simulate_scenario(request, context, change)` 获得基线、模拟结果和差异，情景结果只读。 |
| `max_combinations` | 服务端传入的正整数预算，默认 20,000。 |

例如，“尽量 18 学分，不能超过 20”投影为 `soft_preferences.target_credits=18`，并设 `hard_constraints.max_credits=20` 和硬标志；“必须正好 18”使用上下限 18。局部调整须保留用户未撤销的当前条件，自相矛盾的区间应先澄清。

## 数据与记忆

- `CurriculumContext` 包含目录级 `catalog_evidence_state`（`VERIFIED/PARTIAL/PENDING`）、三类数据列表和 `is_simulated`。课程 `Course` 需要代码、名称、非负学分、课程组、方案编号、证据状态、来源引用和模拟标志。课程类别应取目录原值。维护同方案唯一课程代码，保留官方文件与页码。
- `PrerequisiteRule` 需要规则 ID、目标课程代码、前置代码列表、归属方案、证据状态与来源。已核验且显式空列表表示无需先修，缺失规则表示缺少证据。使用 `prerequisite_input(records, context)`，保留空的已核验规则，遇到未进入目录的前置代码降为待核验。
- `Offering` 需要教学班 ID、课程代码、方案编号、证据状态、来源和模拟标志，以及 `TimeSlot` 列表。星期为 1–7，起止节次为 1–14（含端点，开始不得晚于结束）。缺少已核验的实际时段时保留排课 UNKNOWN。
- 使用 `completed_input(records, request)` 验证归属并转换学生记录。必须提供 `PASSED/FAILED/IN_PROGRESS`，来源为 `VERIFIED/USER_DECLARED/SIMULATED`，另有 `confirmed` 和可选 `curriculum_id`。教务来源需要确认和证据引用才能按 VERIFIED 转入。通过记录才用于满足已知先修，未核实记录可能产生 UNKNOWN，未通过可重修，在修的先修待核验。适配器会过滤正式请求中的模拟修读记录。
- 先由 MemoryGuard 解出已确认、有效、作用域匹配的长期偏好。映射 `target_credits` → `target_credits`、`avoid_early_class` → `avoid_early_morning`、`avoid_friday` → `prefer_free_friday`、`preferred_course_groups` → 同名字段。本轮明确值覆盖对应长期偏好，包括 `false` 和空课程组列表。只在评分层消费长期偏好，学校规则仍来自课程上下文。课程组按当前目录类别精确匹配。
- 基线内的 `backend/app/planning_workflow.py` 调用 `completed_input`、`prerequisite_input`、`solve` 和 `planning_payload`。Runtime 后续提交把 `plan_semester`、`simulate_plan` 接到同一工作流。正式确认沿现有门禁检查候选来源、必要规则和状态版本。

## 结果、评分和呈现

| 情况 | 读取方式 |
| --- | --- |
| `OK` / `INSUFFICIENT_CANDIDATES` | 分别返回两个不同课程组合或仅一个候选。保留 `valid_candidate_count`、`insufficiency_reason` 和 A/B 差异，按实际数量呈现。 |
| `INVALID` | 输入或方案归属校验失败，读取 `errors` 和相关课程代码。 |
| `UNSAT` | 在输入目录和当前约束下，已完成诊断且无可返回组合。读取 `infeasibility_detail` 的冲突规则、课程与计数。 |
| `UNKNOWN` | 无可返回组合，当前证据或截断范围不足以断言无解。即便整体状态为 OK，候选级必要规则也可能为 UNKNOWN。 |
| 截断 | 读取 `truncated`、`enumerated_count`、`enumeration_strategy`、`size_completion`、`enumeration_note`。候选只代表已枚举范围。 |
| 放宽建议 | `UNSAT` 时可另调用 `suggest_relaxations(request, context)`。建议附重新求解的有效候选数，可含一或两步操作。候选仍可能含 UNKNOWN，建议由用户决定是否采纳。 |
| 模拟 | `is_simulated` 需传到候选和用户界面。正常枚举的结果模拟标志来自请求或上下文，评分另有模拟证据标志。注入合成目录、记录或排课时，调用方须明确标为模拟。情景结果保留差异，正式确认不接受模拟候选。 |

`PlanCandidate` 含 ID、课程代码、总学分、选中教学班、`hard_issues`、`valid`、`has_unknown`、`unknown_count`、证据引用、评分、未满足偏好和模拟状态。`valid=true` 表示没有 FAIL。必要 UNKNOWN 必须在界面和回答中保留待核验，且阻止正式确认。总学分只为候选课学分和，毕业核定使用 CreditAudit。

| 评分键 | 计算依据 |
| --- | --- |
| `TARGET_CREDITS` | 100 起，每偏离目标 1 学分扣 15，最低 0。 |
| `AVOID_EARLY_MORNING` | 100 起，所选教学班每占星期任一天的第 1–2 节扣 25，最低 0。 |
| `FREE_FRIDAY_AFTERNOON` | 100 起，所选教学班每占周五第 5–10 节扣 25，最低 0。 |
| `PREFERRED_COURSE_GROUPS` | 按候选中已核验类别匹配的课程比例乘 100。任何课程缺失或课程条目未核验，整项按中性分计入。空方案跳过课程组评分及其权重。 |

四项等权，启用但证据不足的项为 50 并进入归一化，未启用的项不计入分母。总分依次以高分、较少软评分未知项、较高学分、课程代码序排序。`soft_score_detail` 保存 `item_scores`、`neutral_scored_items`、`weights`、`unknown_items`、`unmet_preferences`、`total_score` 和 `based_on_simulated_schedule`。最后一个字段也可由模拟课程类别评分触发，展示时应结合对应分项与来源，避免将模拟类别误读为模拟排课证明。

`planning.adapter.planning_payload(result, request, relaxations=..., scenario=...)` 验证请求标识和归属，再走 `export_plan_result` → `build_v3_planning_payload`。公共字段为 `planning_status`、`plan_candidates` 等现有 RC4 字段。Runtime 工具发给模型的是瘦身摘要，评分取证读取求解结果或完整规划载荷。调用方应在呈现前核对结构化候选、证据与模拟标志。

## 规划能力映射与已知接口/算法缺口（硬时间约束红线）

下表对应本阶段重点验证的 10 项规划能力与当前实现状态：

| 用户诉求 / 场景 | 规定处理方式 | 当前实现状态与对应字段 |
| --- | --- | --- |
| 必须修 18 学分 | 固定硬约束 | ✅ 已实现：`hard_constraints.min_credits=18, max_credits=18, credit_bounds_is_hard=True` |
| 最多修 18 学分 | 硬上限 | ✅ 已实现：`hard_constraints.max_credits=18, credit_bounds_is_hard=True` |
| 尽量修 18 学分 | 软目标 | ✅ 已实现：`soft_preferences.target_credits=18`（仅评分排序，不淘汰候选） |
| 不想上早八（一般表达） | 软偏好 | ✅ 已实现：`soft_preferences.avoid_early_morning=True`（第 1–2 节扣分；缺排课计 50 中性分） |
| 不想上早八（用户明确设为**硬要求**） | 硬时间约束（需实际教学班时间） | ⚠️ **尚未实现（接口与算法缺口，见下文说明）** |
| 必须保证周五没课 | 硬时间约束（需实际教学班时间） | ⚠️ **尚未实现（接口与算法缺口，见下文说明）** |
| 缺少课程先修信息 | `UNKNOWN` | ✅ 已实现：`PREREQUISITE_MET=UNKNOWN`，不自动判 `PASS`/`FAIL` |
| 所有候选均违反硬约束且已完整搜索 | `UNSAT` | ✅ 已实现：`status="UNSAT"`、`truncated=False`、`infeasibility_detail.status="UNSAT"` |
| 搜索截断且尚未找到可行候选 | `UNKNOWN` | ✅ 已实现：`status="UNKNOWN"`、`truncated=True`、`infeasibility_detail.status="UNKNOWN"` |
| 用户记忆已删除 | 不得继续参与规划评分 | ✅ 已实现：经 MemoryGuard 过滤后不再注入 `soft_preferences` |
| 模拟结果 | 不得作为正式候选直接确认 | ✅ 已实现：`is_simulated=True` 透传，正式确认由组员 3 业务安全层拦截 |

### 硬时间约束缺口声明（禁止冒充校验）

1. **当前接口缺口**：`planning.contracts.HardConstraints` 仅包含学分上下限（`min_credits`、`max_credits`、`credit_bounds_is_hard`）与课程集合约束（`required_courses`、`excluded_courses`），**未定义硬时间窗口约束字段**（例如“绝对禁止早八”或“周五全天无课”）。
2. **当前算法与数据边界**：
   - `planning.hard_rules` 当前仅执行跨课程排课重叠检查（`TIME_CONFLICT`），**不会依据早八或周五有课直接淘汰候选组合**。
   - 现有 `SoftPreferences.prefer_free_friday` 仅对**周五下午第 5–10 节**做软扣分，**不等价于“周五全天没课”**，也不具备硬约束淘汰语义。
   - 此外，Phase 2 官方暂存目录（如 `uibe-2024-080910T-none@1`）当前 `offerings=0`（无真实教学班时段数据），即便具备硬时间约束算法，在无已核实 `Offering.time_slots` 时也只能判为 `UNKNOWN` 而非 `PASS`。
3. **调用方红线**：
   - **严禁**把 `SoftPreferences.avoid_early_morning=True` 或 `SoftPreferences.prefer_free_friday=True` 的软偏好打分当作硬时间约束已满足来呈现给用户。
   - 当用户明确提出“必须保证周五全天没课”或“绝对不能有早八”时，Agent/服务端必须显式告知当前缺少硬时间约束能力或缺少已核实教学班时段数据（保持待核验 / 不宣称已满足），不得将其作为已满足硬约束的正式课表确认。
   - 正式规划是否允许确认，最终仍由组员 3 的业务安全层（覆盖状态、必要 `UNKNOWN`、模拟标记与状态版本门禁）统一裁决。
4. **后续扩展接口建议（如需排期补齐）**：在下一版契约经组员 1/3/4 共同确认后，可在 `HardConstraints` 中新增可选字段（如 `hard_avoid_early_morning: bool = False`、`hard_free_friday_all_day: bool = False` 或通用 `forbidden_time_slots: list[TimeSlot]`），并在 `hard_rules.py` 新增 `HARD_TIME_WINDOW` 检查项：仅在 `Offering.evidence_state == "VERIFIED"` 且时段齐全时判 `PASS`/`FAIL`，缺失排课一律返回 `UNKNOWN`。

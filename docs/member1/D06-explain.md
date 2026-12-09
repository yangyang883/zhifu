# D6 交付：可解释规划（组员1）

分支 `feature/member1-d06-explain`，基线 `f8c391b720477157cabf01c314800907a068fb70`（组员3 指定的协作基线）。
只新增 `ai/explain.py` 与两个测试文件，`ai/errors.py` 补两个错误码。RC4 公共契约零改动。

## 0. 任务原文与验收对照

任务清单 D6「可解释规划与情景推演」组员1：

| 项 | 原文 | 落地 |
| --- | --- | --- |
| 必须做完 | 根据 RuleIssue、EvidenceRef 和真实 PlanCandidate 生成文字解释 | `explain_planning()` 消费 `PlanningResultPayload`，逐候选逐规则成文 |
| 必须做完 | 禁止杜撰课程代码/学分 | 生成只做受控模板填空；`verify_grounding()` 独立复核，集外代码/学分直接报错 |
| V3 补充 | 解释文本绑定 curriculum_id、版本、实际 RuleIssue | `GroundedExplanation` 携五字段方案键 + `plan_version`；跨方案 RuleIssue 直接拒绝 |
| V3 补充 | 禁止跨学年推断通用规定 | 生成侧不产出此类措辞；校验侧 `CROSS_COHORT_PHRASES` 命中即违规 |
| 判据 | 模型解释字段与工具结果一致 | `verify_grounding()` 逐字段比对，空清单才算通过 |
| 判据 | 未知显示待核实 | 所有 `UNKNOWN` 进 `unknown_items`，文本必写「待核实」，禁止「全部通过/完全满足」 |
| 判据 | 引用均匹配当前 cohort 与方案 | 引用集合受 `_allowed_*` 约束；`E-CROSS-CURRICULUM` / `E-SCOPE-VIOLATION` 兜底 |

## 1. 设计取舍：为什么不是「让模型自由写解释」

D6 的失败模式不是文字难看，而是**编出不存在的课程号和学分**。只要解释是模型自由生成的，
"接地"就只能靠事后抽检，抽不到就等于没保证。所以这里把角色拆开：

- **生成**：确定性模板。每一句的课程、学分、规则号都从工具结果里取，不取就不写。
- **复核**：`verify_grounding(explanation, payload)` 不信任生成端，独立扫一遍
  结构引用与最终文本。返回问题清单，非空即拒绝。

有真实模型润色需求时走 `assert_grounded()`：模型可以改文风，但过不了同一道闸门就抛
`E-EXPLAIN-UNGROUNDED`，不会静默放行。这条路径本轮**没有**接真实 Qwen——D6 阶段规划数据
仍是模拟的，用模型润色模拟数据只会增加不确定性；等 D7 真实链路稳定再评估是否需要。

## 2. 三条硬约束怎么落地

### 2.1 接地

允许集合全部由输入派生，不手写白名单：

| 对象 | 允许来源 |
| --- | --- |
| 课程代码 | 候选课程、候选/顶层 RuleIssue 的 `course_codes`、无解涉及课程、放宽建议目标课程、情景差异课程、审计课程，以及方案键本身 |
| 学分数量 | 候选 `total_credits`、放宽建议 `new_min/max_credits`、情景 `credit_delta`，以及工具结果自带说明文本里的学分差 |
| 规则编号 | 顶层 `errors` + 所有候选 `hard_issues` + 审计 `rule_issues` |
| 证据引用 | 候选 `evidence_refs`、规则 `source_ref`、审计 `evidence_refs` |

文本用两条正则抽取：课程代码 `[A-Z]{2,6}(-[A-Z]{2,6})?\d{3,4}[A-Z]?`，学分 `\d+(\.\d+)?\s*学分`。
抽到的每一项都必须落在允许集合里。

> 说明：工具结果自带的说明文本（未满足偏好、差异说明、无解摘要、放宽描述）本身是组员2/4
> 的计算产物，照抄不算杜撰，所以它们里面出现的学分差也纳入允许集合；集合外的数字照样拦。
> 测试里 `99 学分`、`SIM-CS999` 都被挡下。

### 2.2 未知不冒充已知

- 每个 `status="UNKNOWN"` 的 RuleIssue 去重后进 `unknown_items`，缺一个或多个都算不一致；
- 只要存在 UNKNOWN，全文必须出现「待核实」；
- `has_unknown` 的候选禁止出现「全部通过 / 完全满足 / 无任何风险 / 已全部核实 / 通过全部检查」；
- 规划状态为 `UNKNOWN`（例如目录 PENDING 导致判不了）时，同样必须写「待核实」。

### 2.3 归属唯一

- `_check_scope()` 在成文前先查：`plan_version.curriculum` 与结果方案键是否同一套、
  版本所属学生是否一致、所有 RuleIssue 携带的 `curriculum_id` 是否都在本方案；
- 审计结果若属于另一套培养方案，整份拒绝，不"只取其中几条"；
- 校验侧再核一遍 `curriculum_id / cohort / major_code / program_track / curriculum_version /
  planning_status / is_simulated / plan_version` 八个字段与工具结果逐项相等。

## 3. 输出结构

`GroundedExplanation`：

```text
curriculum_id, cohort, major_code, program_track, curriculum_version   # 归属
plan_version, plan_version_status                                      # 版本绑定
planning_status, is_simulated                                          # 与工具结果同源
headline, sections[], unknown_items[]                                  # 呈现实体
cited_rule_ids / candidate_ids / course_codes / credits / evidence_refs # 可机读引用清单
text                                                                   # 渲染后的整段
```

`sections[].kind` 取值：`SUMMARY`、`CANDIDATE`、`RULE`、`UNKNOWN`、`INFEASIBILITY`、
`RELAXATION`、`SCENARIO`、`AUDIT`。前端按 `kind` 落到对应卡片；`PASS` 规则不进 `RULE` 段，
避免"什么都列一遍"把真正的问题淹掉。

## 4. 接入方式（给组员3）

HTTP 层拿到的 `ChatTurnResponse.planning` 本身就是 `PlanningResultPayload`，一行接入：

```python
from ai.explain import explain_planning

explanation = explain_planning(response.planning, audit=response.audit)
response.message = explanation.text
```

- 不传 `audit` 也能工作，此时不产出「学分审计」段；
- `explain_planning` 只读不写，不改 payload、不落库、不触发求解；
- 若要保留结构化数据给前端，把 `explanation.sections` 序列化带走即可，不必重新解析文字。

`explain_plan(result, request, version=…, relaxations=…, scenario=…)` 是给规划模块内部
复验用的便利入口：延迟导入 `planning.adapter`，所以 `ai` 包的模块级依赖仍只有
`backend.app.contracts.v3`，没有反向依赖规划包。

## 5. 实际输出样例

### 5.1 正常求解（`plan_2024_cs.json`，两个候选）

```text
已生成可比较的候选方案（2024 级 SIM-CS / standard，方案 sim-cs-2024），模拟结果未确认
整体结论：已生成可比较的候选方案。当前范围：2024 级 SIM-CS / standard，方案 sim-cs-2024（版本 sim-v1）。 尚未生成方案版本。 本次为模拟结果，未确认，不写入生效方案。 共列出 2 个候选。
候选 PLAN-A：候选 PLAN-A（req-sim-2024-cs-001-PLAN-A）：SIM-CS201、SIM-CS202，合计 7 学分。 硬性条件未发现违反项。 与基准方案的差异：方案 B 相比方案 A：多了 SIM-CS203，少了 SIM-CS201。 未满足的偏好：总学分 7.0 与目标学分 9.0 相差 2.0 学分。 该候选来自模拟数据。
候选 PLAN-B：候选 PLAN-B（req-sim-2024-cs-001-PLAN-B）：SIM-CS202、SIM-CS203，合计 6 学分。 硬性条件未发现违反项。 与基准方案的差异：方案 B 相比方案 A：多了 SIM-CS203，少了 SIM-CS201。 未满足的偏好：总学分 6.0 与目标学分 9.0 相差 3.0 学分。 该候选来自模拟数据。
```

### 5.2 目录 PENDING（UNKNOWN 规则）

```text
… 另有 1 项待核实，不能视为已经满足要求。
规则检查明细：hard-course-exists：待核实，培养方案 sim-cs-2024 的课程目录当前状态为 PENDING（未核实），缺少已核实目录来源，无法确认候选课程是否存在。（COURSE_EXISTS）；依据 catalog:sim-cs-2024:PENDING。
待核实项：以下 1 项尚未核实：hard-course-exists。这些结论待核实，本解释不把它们当作已满足，也不作为确认方案的依据。
```

### 5.3 无解（学分下限 7 + 时间冲突）

```text
在现有硬性条件下无解（2024 级 SIM-CS / standard，方案 sim-cs-2024），模拟结果未确认
无解原因：在全部 3 个候选组合中无解；导致淘汰的硬约束检查项：CREDIT_BOUNDS(2次)、TIME_CONFLICT(1次)；… 涉及课程：SIM-CS201、SIM-CS203。 该判定基于模拟数据。
可以选择放宽的条件：relax-min-credits-4.0：将学生自声明的硬性学分下限从 7.0 放宽至 4.0 学分（验证后可产生 1 个有效候选）；已重新求解验证，可产生 1 个有效候选。
```

## 6. 测试证据

```
499 passed in 11.31s
```

基线 `f8c391b` 为 483 项，本轮新增 16 项：

**`tests/test_grounded_explanation.py`（8 项）**

1. 解释字段与工具结果逐项一致（归属、状态、候选、课程、学分、版本）
2. 渲染文本包含方案范围与每个段标题
3. 杜撰课程代码 `SIM-CS999` → 拦下并抛 `E-EXPLAIN-UNGROUNDED`
4. 杜撰学分「99 学分」→ 拦下
5. UNKNOWN 结果写「待核实」，且不含断言式结论
6. 规则明细只列真实 FAIL/UNKNOWN，PASS 不占篇幅
7. 无解场景给出冲突原因与经重算验证的放宽建议，课程引用不越界
8. 方案版本被绑定进解释，篡改版本号会被发现

**`tests/ai/test_evidence_scope.py`（8 项）**

1. 混入另一套培养方案的 RuleIssue → `E-CROSS-CURRICULUM`
2. 审计结果属于另一套方案 → `E-CROSS-CURRICULUM`
3. 方案版本属于另一个学生 → `E-SCOPE-VIOLATION`
4. 跨学年措辞「各年级通用规定/历年一致」→ 违规并抛错
5. 模拟结果被去掉「模拟」标注 → 违规
6. `unknown_items` 被抹掉 → 与工具结果不一致
7. 归属字段被改写成另一套方案 → 校验发现
8. 正常路径通过全部归属校验

## 7. 边界与依赖

- **上游**：`PlanningResultPayload`（v3 契约）由组员4 的求解/放宽/情景与组员3 的 adapter 产出；
  `RuleIssue.source_ref` 与候选 `evidence_refs` 由组员2 的规则引擎与证据守卫填充。
  这两处若改成新的 EvidenceRef 结构，本模块的允许集合需要跟着调一行，不影响判定逻辑。
- **下游**：解释只是 `ChatTurnResponse.message` 的来源之一，`state_delta`、`plan`、`planning`
  仍由组员3 的 orchestrator 决定。本模块不写状态、不产生业务动作。
- **未做**：真实 Qwen 润色解释。D6 阶段数据是模拟的，模型润色只增加不确定性；
  `assert_grounded()` 已备好闸门，等 D7 真实链路稳定后再决定是否启用。
- **待组员3 确认**：`ChatTurnResponse.message` 是否就用 `explanation.text`（会替换现有
  "规划求解已运行，毕业审核待核验。"文案），还是放在新增字段里由前端单独渲染。

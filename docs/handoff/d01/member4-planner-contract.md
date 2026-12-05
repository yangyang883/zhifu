# 组员4｜规划契约

规划侧应按完整培养方案键读取规则结果并保留学生和方案归属。当前可共享 `CurriculumKey`、`RuleIssue` 和 `PlanVersion`。规划入口、`PlanCandidate`、结构化硬软约束、候选课程和无解结果为 **PROPOSED**，当前 Mock 不运行规划器。

| 方向 | 字段、必填与可空规则 |
| --- | --- |
| 接收方案 | CurriculumKey 的 cohort 为 2024 或 2025，其余 major_code、program_track、curriculum_id、curriculum_version 为非空字符串。五字段均必填且不可空 |
| 接收单条规则结果 | RuleIssue 的 rule_id 和 message 为字符串，status 为 PASS、FAIL、UNKNOWN，均必填且不可空 |
| 交接计划版本元数据 | PlanVersion 的 plan_id、student_id 为非空字符串，curriculum 为完整 CurriculumKey，version 为严格正整数，status 为 draft、confirmed、superseded 或 simulation，created_at 为 ISO 8601 日期时间。均必填且不可空。此模型描述版本，不定义候选内容 |

<!-- model: CurriculumKey -->
```json
{"cohort":2025,"major_code":"MOCK-A","program_track":"none","curriculum_id":"mock-a-2025","curriculum_version":"mock-v1"}
```

<!-- model: RuleIssue -->
```json
{"rule_id":"mock-missing-input","status":"UNKNOWN","message":"模拟示例，待补齐规则输入。"}
```

<!-- model: PlanVersion -->
```json
{"plan_id":"mock-plan-001","student_id":"mock-student","curriculum":{"cohort":2025,"major_code":"MOCK-A","program_track":"none","curriculum_id":"mock-a-2025","curriculum_version":"mock-v1"},"version":1,"status":"simulation","created_at":"2026-12-04T00:00:00Z"}
```

UNKNOWN 表示规则无法判断。规划无解及错误封套尚无已实现契约，不能将 UNKNOWN 等同无解。若通过对话响应嵌入计划，学生和完整方案键须与外层一致，模拟意图的计划状态须为 simulation。培养方案澄清与错误使用现有后端封套。

不得自行改动 PlanVersion 字段、版本类型、状态枚举或五字段方案键。见 [领域模型和响应校验](../../../backend/app/contracts/v3.py)、[领域 Schema](../../../artifacts/d01-review/contracts-schema.json)。

## ACK

**PENDING**。请组员4确认 PlanCandidate、硬软约束、候选课程结构、UNKNOWN 与无解的区别、计划版本及模拟隔离语义。在本节填写姓名、日期、审核 SHA、确认范围、异议及证据，并同步至 [团队确认单](../../member3/D01-contract-confirmation.md)。

## RC3 规划适配增量

公共 planning 封套中各字段、三种修读状态及先修证据读取见 [M-01 至 M-04 决策](../../contracts/M01-M04-decisions.md)。参考适配入口为 planning/adapter.py，跨模块的真实数据验收等待正式目录及组员 4 的适配确认。

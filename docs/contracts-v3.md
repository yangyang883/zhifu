# PathPilot V3 公共契约

本页描述 RC4 候选契约。历史 D01 说明和评审可从 RC3 Git 标签读取，原 ACK 仍对应原审核版本。字段、跨字段校验和接口分别以领域模型、生成的领域 Schema 和 OpenAPI 为准。[领域模型](../backend/app/contracts/v3.py) · [领域 Schema](../artifacts/contracts-v3-rc4/contracts-schema.json) · [OpenAPI](../artifacts/contracts-v3-rc4/openapi.json) · [C1–C11](contracts/C1-C11-decisions.md) · [M-01 至 M-04](contracts/M01-M04-decisions.md)

## 意图、来源与作用域

- 意图枚举为 `PROFILE_SETUP`、`COURSE_QUERY`、`CREDIT_AUDIT`、`PLAN_CREATE`、`PLAN_UPDATE`、`PREFERENCE_UPDATE`、`SCENARIO_SIMULATION`、
  `CLARIFY`、`CONFIRM_PLAN`、`ROLLBACK_PLAN`、`CONFIRM_MEMORY`、`DELETE_MEMORY`、`SWITCH_CURRICULUM`。
- `entities` 是白名单键到 JSON 值的映射，保留身份候选、目标、课程、记忆和版本等结构。约束由 `key`、`action`、`params`、`scope` 和可选来源文本组成。作用域包括 `long_term`、`current_plan`、`fact`、`simulation`。模拟归一到 `simulation`，并用 `original_scope` 保留原始作用域。缺少显式作用域时要求澄清。
- 公共 `Source` 为 `mock`、`qwen`、`user`、`system`。AI 意图只接收前两项。真实 Qwen 结果绑定实际模型、提示词版本及请求 ID。
- 原生 CREATE_PLAN、UPDATE_GOAL、QUERY_CREDITS、SIMULATE_CHANGE 分别映射为 PLAN_CREATE、PLAN_UPDATE、CREDIT_AUDIT、SCENARIO_SIMULATION。ADD_CONSTRAINT 和 REMOVE_CONSTRAINT 都归入 PREFERENCE_UPDATE，各约束保留其 action、params、scope 和来源文本。生命周期枚举同名映射。无法表示的字段或未解析的规划目标可从 losses 追踪，严格验收入口拒绝有损投影。

## 会话与版本

ChatContextBuilder 根据后端可信学生身份读取 StudentRepository 和 SessionRepository。学生可以尚无培养方案绑定，未绑定学生的历史以空培养方案作用域记录。历史和待澄清项须匹配学生、会话和完整培养方案作用域，并早于当前轮次。历史应从服务端存储提供。演示数据库使用合成学生。当前 HTTP Mock 路径只回显会话标签，正式身份认证和持久对话接线留给后续开发。

`state_version` 用于学生状态并发检查，`curriculum_version` 是培养方案键的一部分，`plan_version` 对应 PlanVersion.version。培养方案隔离比较 cohort、major_code、program_track、curriculum_id 和 curriculum_version。PlanRepository 仅从对应范围的非模拟行构造当前和历史引用。当前引用来自本会话的最近 draft 或 confirmed 记录，历史引用来自同计划更早的 superseded 记录，可以存在版本号间隔。空引用表示没有可用目标。

[现行意图与业务动作 JSON 示例](../artifacts/contracts-v3-rc4/examples.json)

## 状态修改和业务动作

StateDelta 用于白名单 constraints、preferences 和 goal 路径。ADD 与 UPDATE 需要值，REMOVE 仅接收目标，CLARIFY 无变更字段。BusinessAction 是待确认的类型化提案。规划动作要求精确的 plan_id、plan_version 和完整方案键。记忆确认和删除要求目标 ID，切换要求完整目标培养方案。

处理顺序为识别意图、生成提案、等待用户确认、后端验证、执行或拒绝。提案只描述意图。正式写入方须验证授权，并在事务内重新读取状态与目标。当前提供只读规划提案校验，覆盖状态版本、当前草案确认、已确认规划回退及目标归属。模糊或缺失目标进入澄清。澄清、错误及模拟响应禁止携带业务动作或可执行状态变更。完整确认、回退及记忆事务由后续生命周期实现。

## 审计、先修及规划

CoverageStatus 为 `VERIFIED`、`PARTIAL`、`PENDING`。CreditAuditResult 绑定完整方案键并记录规则结果、证据引用、审计时间和模拟标记。VERIFIED 要求真实数据、规则结果、证据引用及审计时间。PARTIAL 或 PENDING 需要未知理由或 UNKNOWN 规则。

RuleIssue 状态为 PASS、FAIL、UNKNOWN。可携带规则码、课程码、证据等级、来源引用、方案键、验证时间及未知原因。有验证时间时要求已知结果、来源引用及完整键。未知原因只随 UNKNOWN 返回。

CompletedCourseRecord 绑定学生和方案，状态为 PASSED、FAILED、IN_PROGRESS，来源为 VERIFIED、USER_DECLARED 或 SIMULATED。VERIFIED 要求确认及学校证据引用。显式空先修数组表示经记录的无先修要求，缺少先修记录保留未知语义。

PlanningResultPayload 包含候选、不可行原因、经验证的放宽建议及模拟差异等结构。候选学分是课程学分之和。详见通过模型验证的 [结构化规划示例](../artifacts/contracts-v3-rc3/examples.json)。

## HTTP

`GET /health` 返回健康信息，`GET /curricula` 返回演示方案，`POST /chat/turn` 接收 message 和可选 curriculum、session_id。ChatTurnResponse 的状态为 mock、ok、clarify、error。

| HTTP | 公开错误 |
| --- | --- |
| 200 | CURRICULUM_REQUIRED、CURRICULUM_AMBIGUOUS、CURRICULUM_NOT_FOUND、CURRICULUM_MISMATCH、PROGRAM_TRACK_REQUIRED、INTENT_CLARIFICATION_REQUIRED |
| 422 | INVALID_REQUEST |
| 403 | FORBIDDEN |
| 409 | CURRICULUM_MISMATCH、CONTEXT_CONFLICT、STATE_VERSION_CONFLICT |
| 502 | UPSTREAM_ERROR、UPSTREAM_SCHEMA_INVALID |
| 503 | SERVICE_UNAVAILABLE |
| 504 | GATEWAY_TIMEOUT |

公开错误包含可追踪的 request_id 和脱敏描述。当前 Mock 路径的具体错误由选择校验和统一映射共同确定。[错误映射](../backend/app/error_mapping.py)

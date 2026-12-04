# PathPilot V3 公共契约

版本 `v3`，D01 仓库实现。团队确认状态为 PENDING。字段以 [Pydantic 模型](../backend/app/contracts/v3.py) 为准。机器可读资料见 [领域 JSON Schema](../artifacts/d01/contracts-schema.json) 和 [实际服务 OpenAPI](../artifacts/d01/openapi.json)。

## 已实现的七个核心模型

`?T` 表示字段可空且默认 null。列表和字典默认空，除非另行标记。标识及消息为去除首尾空白后的非空字符串。时间用 ISO 8601 日期时间字符串。列表中的对象遵循相应模型定义。

| 模型 | 必填字段 | 可选或有默认值的字段 |
| --- | --- | --- |
| StudentProfile | student_id 字符串、cohort 2024 或 2025 | major_code、program_track 可空字符串，curriculum 可空 CurriculumKey。绑定后年级、专业、方向须一致 |
| CurriculumKey | cohort 2024 或 2025，major_code、program_track、curriculum_id、curriculum_version 均为字符串 | 无。保留初始 V3 字段名 |
| IntentResult | intent_type 枚举、source 为 mock 或 qwen、prompt_version 字符串 | entities 字符串映射、constraints 字符串列表、state_delta 列表、needs_clarification 默认 false、clarification_question 和 error_code 可空字符串 |
| StateDelta | operation 为 ADD、REMOVE、UPDATE 或 CLARIFY | target 可空字符串，value 可空 JSON 值，expected_version 可空非负整数。ADD/UPDATE 要求目标和值，REMOVE 仅要求目标，CLARIFY 两者均空 |
| Memory | memory_id、student_id、content 字符串，category 为 long_term、current_plan、fact 或 simulation，source 为 mock、qwen、user 或 system，created_at 日期时间 | status 为 pending（默认）、confirmed 或 deleted，curriculum 可空 CurriculumKey，fact 必须绑定 |
| PlanVersion | plan_id、student_id 字符串，curriculum 为完整 CurriculumKey，version 为正整数，status 为 draft、confirmed、superseded 或 simulation，created_at 日期时间 | 无 |
| ChatTurnResponse | request_id、message 字符串，status 为 mock、clarify 或 error，curriculum 为可空 CurriculumKey，coverage 为 VERIFIED、PARTIAL 或 PENDING | session_id、student_id、clarification 可空字符串，intent、profile、plan、error 可空模型，plans、issues、state_delta、memory_candidates 列表，source 默认 mock |

`intent_type` 取值为 PROFILE_SETUP、COURSE_QUERY、CREDIT_AUDIT、PLAN_CREATE、PLAN_UPDATE、PREFERENCE_UPDATE、SCENARIO_SIMULATION、CLARIFY。需澄清时必须给出问题。含错误、需澄清及模拟意图禁止状态变更建议。后续应用意图时仍需校验目标、会话归属和版本。

## HTTP 接口

- `GET /health` 返回服务存活状态及契约版本。
- `GET /curricula` 返回现有演示方案键数组。
- `POST /chat/turn` 接收必填 message 和可选 curriculum、session_id。curriculum 接受完整键或部分选择条件。响应统一为 ChatTurnResponse。原有 `plans` 和 `issues` 字段继续保留。
- ChatContext 为后续 AI 调用上下文，含必填 request_id，及可空的 session_id、profile、curriculum。D01 服务保留空 intent；有请求 session_id 时回显，未创建持久会话。
- RuleIssue 保留 rule_id 字符串、status 为 PASS、FAIL 或 UNKNOWN、message 字符串。

| 路径结果 | HTTP | status | error.code |
| --- | --- | --- | --- |
| 唯一演示方案匹配 | 200 | mock | null（整个 error 为空） |
| 未提供条件 | 200 | clarify | CURRICULUM_REQUIRED |
| 有多个候选 | 200 | clarify | CURRICULUM_AMBIGUOUS |
| 找不到候选 | 200 | clarify | CURRICULUM_NOT_FOUND |
| 已知方案编号与其他字段冲突 | 200 | clarify | CURRICULUM_MISMATCH |
| 请求校验失败 | 422 | error | INVALID_REQUEST |

ErrorDetail 的 code 和 message 均必填。每次对话响应含服务生成的 request_id。校验错误返回固定消息，避免回显原始请求。当前响应 coverage 为 PENDING，source 为 mock。

## 培养方案隔离

匹配时同时比较所有已提交字段。完整键的五个字段全部参与比较。部分条件只在候选唯一时取得已登记完整键。多个候选、无候选、冲突均不产生计划或状态写入。省略方向或设 null 表示未知。无方向方案预留显式 `none` 代码，正式代码值待组员2确认，现有 `standard` 演示值保持原样。

## 实际 HTTP 示例

| 场景 | 请求 | 响应 |
| --- | --- | --- |
| 正常 Mock | [请求](../artifacts/d01/mock-chat-request.json) | [200 响应](../artifacts/d01/mock-chat-response.json) |
| 多义方案 | [请求](../artifacts/d01/mock-clarification-request.json) | [200 澄清](../artifacts/d01/mock-clarification-response.json) |
| 非法请求 | [请求](../artifacts/d01/mock-error-request.json) | [422 错误](../artifacts/d01/mock-error-response.json) |

## 跨组对接

| 负责人 | 已实现接口 | 建议字段与待团队确认 |
| --- | --- | --- |
| 组员1 | ChatContext、IntentResult、StateDelta、source、prompt_version | 核对八类意图和错误分类，确认实体字段、状态目标及追踪 ID 传递 |
| 组员2 | CurriculumKey、RuleIssue、coverage | 确认无方向代码、官方来源及状态。CreditAuditResult 建议携带完整方案键、规则结果和未知原因 |
| 组员4 | CurriculumKey、PlanVersion、RuleIssue | PlanCandidate 建议携带完整方案键、有效约束、候选课程、UNKNOWN 或无解说明 |
| 组员5 | ChatTurnRequest/Response、StudentProfile、Memory、PlanVersion | 现有 Vue 使用 JS，无既有 TS 类型。参考 OpenAPI 生成 HTTP 类型，领域类型使用 JSON Schema。确认错误与澄清展示 |

四组人工确认均为 PENDING。已有消费者字段继续保留。新增字段优先可选。破坏性变更应先由相关成员确认，同时更新 Pydantic、文档、生成的 Schema、示例和测试。

## 本地验证

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765
```

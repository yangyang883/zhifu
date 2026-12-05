# PathPilot V3 公共契约

## RC1 候选

本页下方保留 D01 接口沿革。RC 新字段和语义见 [C1–C11 决策](contracts/C1-C11-decisions.md)、[领域 Schema](../artifacts/contracts-v3-rc1/contracts-schema.json)、[OpenAPI](../artifacts/contracts-v3-rc1/openapi.json)及[模型示例](../artifacts/contracts-v3-rc1/examples.json)。

RC 保留旧 Mock 成功状态。正式成功可为 ok，模型来源和业务状态独立。新 AI 投影使用结构化约束和实体，生命周期意图可以进入公共契约，未核实目标时必须澄清。当前对话仍使用原 Mock 路径。审计和响应共享三态 CoverageStatus，正式覆盖声明需要后端审计。当前候选等待组员1、2、4、5复核。

版本 `v3`，D01 二次审查实现。团队确认状态为 PENDING，正式冻结待确认。字段以 [Pydantic 模型](../backend/app/contracts/v3.py) 为准。当前机器可读资料见 [领域 JSON Schema](../artifacts/d01-review/contracts-schema.json) 和 [实际服务 OpenAPI](../artifacts/d01-review/openapi.json)。跨字段业务校验以模型验证器为准。

## 已实现的七个核心模型

`?T` 表示字段可空且默认 null。列表和字典默认空，除非另行标记。标识及消息为去除首尾空白后的非空字符串。时间用 ISO 8601 日期时间字符串。列表中的对象遵循相应模型定义。

| 模型 | 必填字段 | 可选或有默认值的字段 |
| --- | --- | --- |
| StudentProfile | student_id 字符串、cohort 2024 或 2025 | major_code、program_track 可空字符串，curriculum 可空 CurriculumKey。绑定后年级、专业、方向须一致 |
| CurriculumKey | cohort 2024 或 2025，major_code、program_track、curriculum_id、curriculum_version 均为字符串 | 无。保留初始 V3 字段名 |
| IntentResult | intent_type 枚举、source 为 mock 或 qwen、prompt_version 字符串 | entities 字符串映射、constraints 字符串列表、state_delta 列表、needs_clarification 默认 false、clarification_question 和 error_code 可空字符串 |
| StateDelta | operation 为 ADD、REMOVE、UPDATE 或 CLARIFY | target 可空路径、value 可空 JSON 值、expected_version 可空严格非负整数。各操作规则见下文 |
| Memory | memory_id、student_id、content 字符串，category 为 long_term、current_plan、fact 或 simulation，source 为 mock、qwen、user 或 system，created_at 日期时间 | status 为 pending（默认）、confirmed 或 deleted，curriculum 可空 CurriculumKey，fact 必须绑定。mock 来源或 simulation 类别不能 confirmed |
| PlanVersion | plan_id、student_id 字符串，curriculum 为完整 CurriculumKey，version 为严格正整数，status 为 draft、confirmed、superseded 或 simulation，created_at 日期时间 | 无 |
| ChatTurnResponse | request_id、message 字符串，status 为 mock、clarify 或 error，curriculum 为可空 CurriculumKey，D01 的 coverage 为 PENDING | session_id、student_id、clarification 可空字符串，intent、profile、plan、error 可空模型，plans、issues、state_delta、memory_candidates 列表，source 默认 mock |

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
| 唯一有方向候选但方向未选 | 200 | clarify | PROGRAM_TRACK_REQUIRED |
| 找不到候选 | 200 | clarify | CURRICULUM_NOT_FOUND |
| 已知方案编号与其他字段冲突 | 200 | clarify | CURRICULUM_MISMATCH |
| 请求校验失败 | 422 | error | INVALID_REQUEST |

ErrorDetail 是 ChatTurnResponse 内嵌对象，其 code 和 message 均必填。每次对话响应含服务生成的 request_id。校验错误返回固定消息，避免回显原始请求。D01 响应只允许 coverage 为 PENDING，source 为 mock。仅 status=error 使用 INVALID_REQUEST。澄清和错误响应不可返回可执行状态变更或已匹配方案。

## 培养方案隔离

现有字段 `major_code`、`program_track`、`curriculum_version` 分别对应需求中的 `major_id`、`track_id`、`version`，HTTP 统一使用现有字段名。匹配同时比较所有非空条件。已知方案 ID 与年级、专业、方向或版本冲突时，返回 CURRICULUM_MISMATCH，即使另一个方案满足其余字段。空选择返回 CURRICULUM_REQUIRED。

培养方向保留显式 `none` 表示该方案无方向，正式字典由组员2确认。显式 null 或按专业选择时省略方向，遇到唯一的有方向候选返回 PROGRAM_TRACK_REQUIRED，遇到多个候选返回 CURRICULUM_AMBIGUOUS。填写不存在的方向返回 CURRICULUM_NOT_FOUND，若同时提交已知冲突 ID 则返回 CURRICULUM_MISMATCH。仍兼容历史只填年级时的唯一演示匹配，结果用于浏览，不能用于学生身份绑定。

建议 D02 的 `curricula` 使用内部行 ID 作主键，并对 `(cohort, major_code, program_track, curriculum_id, curriculum_version)` 加 NOT NULL 和复合 UNIQUE。学生、规则、计划可引用内部行 ID，确有历史保留需求时固定引用方案版本。外部 `curriculum_id` 单列允许不同版本复用，正式 ID 发行、规范化及复合唯一约束需组员2和组员3确认。

## 身份信任边界

student_id 由后端身份体系分配，session_id 由后端会话体系分配并绑定学生。D01 的 ChatTurnRequest 可接受 session_id 作回显标签，拒绝客户端提交 student_id 或 profile。客户端提交的 curriculum 是查询条件。生产端须根据已认证学生和归属会话取得绑定方案，再核对该选择，发现差异应拒绝并要求确认。ChatContext 内同时出现 profile 和 curriculum 时须与已绑定的完整键一致。响应内 profile、plan、memory_candidates 必须与响应学生和适用方案一致。D01 接口不认证、不查会话所有权，当前响应 student_id 为空。

## StateDelta 与隔离

| 操作 | 目标 | value | expected_version |
| --- | --- | --- | --- |
| ADD、UPDATE | 需要 `constraints.*` 或 `preferences.*` 下的路径 | 必须提供非 null JSON 值，false、0、空容器均保留其值 | 可空严格非负整数 |
| REMOVE | 需要相同格式目标 | 省略或 null 均表示无值，操作本身表示主动删除 | 可空严格非负整数 |
| CLARIFY | 省略或 null | 省略或 null | 省略或 null |

没有对应操作即未修改。ADD/UPDATE 的显式 null 与漏填均拒绝。状态目标拒绝空段及身份字段根路径。具体可修改字段、学生归属和版本冲突由后续状态应用器核验。意图需要澄清、处于模拟或含错误时，不得通过响应层另带可执行修改。记忆候选必须为 pending。模拟分类与 mock 来源禁止确认。真实的模拟来源标签须由后端赋予，仅凭文本无法鉴定来源。

## 实际 HTTP 示例

| 场景 | 请求 | 响应 |
| --- | --- | --- |
| 正常 Mock | [请求](../artifacts/d01/mock-chat-request.json) | [200 响应](../artifacts/d01/mock-chat-response.json) |
| 多义方案 | [请求](../artifacts/d01/mock-clarification-request.json) | [200 澄清](../artifacts/d01/mock-clarification-response.json) |
| 非法请求 | [请求](../artifacts/d01/mock-error-request.json) | [422 错误](../artifacts/d01/mock-error-response.json) |

其他实测场景见 [二次审查 HTTP 证据](../artifacts/d01-review/http-results.json)。
## 跨组对接

| 负责人 | 已实现接口 | 建议字段与待团队确认 |
| --- | --- | --- |
| 组员1 | ChatContext、IntentResult、StateDelta、source、prompt_version | 核对八类意图和错误分类，确认实体字段、状态目标及追踪 ID 传递 |
| 组员2 | CurriculumKey、RuleIssue、coverage | 确认无方向代码、官方来源及状态。CreditAuditResult 建议携带完整方案键、规则结果和未知原因 |
| 组员4 | CurriculumKey、PlanVersion、RuleIssue | PlanCandidate 建议携带完整方案键、有效约束、候选课程、UNKNOWN 或无解说明 |
| 组员5 | ChatTurnRequest/Response、StudentProfile、Memory、PlanVersion | 现有 Vue 使用 JS，无既有 TS 类型。参考 OpenAPI 生成 HTTP 类型，领域类型使用 JSON Schema。确认错误与澄清展示 |

四组人工确认均为 PENDING，反馈入口见 [契约确认表](member3/D01-contract-confirmation.md)。新增字段优先可选。重命名、改变类型或必填规则、收紧已发布输入校验、改变枚举语义、HTTP 状态或归属规则均须相关成员确认后方可正式冻结和交付给下游。迁移期优先保留旧字段或提供明确版本。变更应同步更新 Pydantic、文档、生成的 Schema、示例和测试。

## 本地验证

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765
```

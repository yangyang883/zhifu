# 组员5｜前端契约

前端使用已实现的 `GET /curricula`、`POST /chat/turn`。开发代理把 `/api` 转发到后端。当前 Vue 消费方案键和响应 message，结构化卡片与完整错误展示待前端确认。记忆或规划的独立接口为 **PROPOSED**。

| 方向 | 必填 | 可选规则 |
| --- | --- | --- |
| 前端发送 ChatTurnRequest | message 非空字符串 | session_id 可空字符串，D01 仅回显。curriculum 可空，为完整五字段 CurriculumKey 或部分 CurriculumSelector。禁止发送 student_id、profile |
| 前端读方案目录 | 每个键含 cohort（2024 或 2025）、major_code、program_track、curriculum_id、curriculum_version（非空字符串） | 目录为数组。完整键字段不可空 |
| 前端读 ChatTurnResponse | request_id 非空字符串，status 为 mock、clarify、error，curriculum 字段必填但可为 null，coverage 固定 PENDING，message 字符串 | session_id、student_id、clarification 可空字符串。intent、profile、plan、error 为各自可空模型。plans 为字符串数组，issues、state_delta、memory_candidates 为对应模型数组，均默认空且不可为 null。source 默认 mock，不可为 null |
| 错误详情 ErrorDetail | code 错误码、message 非空字符串 | 仅作为 ChatTurnResponse.error，业务澄清或 422 时必填 |
| Memory | memory_id、student_id、content 为非空字符串，category 为 long_term、current_plan、fact、simulation，source 为 mock、qwen、user、system，created_at 为 ISO 8601 日期时间 | status 默认 pending，可为 confirmed 或 deleted。curriculum 可空，fact 必须绑定完整键。Mock 或 simulation 不能为 confirmed |

<!-- model: ChatTurnRequest -->
```json
{"message":"模拟请求","curriculum":{"cohort":2024,"major_code":"DEMO-CS","program_track":"standard","curriculum_id":"demo-cs-2024","curriculum_version":"mock-v1"},"session_id":null}
```

<!-- model: ChatTurnResponse -->
```json
{"request_id":"1dbbfc65-b6e5-4899-af15-375ca0d9e716","session_id":null,"student_id":null,"status":"mock","curriculum":{"cohort":2024,"major_code":"DEMO-CS","program_track":"standard","curriculum_id":"demo-cs-2024","curriculum_version":"mock-v1"},"coverage":"PENDING","message":"已收到消息。当前使用演示数据，暂无学分核算或规划结果。","plans":[],"issues":[],"intent":null,"state_delta":[],"profile":null,"memory_candidates":[],"plan":null,"clarification":null,"error":null,"source":"mock"}
```

<!-- model: ChatTurnResponse -->
```json
{"request_id":"7efef40d-0eb9-400f-83aa-d3f5ee7730a9","status":"clarify","curriculum":null,"coverage":"PENDING","message":"请选择培养方向后再继续。","clarification":"请选择培养方向后再继续。","error":{"code":"PROGRAM_TRACK_REQUIRED","message":"请选择培养方向后再继续。"},"source":"mock"}
```

<!-- model: ChatTurnResponse -->
```json
{"request_id":"7b016bfa-882e-44e2-aa42-44ed104e50e2","status":"error","curriculum":null,"coverage":"PENDING","message":"请求格式不合法，请检查 message 和培养方案字段。","error":{"code":"INVALID_REQUEST","message":"请求格式不合法。"},"source":"mock"}
```

<!-- model: Memory -->
```json
{"memory_id":"mock-memory","student_id":"mock-student","category":"long_term","content":"模拟偏好","status":"pending","source":"mock","curriculum":null,"created_at":"2026-12-04T00:00:00Z"}
```

HTTP 200 可为 mock 或 clarify。澄清详情使用 CURRICULUM_REQUIRED、CURRICULUM_AMBIGUOUS、CURRICULUM_NOT_FOUND、CURRICULUM_MISMATCH 或 PROGRAM_TRACK_REQUIRED。HTTP 422 使用 status=error 与 INVALID_REQUEST。澄清和错误响应的 curriculum 为 null。保留 plans、issues 的现有字段名和类型，前端选项使用五字段组合键。

见 [路由](../../../backend/app/main.py)、[Pydantic 模型](../../../backend/app/contracts/v3.py)、[OpenAPI](../../../artifacts/d01-review/openapi.json)、[Vue](../../../frontend/src/views/Workbench.vue)、[代理配置](../../../frontend/vite.config.js)、[实测响应](../../../artifacts/d01-review/http-results.json)。

## ACK

**PENDING**。请组员5确认选择器、会话回显、澄清与错误展示、列表兼容及 Memory/PlanVersion 的展示需要。在本节填写姓名、日期、审核 SHA、确认范围、异议及证据，并同步至 [团队确认单](../../member3/D01-contract-confirmation.md)。浏览器界面回归尚未执行。

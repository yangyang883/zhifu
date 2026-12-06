# 组员1｜AI 契约

现行交接以 [RC4 公共契约](../../contracts-v3.md) 为准。AI 消费后端构造的上下文，输出结构化意图和可选的待确认提案。请对照 RC4 Schema 复验语义投影、作用域和规划版本。

## 历史 D01 交接及原审核语境

后端生产 `ChatContext`，AI 消费该上下文并生产 `IntentResult`。两个模型和 `StateDelta` 已实现。AI 调用入口、Provider 签名及错误码字典均为 **PROPOSED**。当前 Mock 路由不调用 AI。

| 方向 | 必填 | 可省略或为空 |
| --- | --- | --- |
| 接收 ChatContext | request_id 非空字符串 | session_id 非空字符串、profile StudentProfile、curriculum CurriculumKey，均可省略或为 null。profile 和 curriculum 同时非空时必须匹配已绑定的完整键 |
| 返回 IntentResult | intent_type 枚举，source 为 mock 或 qwen，prompt_version 非空字符串 | entities 为字符串映射，constraints 为字符串数组，state_delta 为 StateDelta 数组，均默认空且不可为 null。needs_clarification 为布尔值，默认 false 且不可为 null。clarification_question、error_code 为可空非空字符串 |
| StateDelta 元素 | operation 为 ADD、REMOVE、UPDATE、CLARIFY | target、value、expected_version 可空。前三种操作必须有 `constraints.*` 或 `preferences.*` 路径。ADD/UPDATE 需要非 null JSON 值，REMOVE 的值须省略或为 null。CLARIFY 三个可选字段须省略或为 null。版本若给出须为严格非负整数 |

意图枚举为 PROFILE_SETUP、COURSE_QUERY、CREDIT_AUDIT、PLAN_CREATE、PLAN_UPDATE、PREFERENCE_UPDATE、SCENARIO_SIMULATION、CLARIFY。

<!-- model: ChatContext -->
```json
{"request_id":"handoff-ai-001","session_id":null,"profile":null,"curriculum":null}
```

<!-- model: IntentResult -->
```json
{"intent_type":"CLARIFY","source":"mock","prompt_version":"mock-v1","entities":{},"constraints":[],"state_delta":[],"needs_clarification":true,"clarification_question":"请补充培养方向。","error_code":null}
```

澄清标记和问题必须一致，CLARIFY 必须提问。含错误、需澄清或模拟的意图只允许无变更或 CLARIFY 操作。AI 的 error_code 是可空字符串，字典及其到 HTTP ErrorDetail 的映射待讨论。当前 Mock 响应只接受同源 mock 意图。

保留上下文字段、意图枚举、来源、Prompt 版本及 StateDelta 路径约定，修改须由组员1和组员3确认。实现见 [模型和验证器](../../../backend/app/contracts/v3.py)、[领域 Schema](../../../artifacts/d01-review/contracts-schema.json)。

## ACK

**PENDING**。请组员1确认意图枚举、上下文来源、状态目标、Prompt 版本格式、错误分类、追踪 ID 和旧草稿留存需求。在本节记录姓名、日期、审核 SHA、确认范围、异议及证据，并同步至 [团队确认单](../../member3/D01-contract-confirmation.md)。

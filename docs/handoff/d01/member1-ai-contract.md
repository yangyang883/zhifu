# 组员1｜AI 契约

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

## 确认记录（结论：CHANGE_REQUIRED）

> 本节即组员3 原定的 `ACK` 反馈位置。**本节结论不是 ACK**：契约未通过，需协商后重新提交确认。

**确认结论：CHANGE_REQUIRED**（部分可接受，意图层需协商后冻结）

| 项 | 内容 |
| --- | --- |
| 审核人 | 组员1（AI + RAG） |
| 日期 | 2026-12-04 |
| 审核 SHA | `f36376e`（代码基线 `37c8452`），分支 `feature/member3-d01-contracts` |
| 审核范围 | `backend/app/contracts/v3.py`、`docs/contracts-v3.md`、本交接页、[D01 确认单](../../member3/D01-contract-confirmation.md) 组员1 节 |
| 证据 | [契约边界探测输出](../../../artifacts/member1-d01/contract-probe.txt)（24 项）、本机 `pytest -q` 结果 |

### 逐项可接受（局部 ACK，整体结论仍为 CHANGE_REQUIRED）

`CurriculumKey` 五字段与匹配语义（多义必须追问、不得默认选择、已知冲突返回 MISMATCH）；六个澄清/错误码；澄清与错误态禁止携带可执行变更；`CLARIFY` 不得锁方案键；`ADD`/`UPDATE` 值非 null、`REMOVE` 无值、`expected_version` 严格非负；`Memory` 的 fact 必须绑方案、mock/simulation 不得 confirmed、候选必须 pending；响应内 profile/plan/memory 必须与学生与方案同域。

### 异议（CHANGE_REQUIRED）

下列各项均为实测拒绝行为，非推断。C1–C7 会直接阻断本人 D2 起的开发。

| 编号 | 冲突字段 | 现状（实测） | 影响 | 建议 |
| --- | --- | --- | --- | --- |
| C1 | `IntentResult.intent_type` | 仅 8 值；`CONFIRM_PLAN`、`ROLLBACK_PLAN`、`CONFIRM_MEMORY`、`DELETE_MEMORY`、`SWITCH_CURRICULUM` 均被拒 | 十天清单 D5 要求本人解析记忆确认/删除，D1 要求切换方案先澄清，当前无枚举可产出 | 补齐为 12 值；若确定这些不由 AI 产出，需书面写明由哪一层令其发生 |
| C2 | `entities: dict[str, str]` | `target_credits=16`、`course_codes=[...]`、`avoid_early=True` 全部被拒（只收字符串） | 学分目标、课程代码列表、布尔偏好无处承载，只能拼字符串再由下游反解 | 改 `dict[str, JsonValue]`，或改用结构化对象承载实体 |
| C3 | `constraints: list[str]` | 结构化约束对象被拒；无键、无值、无作用域 | 无法区分「本轮约束 / 长期偏好 / 事实」，与 M3 隔离要求冲突，且与 `state_delta` 路径双轨重复 | 结构化为 `{key, action, params, scope}`；或明确 `constraints` 仅存自然语言原文，结构化只走 `state_delta` |
| C4 | `IntentResult` 溯源字段 | `request_id`、`confidence`、`status`、`model` 均被 `extra="forbid"` 拒绝 | D9 需逐条对齐意图与轮次、C11 需 model + prompt_version + request_id 可核查 | 增 `request_id`（必填）、`model`（仅 `source=qwen`）、`confidence`（可空）、`status`（ok/needs_clarification/error） |
| C5 | `ChatContext` 多轮上下文 | `recent_turns`、`pending_clarification`、`turn_index` 均被拒 | D3/D4 的「这门课 / 刚才方案 / 改回去」指代与澄清续接没有输入通道；文档同时声明 D01 不建持久会话 | 增可选 `recent_turns` 与 `pending_clarification`，并约定由 Orchestrator 在 D4 前供数 |
| C6 | `StateDelta` 路径与操作 | 正则仅允许 `constraints.*` / `preferences.*`，`identity.*`、`goal.*`、`memory.*` 被拒；`operation` 无 `CONFIRM`/`DELETE` | `UPDATE_GOAL`、切换方案、记忆确认/删除均无法表达 | 路径扩为 `identity`/`goal`/`constraints`/`preferences`/`memory`；操作补 `CONFIRM`、`DELETE` |
| C7 | `coverage` / `source` / `status` | `coverage="VERIFIED"`、`source="qwen"`、`status="ok"` 全被拒；顶层无 `prompt_version` | D7 真实 Qwen 成功后仍只能写 `status=mock, source=mock`，直接违反 D7/D10「真实与 Mock 不得混淆」 | 三处枚举一次定全：`coverage` 四值、`source` 为 `mock|qwen`、`status` 增成功态；顶层补 `prompt_version` |
| C8 | `RuleIssue` | 缺 `source_ref`、`verified_at`、`unknown_reason`（均被拒） | D6 grounded 解释引不到来源，EvidenceGuard 证据链断开 | 补上述三字段，至少 `source_ref` 与 `verified_at` |
| C9 | `IntentResult.error_code` | 自由字符串，AI 错误码到 HTTP `ErrorDetail` 的映射仍是 PROPOSED | 真实 Qwen 的 JSON 解析失败、超时、无凭据无法分类上报 | 出一张映射表；本人已有 `E-QWEN-*`、`E-SCHEMA-*`、`E-RAG-*` 共 20 个码可对齐 |
| C10 | 快照可复现性 | 本机 FastAPI 0.165.0 + Pydantic 2.14.4 生成的 OpenAPI 与 `artifacts/d01-review/openapi.json` 不一致，差异为 `IntentResult-Input`/`IntentResult-Output` 子模型拆名 | `test_generated_schemas_and_http_examples_match_models` 在他机必红，CI 不可用 | 固定依赖版本（`requirements-dev.txt` 现为宽区间），或改为运行时比对而非快照比对 |

### 测试情况

- 本机 `pytest -q`：**54 passed / 1 failed**。唯一失败为 `test_d01_review.py::test_generated_schemas_and_http_examples_match_models`，根因即 C10 的版本差异，与契约字段语义无关。
- 另执行 24 项边界探测，输出见 [contract-probe.txt](../../../artifacts/member1-d01/contract-probe.txt)；对照组 `intent_type=PLAN_CREATE`、`target=preferences.avoid_early`、`CLARIFY` 带问题三项均正常通过，说明拒绝来自契约定义而非用法错误。
- 未覆盖：真实 Qwen 调用（D01 不接 AI）、`/chat/turn` 的 AI 链路、浏览器与前端类型（属组员5）。

### 待答复与旧草稿处置

1. C1–C10 请逐条给出「采纳 / 驳回 + 理由」，本人按结论在 D2 动工。
2. `coverage` 枚举需与组员2 的 VERIFIED/PARTIAL/PENDING 字典对齐后再定。
3. 旧草稿：本人 `feature/member1-d01-intent` 分支（`ai/intent_schema.py` 的 `intent-v1` 12 类操作、`ai/errors.py` 错误码、`ai/mock_intents.json`、`ai/fixtures/cohort-switch.json`）**尚未推送 origin**，`3f91681` 不可达树中的同名文件不需恢复，以该分支为准。是否在本次确认后一并推送，待组员3 与本人确认。

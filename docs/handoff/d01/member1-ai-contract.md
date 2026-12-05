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
| 复核时点 | 2026-12-05，契约更新至 `b77858b`（新增 `CoverageStatus`、`CreditAuditResult`） |
| 复核证据 | [b77858b 契约探测](../../../artifacts/member1-d01/contract-probe-b77858b.txt)（38 项）、[b77858b 全量测试](../../../artifacts/member1-d01/pytest-b77858b.txt)（61 passed / 1 failed） |
| 复核结论 | 结论仍为 **CHANGE_REQUIRED**：C1–C6、C9、C10 未变；C7 未接入响应层；C8 仅部分缓解；新增 C11。详见下方决策单 |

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
3. 旧草稿：本人 `feature/member1-d01-intent` 分支（`ai/intent_schema.py` 的 `intent-v1` 12 类操作、`ai/errors.py` 错误码、`ai/mock_intents.json`、`ai/fixtures/cohort-switch.json`）**尚未推送 origin**，`3f91681` 不可达树中的同名文件不需恢复，以该分支为准。**已推送**：`feature/member1-d01-ai`（`f9b9bb5`，2026-12-04，基线 `f36376e`）与 `review/member1-d01-contracts`（`118aa42`），本条不再待确认。

## 决策单（C1–C11，请逐条勾选 A 或 B）

**复核对象**：`feature/member3-d01-contracts` @ `b77858b`（2026-12-04 21:49）

**依据**：[b77858b 契约探测](../../../artifacts/member1-d01/contract-probe-b77858b.txt)（38 项，34 项拒绝、4 项对照）｜[b77858b 全量测试](../../../artifacts/member1-d01/pytest-b77858b.txt)（61 passed / 1 failed）

**答复方式**：每条回 `C1=A` 或 `C1=B`，附一句理由即可；若另有折中方案，直接写在后面。以下「现状」均为实测拒绝行为，非推断。

### 与 12-04 复核的差异

| 编号 | `f36376e` 时 | `b77858b` 现状 |
| --- | --- | --- |
| C1–C6 | 未解决 | **仍未解决**，拒绝行为与上次逐字一致 |
| C7 | 未解决 | **更差**：新增 `CoverageStatus` 三值，但响应层 `coverage` 仍硬编码 `Literal["PENDING"]`、`source` 仍 `Literal["mock"]`、`status` 仍无成功态。故拆为 C7（响应层能力）与 C11（双枚举）两条 |
| C8 | 未解决 | **部分缓解**：`CreditAuditResult.evidence_refs` 提供汇总级证据；`RuleIssue` 本身仍只有 `rule_id/status/message` |
| C9 | 未解决 | 未变，`ErrorCode` 仍 6 值，全为请求/方案类 |
| C10 | 未解决 | 未变，`pytest` 仍 1 failed（同一测试、同一根因） |
| C11 | — | 新增：同一 `coverage` 语义存在两个取值域 |

### C1 · 意图枚举 8 → 12

| 项 | 内容 |
| --- | --- |
| 现状 | `intent_type` 仅 8 值；`CONFIRM_PLAN`、`ROLLBACK_PLAN`、`CONFIRM_MEMORY`、`DELETE_MEMORY`、`SWITCH_CURRICULUM` 实测全部拒绝 |
| 方案 A（推荐） | 补齐为 12 值。理由：这 5 类都是用户原话的直接语义（「就这个」「改回去」「记住了」「忘掉」「换 2025 级」），AI 不产出则无任何一层能拿到结构化意图 |
| 方案 B | 保持 8 值，由 MemoryGuard 用规则从原始文本识别这 5 类 |
| 选 B 的后果 | 需另写一套文本匹配逻辑；「改回去」这类指代即便规则也依赖轮次上下文（见 C5）；AI 与规则两套判别会漂移，D5 判据「这次→不写长期、以后→待确认」无法稳定通过 |
| 答复 | ☐ A　☐ B |

### C2 · `entities` 容器类型

| 项 | 内容 |
| --- | --- |
| 现状 | 声明 `dict[str, str]`；`target_credits=16`、`course_codes=["ECON101"]`、`avoid_early=True` 均报 `Input should be a valid string` |
| 方案 A（推荐） | 改 `dict[str, JsonValue]`，同时把键名白名单（`ENTITY_KEYS`）写入 `artifacts/d01-review/contracts-schema.json`，防止退化成任意 JSON 垃圾桶 |
| 方案 B | 保持 `str`，结构化值由 AI 侧 JSON 字符串化后塞入 |
| 选 B 的后果 | 本人已按其实现（`to_v3._flatten_identity` 对 `identity_candidates`/`goal` 做 `json.dumps`），代价是：下游每次 `json.loads`；契约层无法校验形状；`"16"` 与 `16` 比较会出错；前端 TS 只能声明 `string` |
| 答复 | ☐ A　☐ B |

### C3 · `constraints` 容器类型与作用域

| 项 | 内容 |
| --- | --- |
| 现状 | 声明 `list[str]`；结构化对象报 `Input should be a valid string @ constraints.0`；无键、无值、无作用域 |
| 方案 A（推荐） | 结构化为 `{key, action, params, scope}`，`scope` ∈ `turn`/`long_term`/`fact`；并写明分工：`constraints` 是本轮解析出的约束意图（不落库），`state_delta` 是待落库的变更，二者不重复 |
| 方案 B | `constraints` 保留 `list[str]` 仅存自然语言原文，结构化只走 `state_delta` |
| 选 B 的后果 | 与 M3「本轮/长期/事实隔离」直接冲突——本轮约束与长期偏好都是字符串，无法区分；且 `state_delta` 路径不含 `goal`/`memory`（见 C6），「本轮」无处落地 |
| 答复 | ☐ A　☐ B |

### C4 · `IntentResult` 溯源字段

| 项 | 内容 |
| --- | --- |
| 现状 | `request_id`、`model`、`confidence`、`status` 均被 `extra="forbid"` 拒绝 |
| 方案 A（推荐） | 只加三个：`request_id` 必填、`model`（`source=qwen` 时必填、mock 时省略）、`confidence` 可空且 `[0,1]`；**不加 `status`**。理由：`status` 与 `needs_clarification`+`error_code` 表达同一件事，v3 已有校验器强制二者一致，再加 `status` 会出现第四种可能不一致 |
| 方案 B | 四个全加（含 `status`） |
| 选 B 的后果 | 多一个冗余字段；若 `status` 与 `needs_clarification` 不一致，需在校验器再写一条互斥规则，维护成本转移到契约层 |
| 备注 | 本条**撤回**本人 12-04 版对 `status` 的建议，理由同上（减少同一语义的多源表达） |
| 答复 | ☐ A　☐ B |

### C5 · `ChatContext` 多轮输入

| 项 | 内容 |
| --- | --- |
| 现状 | 字段仅 `request_id`/`session_id`/`profile`/`curriculum`；`recent_turns`、`pending_clarification`、`turn_index` 全部拒绝 |
| 方案 A（推荐） | 增 `recent_turns: list[{role, text, turn_index}]` 与 `pending_clarification: {field, question}`，均可选；约定由 Orchestrator 供数，D01 不建持久会话 |
| 方案 B | 不加，Orchestrator 每次把历史压成一段文本拼进 `message` |
| 选 B 的后果 | 「这门课」在多课程轮次中歧义不可解；D4「连续 6 轮意图与状态预期一致」无轮次标识无法定位；D9 的 40 条×4–8 轮无法按轮切分统计 |
| 答复 | ☐ A　☐ B |

### C6 · `StateDelta` 路径与操作

| 项 | 内容 |
| --- | --- |
| 现状 | `StateTarget` 正则仅 `^(constraints\|preferences)\.…`；`identity.cohort`、`goal.target_credits`、`memory.m-1` 全拒；`operation` 仅 `ADD/REMOVE/UPDATE/CLARIFY`，`CONFIRM`/`DELETE` 拒绝 |
| 方案 A（推荐） | 路径扩为 `identity`/`goal`/`constraints`/`preferences`/`memory` 五类；操作补 `CONFIRM`、`DELETE`，并由校验器限定二者只能作用于 `memory.*` |
| 方案 B | 路径不动，另设 `memory_action` 独立字段承载记忆确认/删除 |
| 选 B 的后果 | `goal` 变更仍无处表达，而 `UPDATE_GOAL` 是 D2 必须交付的四类意图之一 → **D2 直接完不成**；记忆操作与状态变更分两条链路，事务写入的原子性需另行保证 |
| 答复 | ☐ A　☐ B |

### C7 · 响应层 `coverage` / `source` / `status`

| 项 | 内容 |
| --- | --- |
| 现状 | `coverage` = `Literal["PENDING"]`、`source` = `Literal["mock"]`、`status` ∈ `mock/clarify/error`、顶层无 `prompt_version`；`coverage="VERIFIED"`、`source="qwen"`、`status="ok"` 三项实测全拒 |
| 方案 A（推荐） | `coverage` 改用 `CoverageStatus`；`source` 改 `Literal["mock","qwen"]`；`status` 增 `"ok"`；顶层加 `prompt_version`（必填）与 `model`（可选） |
| 方案 B | 响应模型不动，真实 Qwen 结果另走内部端点，`ChatTurnResponse` 只服务 Mock |
| 选 B 的后果 | D7 判据「`source=qwen` 可查 model/prompt_version/request_id」与 D10「真实与 Mock 不得混淆、至少 1 套真实路径 PASS」均无法落地，只能交 `BLOCKED`。**这是 11 条里唯一会让 D7/D10 直接判负的一条** |
| 答复 | ☐ A　☐ B |

### C8 · `RuleIssue` 证据字段

| 项 | 内容 |
| --- | --- |
| 现状 | `RuleIssue` 仅 `rule_id`/`status`/`message`，三个证据字段全拒；`CreditAuditResult` 已有 `evidence_refs`/`unknown_reason`/`audited_at`（汇总级） |
| 方案 A（推荐） | `RuleIssue` 加 `source_ref`（可空）、`verified_at`（可空）、`unknown_reason`（`UNKNOWN` 时必填，校验器强制）。建议分两步：本次先加可空字段（不破坏现有构造），D6 前再收紧 |
| 方案 B | 证据只挂 `CreditAuditResult.evidence_refs`，规则级不挂 |
| 选 B 的后果 | D6 要求「每条解释的规则引用必须匹配当前 cohort 与方案版本」，汇总级 `evidence_refs` 无法回答「这条 PASS 依据哪一节」；我只能把来源字符串写进解释文本，等于绕开契约 |
| 答复 | ☐ A　☐ B |

### C9 · AI 错误码与 HTTP 映射

| 项 | 内容 |
| --- | --- |
| 现状 | `ErrorCode` 仍 6 值，全为请求/方案类；AI 侧 20 个码无落点，映射仍 `PROPOSED` |
| 方案 A（推荐） | 扩 `ErrorCode`（或增设 `ai_error_code` 字段）并采纳下方映射表；AI 码保留自身命名，映射在后端一层完成 |
| 方案 B | AI 码不进公共契约，只写后端日志 |
| 选 B 的后果 | 真实调用失败时前端只能显示统一「服务不可用」，D7 的 `BLOCKED` 无法归因到「超时／JSON 坏／无凭据」，评测报告无法区分失败原因 |
| 答复 | ☐ A　☐ B |

方案 A 的映射建议（节选，完整 20 条见 `ai/errors.py`）：

| AI 错误码 | 建议 HTTP | 响应表达 | 可重试 |
| --- | --- | --- | --- |
| `E-QWEN-NO-CREDENTIAL` | 503 | `error.code=SERVICE_UNAVAILABLE` | 否 |
| `E-QWEN-TIMEOUT` | 504 | `GATEWAY_TIMEOUT` | 是 |
| `E-QWEN-HTTP` | 502 | `UPSTREAM_ERROR` | 是（≤2 次） |
| `E-QWEN-INVALID-JSON`／`E-QWEN-EMPTY-RESPONSE` | 502 | `UPSTREAM_ERROR` | 否（不猜内容） |
| `E-SCHEMA-INVALID`／`E-SCHEMA-UNKNOWN-FIELD`／`E-UNKNOWN-OPERATION` | 422 | `INVALID_REQUEST` | 否 |
| `E-PARSE-FAILED`／`E-INTENT-UNPARSEABLE`／`E-REPAIR-FAILED` | 200 | `status=clarify` + `clarification` | — |
| `E-AMBIGUOUS-INPUT`／`E-CURRICULUM-AMBIGUOUS`／`E-PROGRAM-TRACK-REQUIRED` | 200 | `status=clarify` | — |
| `E-SCOPE-VIOLATION` | 403 | `FORBIDDEN` | 否 |
| `E-CROSS-CURRICULUM`／`E-CURRICULUM-UNAVAILABLE` | 409 | `CONFLICT` | 否 |
| `E-RAG-INDEX-MISSING`／`E-RAG-EMBEDDING-UNAVAILABLE` | 200 | 降级为无 RAG 路径，`coverage=PENDING` | 否 |

### C10 · 快照可复现性

| 项 | 内容 |
| --- | --- |
| 现状 | 本机 fastapi 0.165.0 + pydantic 2.14.4 下 `test_generated_schemas_and_http_examples_match_models` 失败，差异为 `IntentResult-Input`/`IntentResult-Output` 子模型拆名；`requirements-dev.txt` 为宽区间 |
| 方案 A（推荐） | 锁精确版本（`fastapi==`、`pydantic==`、`pytest==`），CI 与本地同版本；**同时**把快照比对放宽到结构级（字段集合、必填性、枚举值、`$defs` 关键节点），不比全文 |
| 方案 B | 只锁版本 |
| 选 B 的后果 | 任何依赖升级都会让 CI 红，且无法区分「版本差异」与「字段回归」；只放宽不锁版本则可能漏掉字段级回归 |
| 答复 | ☐ A　☐ B |

### C11 · 同一语义双枚举（新增）

| 项 | 内容 |
| --- | --- |
| 现状 | `CoverageStatus` = `VERIFIED/PARTIAL/PENDING` 供 `CreditAuditResult` 使用；`ChatTurnResponse.coverage` 仍为 `Literal["PENDING"]`。实测「审计 VERIFIED 想进响应」被拒 |
| 方案 A（推荐） | 单一来源：`ChatTurnResponse.coverage` 改为引用 `CoverageStatus`，删除字面量 |
| 方案 B | 保留两份，在 `docs/contracts-v3.md` 写明「响应层 `PENDING`=未审计；审计层三值=审计结果」 |
| 选 B 的后果 | 最典型的坏状态是「审计已 VERIFIED 但响应只能是 PENDING」，前端无法判断该显示「已验证」还是「待核实」——正是项目书禁止的「把 UNKNOWN 说成 PASS」的镜像错误 |
| 答复 | ☐ A　☐ B |

### 阻塞关系与最晚答复时间

| 编号 | 阻塞什么 | 最晚 |
| --- | --- | --- |
| C1、C2、C3、C6 | D2 的 Prompt 输出形状与 5 条跨专业 Mock（不确定就只能写语义、不能定稿字段） | **今天 18:00** |
| C7 | D7、D10 的真实性证据链；也决定今天能否按「真实路径」排期 | **今天 18:00**（只需表态 A/B） |
| C5 | D3、D4 的多轮指代与澄清续接 | **今天 18:00**（只需表态 A/B） |
| C4 | D9 逐轮对齐 | D3 前 |
| C8 | D6 解释可追溯 | D5 前 |
| C9 | D7 失败归因 | D6 前 |
| C10 | CI 可用性（不阻塞功能，但会让其他人的 PR 一起红） | 本周内 |

### 「最终契约版本」的兼容性验证口径（请确认）

组员3 要求「针对最终契约版本重新验证 AI 模块兼容性」。我按以下口径执行，请书面确认或修正：

1. 请你给出冻结版本的 **commit SHA 或 tag**。「最终版本」目前没有可指向的对象，`b77858b` 仍在收口中，不能作为验证靶子。
2. 我以该 SHA 为准 `git rebase` `feature/member1-d01-ai`，不新建并行分支。
3. 重跑 `ai/adapters/to_v3.py` 投影，统计 `losses` 条数与所属编号（当前 6 份 Mock 的损失集中在 C3/C4/C5/C6）。
4. 重跑全量 `pytest`，记录 passed/failed。
5. 产出 `artifacts/member1-d01/compat-<SHA>.md`：逐条列投影损失、对应契约编号、是否影响 D2–D7 任一判据。
6. 结论只有三种：`COMPATIBLE`（losses 为空，或仅剩不影响判据的项）、`CHANGE_REQUIRED`（附新证据）、`BLOCKED`（依赖未就绪）。
7. **在拿到冻结 SHA 前，`feature/member1-d01-ai` 不声称「兼容最终契约」**，README 与交付记录中也按 `f36376e` 基线标注。

### 不受契约影响、可立即推进的部分

D2 中以下内容不依赖 C1–C11 的结论，本人可并行完成，不会因契约变更返工：

- `ai/prompts/pathpilot_v1.py` 的版本化骨架（`PROMPT_VERSION` 常量、system/user 模板分离、可回带 `prompt_version`）
- 4 类意图的语义定义与判别示例（产出形状待 C2/C3 定）
- 3 条澄清话术（培养方向缺失、年级不明、同名专业跨届冲突）
- 5 条跨专业 Mock 的**场景与语义**（如「2024 级金融学」要求替换数学课）
- 跨专业禁令的可执行检查：输出中不得出现非当前 `curriculum_id` 的课程代码

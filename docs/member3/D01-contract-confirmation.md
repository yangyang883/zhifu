# D01 团队契约确认单

公共契约正式冻结状态为 **PENDING**。下表的实现状态依据仓库和测试，人工确认另列。当前没有组员 ACK。

| 状态 | 条件 |
| --- | --- |
| PROPOSED | 已提交字段或语义草案 |
| IMPLEMENTED | 已写入 Pydantic 模型或服务 |
| VALIDATED | 已通过相关自动化或真实 HTTP 检查 |
| ACKNOWLEDGED | 相关成员核对指定版本并留下可查的确认记录 |
| FROZEN | 相关成员确认后，由契约维护人记录冻结版本及证据 |

`?` 表示可省略或为 null。无标记字段必填，另有明确默认值的除外。领域模型见 [领域 Schema](../../artifacts/d01-review/contracts-schema.json)，HTTP 模型见 [OpenAPI](../../artifacts/d01-review/openapi.json)。下列标注“摘录”的示例仅展示相关字段。

## 组员1

| 交接项 | 字段和类型 | 生产者 → 消费者 | Schema 和状态 |
| --- | --- | --- | --- |
| ChatContext | request_id 字符串，session_id? 字符串，profile? StudentProfile，curriculum? CurriculumKey | 后端 → AI | 领域 ChatContext，VALIDATED，人工 CHANGE_REQUIRED |
| IntentResult | intent_type 枚举，source 为 mock 或 qwen，prompt_version 字符串。entities、constraints、state_delta 默认空，needs_clarification 默认 false，clarification_question? 和 error_code? 为字符串 | AI → 后端 | 领域 IntentResult，VALIDATED，人工 CHANGE_REQUIRED |
| 意图和错误分类 | 八类枚举见领域 Schema。error_code 可空，AI 错误字典及到 HTTP 错误的映射待确认 | AI → 后端 | 意图枚举 IMPLEMENTED，错误字典 PROPOSED，人工 CHANGE_REQUIRED |

```json
{
  "context": {"request_id": "mock-review", "session_id": null},
  "intent": {
    "intent_type": "CLARIFY",
    "needs_clarification": true,
    "clarification_question": "请补充培养方向。",
    "source": "mock",
    "prompt_version": "mock-v1",
    "error_code": null
  }
}
```

负责人反馈位置。组员1在本节下方填写所核对的提交 SHA、确认或异议、测试证据链接。

**组员1 反馈（2026-12-04，审核 SHA `f36376e`）：CHANGE_REQUIRED。**
`ChatContext`、`IntentResult`、`StateDelta` 三个模型共 10 项异议，C1–C7 阻断本人 D2 起开发。要点：意图枚举缺 `CONFIRM_MEMORY`/`DELETE_MEMORY`/`CONFIRM_PLAN`/`ROLLBACK_PLAN`/`SWITCH_CURRICULUM`；`entities` 只收字符串、`constraints` 无结构；`IntentResult` 缺 `request_id`/`model`/`confidence`/`status`；`ChatContext` 无多轮上下文与待澄清字段；`StateDelta` 路径不含 `identity`/`goal`/`memory`，操作无 `CONFIRM`/`DELETE`；`coverage`/`source`/`status` 锁死在 mock 态，D7 真实 Qwen 无法标注。测试：本机 `pytest` 54 passed / 1 failed（OpenAPI 快照跨环境不一致，见 C10）。可 ACK 部分（方案键、澄清错误码、变更禁令、记忆待确认）已确认。详见 [AI 契约确认记录](../handoff/d01/member1-ai-contract.md#确认记录结论change_required) 与 [探测证据](../../artifacts/member1-d01/contract-probe.txt)。

**组员1 复核（2026-12-05，审核 SHA `b77858b`）：结论仍为 CHANGE_REQUIRED，已提交决策单。**
`b77858b` 新增 `CoverageStatus` 与 `CreditAuditResult`，但 C1–C6、C9、C10 未变，C7 因响应层未接入而仍阻断 D7/D10，C8 仅部分缓解；新增 C11（同一 `coverage` 语义存在审计层三值与响应层单值两个取值域）。已按「方案 A／B + 推荐项 + 后果」整理 C1–C11 决策单，C1/C2/C3/C6/C7/C5 需今日表态。测试：本机 `pytest` 61 passed / 1 failed（同一 C10 根因）。另请组员3 对「最终契约版本」给出冻结 commit SHA 或 tag，本人按该 SHA 做兼容性验证；在此之前 `feature/member1-d01-ai` 不声称兼容最终契约。详见 [member1-ai-contract.md 的「决策单（C1–C11）」节](../handoff/d01/member1-ai-contract.md) 与 [b77858b 探测证据](../../artifacts/member1-d01/contract-probe-b77858b.txt)。

## 组员2

| 交接项 | 字段和类型 | 生产者 → 消费者 | Schema 和状态 |
| --- | --- | --- | --- |
| CurriculumKey | cohort 为 2024 或 2025。major_code、program_track、curriculum_id、curriculum_version 为非空字符串。完整键均必填 | 方案目录 → 后端、审核、规划 | 领域 CurriculumKey，VALIDATED，人工 PENDING |
| RuleIssue | rule_id、message 字符串，status 为 PASS、FAIL 或 UNKNOWN，均必填 | 规则或审核 → 后端、规划、前端 | 领域 RuleIssue，IMPLEMENTED，人工 PENDING |
| 方向编码和数据状态 | 无方向候选暂用 `none`，部分选择中可空方向。覆盖枚举 VERIFIED、PARTIAL、PENDING，Mock 只允许 PENDING | 方案目录 → 后端、审核 | 领域 CurriculumKey、CurriculumSelector、ChatTurnResponse。隔离 VALIDATED，正式字典 PROPOSED，人工 PENDING |
| CreditAuditResult | 草案要求 curriculum 全键、rule_issues 数组、coverage 枚举。unknown_reason? 与来源证据字段待确认 | 学分审核 → 后端、规划 | 暂无领域模型，依赖 CurriculumKey 和 RuleIssue，PROPOSED，人工 PENDING |

```json
{
  "curriculum": {"cohort": 2024, "major_code": "MOCK-A", "program_track": "none", "curriculum_id": "mock-a", "curriculum_version": "mock-v1"},
  "rule_issues": [{"rule_id": "mock-rule", "status": "UNKNOWN", "message": "演示数据缺失"}],
  "coverage": "PENDING",
  "unknown_reason": "演示数据缺失"
}
```

负责人反馈位置。组员2在本节下方填写所核对的提交 SHA、方向字典和数据状态反馈。当前无反馈。

## 组员4

| 交接项 | 字段和类型 | 生产者 → 消费者 | Schema 和状态 |
| --- | --- | --- | --- |
| PlanVersion | plan_id、student_id 字符串，curriculum 完整键，version 正整数，status 为 draft、confirmed、superseded、simulation，created_at 日期时间，均必填 | 后端 → 规划、前端 | 领域 PlanVersion，VALIDATED，人工 PENDING |
| PlanCandidate、约束及无解 | 草案要求 curriculum 完整键、constraints 结构化数组、candidate_courses 课程标识数组。unknown_reason? 和 infeasible_reason? 字符串，两者是否互斥待确认 | 规划 → 后端 | 暂无 PlanCandidate Schema。对齐 PlanVersion 和 RuleIssue，PROPOSED，人工 PENDING |

```json
{
  "curriculum": {"cohort": 2024, "major_code": "MOCK-A", "program_track": "none", "curriculum_id": "mock-a", "curriculum_version": "mock-v1"},
  "constraints": [],
  "candidate_courses": [],
  "unknown_reason": "尚无审核结果",
  "infeasible_reason": null
}
```

负责人反馈位置。组员4在本节下方填写所核对的提交 SHA、版本和无解语义反馈。当前无反馈。

## 组员5

| 交接项 | 字段和类型 | 生产者 → 消费者 | Schema 和状态 |
| --- | --- | --- | --- |
| ChatTurnRequest | message 非空字符串，curriculum? 完整键或部分选择，session_id? 字符串 | 前端 → 后端 | OpenAPI ChatTurnRequest，VALIDATED，人工 PENDING |
| ChatTurnResponse、澄清及错误 | request_id、message 字符串，status 为 mock、clarify 或 error，curriculum 必须出现且可空，coverage 为 PENDING，source 默认 mock。clarification? 字符串，error? ErrorDetail，后者 code、message 必填 | 后端 → 前端 | OpenAPI ChatTurnResponse，VALIDATED，人工 PENDING |
| Memory | memory_id、student_id、content 字符串，category 和 source 枚举，created_at 日期时间均必填，status 默认 pending，curriculum? 完整键，fact 须提供 | 后端 → 前端与 MemoryGuard | 领域 Memory，VALIDATED，人工 PENDING |

完整例子见 [正常 Mock、多义澄清、非法输入实测记录](../../artifacts/d01-review/http-results.json)。请求及记忆样例如下。

```json
{
  "request": {"message": "模拟请求", "curriculum": {"program_track": "standard"}},
  "memory": {
    "memory_id": "mock-memory",
    "student_id": "mock-student",
    "category": "long_term",
    "status": "pending",
    "source": "mock",
    "content": "模拟偏好",
    "created_at": "2026-12-04T00:00:00Z"
  }
}
```

负责人反馈位置。组员5在本节下方填写所核对的提交 SHA、字段或展示反馈。当前无反馈。

## 冻结记录

相关成员需填写姓名、日期、对应提交 SHA、具体范围及确认依据。任何异议需记录字段、替代方案和迁移影响。维护人收齐确认后记录冻结版本。影响复合唯一键、身份归属、必填字段、枚举或状态码的变更须重新确认。

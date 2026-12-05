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
| ChatContext | request_id 字符串，session_id? 字符串，profile? StudentProfile，curriculum? CurriculumKey | 后端 → AI | 领域 ChatContext，VALIDATED，人工 PENDING |
| IntentResult | intent_type 枚举，source 为 mock 或 qwen，prompt_version 字符串。entities、constraints、state_delta 默认空，needs_clarification 默认 false，clarification_question? 和 error_code? 为字符串 | AI → 后端 | 领域 IntentResult，VALIDATED，人工 PENDING |
| 意图和错误分类 | 八类枚举见领域 Schema。error_code 可空，AI 错误字典及到 HTTP 错误的映射待确认 | AI → 后端 | 意图枚举 IMPLEMENTED，错误字典 PROPOSED，人工 PENDING |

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

负责人反馈位置。组员1在本节下方填写所核对的提交 SHA、确认或异议、测试证据链接。当前无反馈。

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

### 组员2 反馈

- 姓名/日期：组员2 / 2026-12-04
- 审核版本：`feature/member3-d01-contracts` @ `b77858b`（基线 `f36376e`）
- 证据：[pytest-b77858b.txt](../../../artifacts/member2-d01/pytest-b77858b.txt)、[方向字典草案](../../../artifacts/member2-d01/curriculum_dictionary.proposal.json)

| 交接项 | 结论 | 核对依据 |
| --- | --- | --- |
| CurriculumKey | ACK | 五字段必填非空、cohort 仅 2024/2025，与 `contracts-schema.json` 一致；`test_same_id_conflict_never_falls_back` 覆盖五字段唯一性 |
| RuleIssue | ACK（附建议） | 字段与 PASS/FAIL/UNKNOWN 枚举一致；建议 `rule_id`/`message` 收紧为非空约束，与本文档"不可空"表述对齐 |
| 方向编码和数据状态 | CHANGE_REQUIRED | 隔离实现已验证：`none` 哨兵、未选方向报 `PROGRAM_TRACK_REQUIRED`、不存在报 `CURRICULUM_NOT_FOUND`、Mock coverage 锁定 PENDING。但正式 `major_code`/`program_track` 字典未提供，coverage 的 VERIFIED/PARTIAL 语义无落地定义 |
| CreditAuditResult | 已实现并测试通过，语义待团队 ACK | 新增 `CoverageStatus`（VERIFIED/PARTIAL/PENDING）与 `CreditAuditResult`（`curriculum` 全键必填、`rule_issues` 复用 RuleIssue、`coverage` 必填、`unknown_reason?`、`evidence_refs`、`audited_at?`，含一致性校验），已注册进 schema 生成并重新生成 `contracts-schema.json`，新增 7 个用例 |

**冲突字段**：无实现与契约冲突。`openapi.json` 未随本次改动更新——本机 FastAPI 版本漂移导致 `test_generated_schemas_and_http_examples_match_models` 在干净基线上同样失败，已用 stash 验证为既有环境问题，非本次引入。

**测试情况**：全量 61 passed、1 failed（上述基线 openapi 漂移）；新增 7 个 CreditAuditResult 用例全部通过。

**未验证事项**：① 方向正式字典取值；② coverage 三态语义边界；③ CreditAuditResult 尚未接入 `ChatTurnResponse`（按提案留至 D02）。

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

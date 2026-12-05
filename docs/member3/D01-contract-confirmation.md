# D01 团队契约确认单

## RC1 候选复核

公共契约仍为 BLOCKED。组员1在 `ebfb0bd` 提出 CHANGE_REQUIRED。组长已完成技术决策，四位组员针对候选提交的人工确认仍为 PENDING。组员1提交 compat-SHA.md。组员2复核证据和覆盖状态。组员4复核计划、版本和约束。组员5复核结构化字段、显示及构建。使用 [候选决策及命令](../contracts/C1-C11-decisions.md)，反馈需记录候选 SHA。

公共契约正式冻结状态为 **BLOCKED**。组员1为 CHANGE_REQUIRED，其他相关成员 ACK 仍待记录。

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

组员1已在审查分支提交 **CHANGE_REQUIRED**，反馈来源为 `118aa42`，审查基线为 `f36376e`。整体人工状态为 CHANGE_REQUIRED，局部接受项保存在审查分支。D01.5 实测的六个 AI 样例均不能直接进入公共模型，投影接受五个且均有损。[冲突清单](D01.5-contract-conflicts.md)

## 组员2

| 交接项 | 字段和类型 | 生产者 → 消费者 | Schema 和状态 |
| --- | --- | --- | --- |
| CurriculumKey | cohort 为 2024 或 2025。major_code、program_track、curriculum_id、curriculum_version 为非空字符串。完整键均必填 | 方案目录 → 后端、审核、规划 | 领域 CurriculumKey，VALIDATED，人工 PENDING |
| RuleIssue | rule_id、message 字符串，status 为 PASS、FAIL 或 UNKNOWN，均必填 | 规则或审核 → 后端、规划、前端 | 领域 RuleIssue，IMPLEMENTED，人工 PENDING |
| 方向编码和数据状态 | 无方向候选暂用 `none`，部分选择中可空方向。覆盖枚举 VERIFIED、PARTIAL、PENDING，Mock 只允许 PENDING | 方案目录 → 后端、审核 | 领域 CurriculumKey、CurriculumSelector、ChatTurnResponse。隔离 VALIDATED，正式字典 PROPOSED，人工 PENDING |
| CreditAuditResult | curriculum 全键、coverage 三态必填。rule_issues 和 evidence_refs 默认空，unknown_reason 与 audited_at 可空 | 学分审核 → 后端、规划 | `b77858b` 已实现并测试，来源及归属语义人工 PENDING |

```json
{
  "curriculum": {"cohort": 2024, "major_code": "MOCK-A", "program_track": "none", "curriculum_id": "mock-a", "curriculum_version": "mock-v1"},
  "rule_issues": [{"rule_id": "mock-rule", "status": "UNKNOWN", "message": "演示数据缺失"}],
  "coverage": "PENDING",
  "unknown_reason": "演示数据缺失"
}
```

组员2已提交数据模型。方向字典、方案版本、归属和数据来源仍待本人确认，见 [数据库决策](D02-database-decisions.md)。

## 组员4

| 交接项 | 字段和类型 | 生产者 → 消费者 | Schema 和状态 |
| --- | --- | --- | --- |
| PlanVersion | plan_id、student_id 字符串，curriculum 完整键，version 正整数，status 为 draft、confirmed、superseded、simulation，created_at 日期时间，均必填 | 后端 → 规划、前端 | 领域 PlanVersion，VALIDATED，人工 PENDING |
| PlanCandidate、约束及无解 | 组员4规划模块已有候选、硬软约束及无解字段，公共 PlanVersion 仍表示版本元数据 | 规划 → 后端 | 模块内已实现。映射到公共响应待议，人工 PENDING |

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

## 数据接入分支的候选版本

远程标签 contracts-v3.0-rc1 和发布分支均指向 d724d79472a119527f184fe571438f61be50c832。数据接入分支从 RC1 出发。RC2 进一步收紧 RuleIssue 的非空校验，并重新生成 OpenAPI 与领域 Schema。组员 1、2、4、5 共用 [C1–C11 决策及验证入口](../contracts/C1-C11-decisions.md)。

## RC3 候选验证

增量规则、规划模型、数据库与成员验证入口见 [M-01 至 M-04 决策](../contracts/M01-M04-decisions.md)。以 contracts-v3.0-rc3 实际指向的提交为确认依据。

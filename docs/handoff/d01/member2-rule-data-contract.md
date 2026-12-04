# 组员2｜规则与数据契约

组员2为方案目录与规则结果的提供方。当前已实现 `CurriculumKey`、`CurriculumSelector`、`RuleIssue`，以及从演示目录返回键列表的 `GET /curricula`。正式目录接入、规则审核调用和聚合 `CreditAuditResult` 为 **PROPOSED**。

| 方向 | 字段、必填与可空规则 |
| --- | --- |
| 接收已匹配方案 | CurriculumKey 的 cohort 为 2024 或 2025。major_code、program_track、curriculum_id、curriculum_version 均为非空字符串。五字段均必填且不可空 |
| 查询条件 | CurriculumSelector 与键同名同类型，五字段各自可省略或为 null。只用于筛选 |
| 提供目录 | GET /curricula 返回 CurriculumKey 数组。演示目录由后端从 fixture 读取 |
| 提供单条规则结果 | RuleIssue 的 rule_id 和 message 为字符串，status 为 PASS、FAIL 或 UNKNOWN。三个字段均必填且不可空 |

<!-- model: CurriculumKey -->
```json
{"cohort":2024,"major_code":"DEMO-CS","program_track":"standard","curriculum_id":"demo-cs-2024","curriculum_version":"mock-v1"}
```

<!-- model: RuleIssue -->
```json
{"rule_id":"mock-rule-001","status":"UNKNOWN","message":"模拟数据，缺少判断所需的修读记录。"}
```

缺少规则事实用 UNKNOWN。无匹配和冲突分别由后端返回 CURRICULUM_NOT_FOUND、CURRICULUM_MISMATCH。方向待选与多义分别返回 PROGRAM_TRACK_REQUIRED、CURRICULUM_AMBIGUOUS，缺条件返回 CURRICULUM_REQUIRED。HTTP 封套见 [前端交接](member5-frontend-contract.md)。当前对话 coverage 固定为 PENDING，完整来源、simulated 字段和正式数据字典待定。

不得自行重命名五字段、将 curriculum_id 当作全局唯一版本键、改变方向哨兵或重定义 RuleIssue 枚举。见 [领域模型](../../../backend/app/contracts/v3.py)、[匹配器](../../../backend/app/curriculum_resolver.py)、[演示目录](../../../data/fixtures/curricula.json)、[领域 Schema](../../../artifacts/d01-review/contracts-schema.json)。

## ACK

**PENDING**。请组员2确认五字段唯一性、方案 ID 发行规则、无方向编码、来源与模拟标识、RuleIssue 和 CreditAuditResult 边界。在本节填写姓名、日期、审核 SHA、确认范围、异议及证据，并同步至 [团队确认单](../../member3/D01-contract-confirmation.md)。

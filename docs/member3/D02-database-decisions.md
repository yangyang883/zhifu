# D02 数据库前置决策

数据契约来自 `b77858b`。CreditAuditResult 包含完整 curriculum、rule_issues、coverage、可选 unknown_reason、evidence_refs 和 audited_at。VERIFIED 要求至少一条规则且无 unknown_reason。PARTIAL 和 PENDING 要求原因或 UNKNOWN 规则。现有验证器仍允许 VERIFIED 携带 UNKNOWN 规则或缺少证据，须确认覆盖状态与单条规则结论的关系。规划的 is_simulated 与对话 source=mock 各有独立语义。

| 决策 | 当前契约 | 推荐设计 | 备选 | 理由及风险 | 责任人和状态 |
| --- | --- | --- | --- | --- | --- |
| 主键与业务键 | 完整 CurriculumKey 五字段 | 内部整数主键与独立五列唯一约束 | 完整组合主键 | 内部外键短，业务身份仍明确 | 2、3 PENDING |
| 五字段冗余 | curriculum_id 没有全局唯一承诺 | 先保留完整组合，确认 ID 是否代表版本族再加函数依赖 | 若 ID 全局定位版本族，拆主体表和版本表 | 提前缩键会损失不同年级或方向的隔离 | 2、3 PENDING |
| 可空方向 | 完整键方向必填 | 方向 NOT NULL | 空值配成对的部分唯一索引 | 内存 SQLite 实测复合 UNIQUE 允许重复 NULL，显式 none 重复被拒 | 2、3 PENDING |
| 无方向与待选 | none 表示无方向，选择器 null 表示未知 | 目录保留码，学生未绑定时另记待选 | 独立状态字段加 CHECK | 混用会自动匹配错误方向 | 2、3、5 PENDING |
| 并存版本 | curriculum_version 为字符串 | 发行版本不可变并允许并存 | 内部不可变快照 | 历史审核和规划可复算 | 2、3、4 PENDING |
| 学生绑定版本 | StudentProfile 可未匹配，绑定后核对完整键 | 当前方案行外键及带生效时间的历史 | 当前外键加事件日志 | 防止旧规则引用跳到新版 | 2、3 PENDING |
| 会话归属 | session_id 暂仅回显 | 服务端创建并验证学生外键 | 单独授权关系表 | 防止任意 session_id 串用户 | 3、5 PENDING |
| 学业记录来源 | 当前无正式落库来源契约 | 来源枚举及核验证据分开存，用户自填默认未核验 | 独立核验事件 | 自填不能被当作已核验事实 | 2、3 PENDING |
| 转专业记录 | 当前无正式转专业写入 | 保留历史原方案与来源，新审核仅使用明确允许复用的记录 | 适用性关联表 | 兼顾历史与跨方案隔离，避免静默认定等效 | 2、3、4 PENDING |
| 模拟与覆盖状态 | CreditAuditResult 三态，规划另带 is_simulated | simulated 独立存。VERIFIED 表示正式覆盖证据充分，PARTIAL 表示部分覆盖，PENDING 表示待核验 | 分离演示与正式目录，仍记录覆盖状态 | 避免 Mock 进入正式证据，避免覆盖率被误当作规则通过 | 2、3、4 PENDING |

以上均为 PROPOSED。合成数据可用于设计和约束实验，正式迁移须等待主键、版本、方向、学生及会话规则获得确认。

## 正式数据暂存接入

导入器使用既有 SQLite 连接和事务。暂存表独立于七张业务表，按来源类型和培养方案五字段键隔离。默认迁移及演示迁移继续执行原有版本。正式目录与规则的激活条件见 [正式数据接入](D02-official-data-integration.md)。

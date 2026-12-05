# D02 正式培养方案数据接入

## 来源与范围

来源为远程 main 的 c6e918b13664cbc208829839ad5c03077c6a7aeb，目录 data/curriculum-source/。索引登记 2024 级 22 份、2025 级 23 份。逐文件结果由 scripts/audit_curriculum_sources.py 生成，表格行列含义仍需人工对照 PDF。

六份核心来源为两届文件号 01、02、09。具体路径、标题和页数见来源索引。下面的定位是仓库提取文本的行号，供组员 2 回查 PDF 页码并确认项目归属。

| 学年 | 来源编号 | 候选专业或项目与证据 |
| --- | --- | --- |
| 2024 | 09 | 数据科学与大数据技术（78）、数字贸易实验班（1090）、人工智能（2611）、电子商务（3867）、信息管理与信息系统（4817） |
| 2025 | 09 | 信息管理与信息系统（244）、数据科学与大数据技术（1360）、数字贸易实验班（2376）、中外合作办学数据科学与大数据技术（4031）、人工智能（5542）、智能科学与技术（6622） |
| 2024 | 19、20 | 法学与数据科学双学士（19 文件 1238）、保险学与数据科学双学士（19 文件 8376）、金融科技与人工智能联合学士（20 文件 27） |
| 2025 | 20、21 | 保险学与数据科学双学士（20 文件 6807）、法学与数据科学双学士（20 文件 31809）、金融科技与人工智能联合学士（21 文件 9 附近） |
| 2024、2025 | 2024 的 17、18、21，2025 的 18、19、22 | 辅修、辅修双学位和双培逐项目确认。2025 人工智能在辅修计划第 1311 行及辅修双学位计划第 1512 行出现。 |

请组员 2 分届确认该范围及跨学院项目实际适用对象，提供正式专业代码与方向字典、可用五字段键和版本依据、页码及原文证据、课程和类别关联、学分与规则、历史互认依据、覆盖及缺口。审查分支 77c8005 只包含演示方向字典草案，草案中的 DEMO 取值不能进入正式数据。

## 暂存协议

JSON Schema 在 data/curriculum-structured/schema.json。来源登记于 sources，专业、方向与方案按五字段键登记于 curricula。课程关联和规则位于对应方案内部，coverage 和 gaps 表达已知进度。未知学分、类别、建议学期可留空，课程名称与代码需来自原文。每条证据有文件、页码、摘录、提取和核验状态。计划层面的先修关系及历史互认需组员 2 先确认原文与表达。

从分支目录运行：

```sh
python -m backend.app.db.importer bundle.json --source-root data/curriculum-source --db staging.sqlite
python -m backend.app.db.importer bundle.json --source-root data/curriculum-source --db staging.sqlite --apply
python -m scripts.audit_curriculum_sources data/curriculum-source artifacts/official-data-integration/source-audit.json
```

Dry-run 对已有 SQLite 文件使用只读连接。Apply 在显式事务中创建或写入一张独立暂存表。合成与正式数据按 kind 分区，重复相同内容幂等，同键不同内容回滚。来源页数目前依赖输入登记并由独立资料核验检查 PDF 实页。相同版本的更正需经人工版本决策。正式运行仍需经核验的方向和版本政策、逐条证据及生产目录迁移。暂存数据不进入 D03 活跃目录、学生事实、规划和规则审核。

## 验收入口

使用 Python 3.13.4 运行 pytest。公共契约候选验证入口及快照见 [C1–C11 决策](../contracts/C1-C11-decisions.md)。正式业务数据各阶段的状态见 artifacts/official-data-integration。

原始资料核验脚本读取 PDF 时需要 pypdfium2。完整文件尚未通过 Git 接入时，source-audit.json 中的缺失项描述本轮核验缓存可用性。缓存文件与人工覆盖范围见 [证据目录](../../artifacts/official-data-integration/README.md)。

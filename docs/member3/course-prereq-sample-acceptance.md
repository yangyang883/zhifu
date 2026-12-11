# 组员2课程与先修样例验收

## 当前信息学院样例

当前 `data/course_prereq.sample.json` 已切换为信息学院样例，由 `scripts/extract_course_prereq.py --college info` 生成。2024 年来源于 `2024/09_信息学院本科培养方案.pdf`，2025 年来源于机构调整后的 `2025/09_人工智能与数据科学学院本科培养方案.pdf`。

| 年级 | 培养方案 | 课程数 | HAS_PREREQ / VERIFIED | UNMENTIONED / PENDING | EXPLICIT_NONE |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2024 | 5 | 385 | 0 | 385 | 0 |
| 2025 | 5 | 318 | 0 | 318 | 0 |
| 合计 | 10 | 703 | 0 | 703 | 0 |

两届原文均未出现「需先修」或「明确无先修」表述，因此不把空规则解释为无先修。703 门课程均保留官方 PDF 文件、物理页码和摘录；先修记录保持 `required_courses=null`、`evidence_state=PENDING`、`evidence=null`。课程覆盖仍为 PARTIAL，不因完成样例切换而升级为 VERIFIED。

专项测试 `tests/test_phase1_import.py` 覆盖信息学院正式暂存、重复导入幂等、版本缺失隔离、事务冲突回滚、完整方案键及三态约束。旧英语学院样例保存在 `data/course_prereq.english.sample.json`，通过同一导入回归保留 6 套方案、641 门课程和 34 条已声明先修记录；可用 `--college english` 独立重建，不覆盖当前信息学院文件。

## 历史英语学院验收

历史验收对象为 `data/course-prereq-sample` 的 `5e9879019f3f749825f600b5f15ba015c3855ad8`，检查了该提交的原始 JSON 和提取脚本。原始文件是英语学院样例，供验证格式。

| 年级 | 行数 | 年级内不同编码 | HAS_PREREQ / VERIFIED | UNMENTIONED / PENDING | PARTIAL | EXPLICIT_NONE |
| --- | --- | --- | --- | --- | --- | --- |
| 2024 | 176 | 176 | 6 | 170 | 0 | 0 |
| 2025 | 114 | 114 | 6 | 108 | 0 | 0 |

原始 JSON 直接提交正式 `ImportBundle` 时，在外层即失败。缺少 schema_version、kind、sources 和 curricula，多出 version、note 和 cohorts。直接通过正式模型的记录为 0，290 条均缺完整方案归属。12 条证据为 TXT 路径、PDF 页码与 TXT 行号格式，正式证据需要 PDF 路径、摘录、提取方式和验证状态。适配后 290 条均通过组合校验，保留 course_name、prereq_status、required_courses 和原始证据。未提及的 278 条继续保存 PENDING 与 null。

临时文件 SQLite 的 dry-run 未创建暂存表。正式写入临时库后，重开逐字段比对与原始分组一致，重复导入返回 unchanged，正式种类记录为零。专项测试覆盖两组事务中后组冲突导致前组写入回滚。合成正式包通过 SQLite 重开保留非空数组、空数组、null 和无规则行，并覆盖已通过、未通过、在修、目录缺失和部分核验的规划结果。

## 编码与来源核对

290 条是按年级计数，两届合计 177 个不同课程编码，113 个编码跨届复用，未发现同编码异名、同届重复、目录外先修、空白字段、自引用或先修环。原始数据缺专业及方向，无法核实同届跨专业复用。

以固定来源提交 `c6e918b13664cbc208829839ad5c03077c6a7aeb` 的来源索引关联两届 PDF 和 TXT，四个文件均已读取。PDF 实测 50 页和 42 页，12 条先修记录的 PDF 页和 TXT 行均在范围内。逐条对照完整句，10 条课程名称、编码与先修数组一致。两届 ENG186 原文跨行，均明确要求 ENG183、ENG184、ENG185，样例漏掉 ENG185。两条原始 VERIFIED 标签仅作为提取记录保留，语义复核结论为不完整。应修正跨行提取并重发样例，修正前正式规则保持待核实。原文摘录与文件哈希见逐条证据。

## 历史验收结论

- 样例格式兼容 **PASS**，适用 `course-prereq-sample-v1`。
- 隔离暂存导入 **PASS**，290 条均保留。
- 正式培养方案激活 **BLOCKED**，需要目标学院数据、经确认的完整方案键和逐条可追溯的来源证据。
- 规划消费 **合成联调 PASS，真实业务验收 BLOCKED**，目标学院规则和教务学生数据尚未激活。
- 组员2可立即开展 45 份资料格式普查。正式批量提取待目标学院首批样例按 v2 完成归属、来源、复杂先修和目录引用验收后放行。

[数据协议](../data/curriculum-import-schema.md) · [数据库验收](../../artifacts/course-prereq-integration/database-report.json) · [逐条证据](../../artifacts/course-prereq-integration/evidence-review.json)

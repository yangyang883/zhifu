# 培养方案导入协议

公开聊天契约沿用 `contracts-v3.0-rc4`。本交付独立管理样例协议 `course-prereq-sample-v1` 与正式 `curriculum-import-v2`。正式导入器兼容 v1 历史包，既有 v1 暂存的规范化内容保持幂等。[样例 Schema](../../artifacts/course-prereq-integration/course-prereq-sample-v1.schema.json) · [正式 Schema](../../artifacts/course-prereq-integration/curriculum-import-v2.schema.json)

## 样例和正式包

样例保留块顶层 version、note 和 cohorts。每组提供 cohort、source_file、total_courses、coverage 和 courses。原始课程名与编码、状态、引用、证据原样写入独立暂存种类。记录键由协议、提取版本、年级与 TXT 路径组成。提取汇总须与实际行数一致。同键异内容触发冲突并回滚整批。重复编码和目录外引用在报告中列明，保留原记录供归属核查。

正式 v2 须提供 schema_version=2、kind、sources 和 curricula。每组须提供 cohort、major_code、program_track、curriculum_id、curriculum_version 组成的 key，以及 major_name、evidence、coverage、courses、rules 和 gaps。track_name 与 prerequisites 可省略。无培养方向使用已确认的字典值 `none`。课程用方案键和 code 标识，每组课程编码唯一，name 用于展示。可选 credits、category、suggested_term 仅来自可追溯的目录。先修记录要求 rule_id、完整 curriculum、course_code、与目录一致的 course_name、prereq_status、required_courses、evidence_state 和 evidence。目录中找不到引用时，保留原始数据并修订目录或待核实清单，正式导入拒绝带未解析引用的包。

| 状态 | required_courses | 证据 |
| --- | --- | --- |
| HAS_PREREQ | 非空数组 | 全部适用条件可表达且完成核验时为 VERIFIED。部分或复杂条件保留 PARTIAL 与原文，规划返回 UNKNOWN |
| EXPLICIT_NONE | 空数组 | 明确的官方无先修表述，证据 VERIFIED |
| UNMENTIONED | null | PENDING 且 evidence 为 null |
| 完全无记录 | 没有规则行 | 规划返回 UNKNOWN |

复杂条件包含替代路径、并修、成绩门槛或适用方向差异时，保留可核实原文和待处理缺口。当前规划模型只判定已核验的必修列表。部分核验或目录不全走 UNKNOWN。正式导入仍进入版本化暂存，正式业务发布单独验收。

## 来源和页行定位

样例使用 source_file 指向 TXT，并以来源 index.json 的 text 字段关联同项 PDF。page 表示原始 PDF 的第 1 基物理页序，line 表示按 UTF-8 TXT splitlines 后的第 1 基行号，均独立于 PDF 印刷页码。样例暂存保留原值和候选 PDF 路径，验收记录区分索引匹配、文件存在、页行可定位和语义复核。

正式 sources 登记 PDF 相对路径、SHA-256、实际物理页数。正式 evidence 使用 file、page、excerpt、extraction、verification，file 引用 sources。正式验证会读取文件并比对 SHA-256，再检查证据页码是否落在登记范围内。资料负责人须实测页数并完成语义核对。TXT 关联沿用来源索引。版本依据实际方案发行版本和来源归档记录填写。

## JSON 片段

以下合法片段可放入样例组的 courses。编码为合成示例。

```json
{"course_code":"SYN101","course_name":"合成课程","prereq_status":"UNMENTIONED","required_courses":null,"evidence_state":"PENDING","evidence":null}
```

将上例 required_courses 改为 `[]` 会被拒绝。合法的显式无先修须同时填写 `EXPLICIT_NONE`、`[]`、`VERIFIED` 和明确证据。正式三态包的合成示例见 [专项测试](../../tests/test_course_prereq_integration.py)。

```powershell
python -m backend.app.db.course_prereq_sample course_prereq.sample.json --db stage.sqlite
python -m backend.app.db.course_prereq_sample course_prereq.sample.json --db stage.sqlite --apply
python -m backend.app.db.importer curriculum-v2.json --source-root curriculum-source --db formal-stage.sqlite
python -m pytest -q tests/test_course_prereq_integration.py tests/test_contracts_rc3.py
```

## 修读与学分

CompletedCourseRecord 要求显式 PASSED、FAILED 或 IN_PROGRESS。正式学分汇总只消费有教务证据的学生修读记录和上游已经认定的学分映射，PASSED 与 IN_PROGRESS 各自汇总，FAILED 不计入。代码级重复修读只计一次，已通过课程也不会重复计入在修学分。等价课程和学分重叠由适用培养方案认定层处理。本轮公共 CreditAuditResult 保持兼容；汇总当前由后端函数提供，尚未接入正式成绩系统。

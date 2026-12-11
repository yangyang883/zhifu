# 目标学院 Phase 2：结构化数据与学分审核交付说明

分支：`feature/phase2-target-colleges`（基于 `fix/course-prereq-p0` + `origin/codex/contracts-v3-rc4`）
数据口径：`contracts-v3-rc4` 增量兼容确认，**不声称兼容最终冻结版**（冻结 SHA 待组员3通知）
产出时间：2026-12-08

## 1. 交付物

| 文件 | 说明 |
|---|---|
| `data/curriculum_target.json` | 目标学院结构化数据（ImportBundle，`schema_version=1`, `kind=official`） |
| `data/curriculum_target.audit.json` | 审核用数值扩展：课程学分/最低总学分/实践学分/分类学分（按 curriculum_id 索引） |
| `data/general_requirements.json` | 两届通识通修课程清单（补充件，非 ImportBundle） |
| `scripts/extract_target_curricula.py` | 提取脚本（可按教学计划表分节、限块取证） |
| `backend/app/audit/credit_audit.py` | CreditAudit 审核模块 |
| `scripts/run_credit_audit.py` | 审核命令行样例 |
| `tests/test_credit_audit.py` | 7 条单元测试（含 schema 校验与三态断言） |

原始 PDF/TXT、培养方案字典属于 main 侧资料，未提交进本分支。

## 2. 数据格式

`data/curriculum_target.json` 已通过 `data/curriculum-structured/schema.json` 校验（`jsonschema.validate`），结构为：

```json
{
  "schema_version": 1,
  "kind": "official",
  "sources": [{"file": "2024/09_信息学院本科培养方案.pdf", "sha256": "...", "pages": 54}],
  "curricula": [{
    "key": {"cohort": 2024, "major_code": "080910T", "program_track": "数字贸易实验班",
            "curriculum_id": "uibe-2024-080910T-数字贸易实验班", "curriculum_version": "1"},
    "major_name": "数据科学与大数据技术专业（数字贸易实验班）",
    "track_name": "数字贸易实验班",
    "evidence": {"file": "...pdf", "page": 20, "excerpt": "专业代码：080910T", "extraction": "extracted", "verification": "verified"},
    "coverage": "PARTIAL",
    "courses": [{"code": "BDT102", "name": "计算机组成原理", "credits": 4,
                 "category": "专业课程", "suggested_term": 1,
                 "evidence": {"file": "...pdf", "page": 34, "excerpt": "BDT102", "extraction": "extracted", "verification": "verified"}}],
    "rules": [{"rule_id": "grad-min_total_credits-...", "description": "毕业最低总学分要求（含课程学分与实践教学学分）：170 学分",
               "evidence": {"file": "...pdf", "page": 9, "excerpt": "...", "extraction": "extracted", "verification": "verified"}}],
    "prerequisites": [],
    "gaps": ["..."]
  }]
}
```

字段口径与组员3 已确认的决定一致：`major_code` 为字符串、`curriculum_version="1"`、
`rule_id` 跨专业可重复（后端按完整键隔离）、字段名差异（如 `code` vs `course_code`）由 ImportBundle 适配器处理。

## 3. 覆盖矩阵

| 年级 | major_code | 方向 | 课程数 | 课程学分合计 | 规则数 | 覆盖 |
|---|---|---|---|---|---|---|
| 2024 | 080910T | none | 34 | 91 | 6 | PARTIAL |
| 2024 | 080910T | 数字贸易实验班 | 120 | 286 | 5 | PARTIAL |
| 2024 | 080717T | none | 37 | 102 | 6 | PARTIAL |
| 2024 | 110209W | none | 53 | 131 | 5 | PARTIAL |
| 2024 | 120102 | none | 141 | 348 | 5 | PARTIAL |
| 2025 | 120102 | none | 48 | 129 | 6 | PARTIAL |
| 2025 | 080910T | none | 47 | 131 | 6 | PARTIAL |
| 2025 | 080910T | 数字贸易实验班 | 155 | 388 | 5 | PARTIAL |
| 2025 | 080717T | none | 34 | 96 | 6 | PARTIAL |
| 2025 | 080907T | none | 34 | 90 | 6 | PARTIAL |
| 2024 | 030101T+080910T | none | 93 | 189 | 6 | PARTIAL |
| 2024 | 080910T+020303 | none | 28 | 77 | 5 | PARTIAL |
| 2025 | 080910T+020303 | none | 68 | 175 | 5 | PARTIAL |
| 2025 | 030101T+080910T | none | 93 | 189 | 6 | PARTIAL |

合计 15 个培养方案 / 1034 门课程（含 2025 乔治梅森中外合作办学项目 49 门）；全部课程证据页码非空且落在所属教学计划节的 PDF 页范围内。
通识通修补充件：2024 年 330 门、2025 年 305 门（`data/general_requirements.json`）。
补充件已按 PDF 列内碎片还原「课程组 + 子模块」层级（`group` 与 `module_levels`），两届均无「未分类」课程，
2024 还原 13 个模块、2025 还原 15 个模块。此前 `group` 恒为 null 会让 `audit_workflow` 注入
`general-mapping` 缺口并把审核 coverage 压成 PARTIAL，该阻断项已解除。

培养方案合订本附件规定：`data/curriculum_notes.json` 收录 2025 级「本科生培养方案修订说明」
「（非英语专业）部分英语课程分级修读办法」「本科生体质健康规定」三份附件，逐条带 PDF 物理页码证据
（该 PDF 为 16 页节选，印刷页码 4–6 对应物理页 14–16）。

双学士仅收录依托专业含 `080910T` 的项目：2024「法学、数据科学与大数据技术」「数据科学与大数据技术、保险学」，
2025「数据科学与大数据技术、保险学」「法学、数据科学与大数据技术」。联合培养项目（金融科技、会计学-计算机等）
不涉及目标学院专业，未收录。

## 4. 先修与学分口径

- **先修**：信息学院/智数学院培养方案全文未出现「需先修」表述。按三态约定，`prerequisites` 为空数组，
  且 `gaps` 显式写明「先修关系为 UNMENTIONED/PENDING，未声明无先修」，不冒充 EXPLICIT_NONE。
- **学分**：`rules` 只收录培养方案「课程学分要求」表中明确出现的数值（课程学分、最低总学分、实践教学学分、
  通识/通修/专业课程分类学分，以及「学科基础课程」「专业方向课程」子模块学分）。缺项保持缺失并写入 `gaps`，不推算。
  2024 电子商务（110209W）、信息管理与信息系统（120102）两套原文只单列「学科基础课程」学分（43 / 45），
  没有「专业课程」合计值，因此不生成 `cat-专业课程` 规则，并在 `gaps` 中标注「未做合并推算」。
- 教学计划表只列专业课程（部分含数学/经管法/通识），课程学分合计可能低于培养方案要求，差额在 `gaps` 中说明，
  审核时需通过 `external_credits` 补充通识通修学分。

## 5. CreditAudit 调用方式

```python
from backend.app.audit import audit_credit

result = audit_credit(
    curriculum,                 # curriculum_target.json 中单个 curriculum
    ["CMP330", "BDT102"],       # 已完成课程代码
    practice_credits=28,        # 已获实践教学学分；缺省则实践/总学分规则判 UNKNOWN
    external_credits=13,        # 培养方案目录外已核验学分（通识通修）
    category_credits={"通识课程": 14},  # 可选，外部核验的分类学分
    simulated=False,
)
```

返回 `backend.app.contracts.v3.CreditAuditResult`（RC4 模型，构造时已过契约校验）：
`curriculum / rule_issues / coverage / unknown_reason / evidence_refs / audited_at / simulated`。

判定规则：

| 场景 | 结果 |
|---|---|
| 已修学分 ≥ 要求 | `PASS`（`evidence_level=SOURCE_BACKED`，带 `source_ref`） |
| 已修学分 < 要求 | `FAIL`，message 含「尚差 N」 |
| 缺实践学分 / 存在未映射课程 / 分类目录不完整 / 先修证据未核验 | `UNKNOWN` + `unknown_reason`，不臆测 |
| 全部 PASS/FAIL 且培养方案 `coverage=VERIFIED` | 审核结论可为 `VERIFIED` |
| 培养方案为 PARTIAL 或模拟数据 | 结论最高 `PARTIAL` |

CLI 样例：

```bash
python scripts/run_credit_audit.py --curriculum uibe-2025-080910T-none --all --practice-credits 28
python scripts/run_credit_audit.py --curriculum uibe-2024-080910T-none --courses CMP330,BDT102 \
    --practice-credits 28 --external-credits 51
```

当前数据下 `uibe-2025-080910T-none` 判 `FAIL`（134+28=162 < 170），与 `gaps` 中「课程学分合计低于要求」
一致，属于真实缺口而非算法误判。

## 6. 已知缺口（均标 PARTIAL，未编造）

1. 2025 培养方案含「乔治梅森中外合作办学项目」教学计划，未收录于官方专业方向字典，未生成 curriculum，仅在 `gaps` 记录。
2. 2024 培养方案含「来华留学生电子商务」教学计划，同上处理。
3. 2024 信息管理与信息系统使用的教学计划表原始标题为「九、教学计划表（2022 年）”，该表收录于 2024 版培养方案
   （PDF p.46），`gaps` 已按文档归属认定其适用于 2024 级并给出页码证据。
4. 2024/2025 数字贸易实验班、2024/2025「数据科学与大数据技术、保险学」双学士培养方案未出现「毕业最低总学分」
   直接表述；`gaps` 记录原文最近的条件句/课程学分句及页码（如 2024 数字贸易「课程学分为 144 学分」PDF p.12），
   为避免把条件句或单学位路径数值当成要求，该项保持 PENDING。
5. 通识通修课程目录按教学计划节标题划分为通识课程/通修课程/来华留学生公共基础课程/荣誉课程；「课程组/子模块」列
   在 PDF 中按字符换行，未能稳定结构化，`group` 保持 null。
6. 目标学院先修关系全文未提及，全部 UNMENTIONED/PENDING。
7. 新增：2024 数字贸易实验班 BDT203（最优化原理）原始教学计划表未列开课学期，`suggested_term=null`，`gaps` 已记录。
8. 新增：官方专业方向字典补充 4 条双学士条目（2024/2025 × 030101T+080910T、080910T+020303），
   使 14 个 curriculum_id 全部可在字典中命中，避免归属拒绝。

## 8. 本轮增量（2026-12-08，提交 b8b7390 之后）

数据与脚本同步修复，课程总数与规则总数不变（985 门 / 78 条规则），仅修正字段值与缺口证据：

1. **培养方案字典回填**：`data/curriculum_dictionary.json` 每条专业方向新增 `curriculum_version="1"` 与
   `curricula[]`（`program_track` + `curriculum_id` + `curriculum_version`），共 136 个方向键；
   另补 4 条双学士条目，14 个目标 curriculum_id 全部命中。
2. **课程列序修复**：部分教学计划表（如实验课程列表）无学时列，两值行原被误读为「学时/学分」；
   现按「开课学期/学分」解析，`suggested_term` 从 296 条缺失降到 1 条（BDT203 原文确实无学期）。
   同时用同块三值行建立基准消解列序歧义，重复课程保留字段最完整的记录，2025 两个方案课程学分合计相应修正
   （120102 132→129，080910T 134→131）。
3. **分组标题清洗**：拒绝「必修课/选修课」备注列取值、含「学院」的开课学院拼接残片、括号与数字断行残片；
   分组标题只在确有后续课程行时提交，避免 `必修课必修课`、`英语学院必修课` 一类串值。
4. **通识通修分类**：按节标题落为通识课程/通修课程/来华留学生公共基础课程/荣誉课程
   （2024：86/169/37/38，2025：98/169/0/38），毕业要求映射仍以各培养方案 `rules` 为准。
5. **缺口证据补充**：2022 版适用教学计划、缺最低总学分、缺开课学期三类缺口均带原文片段与 PDF 页码；未新增任何推测值。

验证：`curriculum_target.json` 通过 ImportBundle schema 校验（0 error）；`pytest` 274 passed；
14 个 curriculum_id 全部可在字典命中；所有课程证据页码非空。

RC4 同 SHA 兼容：本轮基于 `origin/codex/contracts-v3-rc4`（合并提交 `2a4632e`）未变更契约文件，
`audit_credit` 仍直接构造 RC4 `CreditAuditResult`；数据字段未增减，仅修正取值与缺口说明。

## 7. RC4 增量兼容确认

- 数据文件通过 `data/curriculum-structured/schema.json`（ImportBundle）校验；
- 审核结果直接使用 RC4 `CreditAuditResult / RuleIssue / CurriculumKey` 构造，未自定义平行模型；
- `coverage` 仅取契约枚举 `PENDING/PARTIAL`（当前无 VERIFIED 数据，故不宣称 VERIFIED）；
- 契约冻结前若 `v3.py` 字段有变，只需同步适配 `audit_credit` 的构造层，提取数据与规则口径不受影响。

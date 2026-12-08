# 培养方案专业/方向字典 · 交付说明

负责人：组员 2（`data/`）。本文件记录 UIBE 2024/2025 本科培养方案专业字典的采集、清洗口径、最终数据与变更历史，供组长与后端（组员 3）对接使用。

## 一、交付概述

把对外经济贸易大学教务处公布的 2024、2025 级本科培养方案，清洗为「专业代码 / 专业名 / 培养方向」字典，写入 JSON 与 SQLite，作为后端 `CurriculumKey` 匹配的权威来源。

- 数据版本：`uibe-2024-2025`
- 当前提交：`b1fa4f0`（已合入 `main`）
- 方向组合总数：**136**
- 同码不同专业冲突：**0 组**
- 原文笔误自动修正：**2 条**（见第四节）

## 二、数据来源与采集

- 来源页面：
  - 2024 级：https://jiaowu.uibe.edu.cn/rcpy/2024j/index.htm
  - 2025 级：https://jiaowu.uibe.edu.cn/rcpy/2025j/index.htm
- 采集物：45 份 PDF（2024 级 22 份、2025 级 23 份），提取为 `.txt` 文本。
- 入库位置：`data/curriculum-source/`（含 `2024/`、`2025/` 原件 PDF、`text/` 提取文本、`index.json`、`SOURCE.json`）。

## 三、清洗口径

由 `scripts/import_curriculum_dictionary.py` 完成，解析范围仅限各学院「本科培养方案」正文中的专业章节。

| 字段 | 取值规则 |
| --- | --- |
| `cohort` | 培养方案年份，`2024` / `2025` |
| `major_code` | 国标专业代码（6 位数字 + 可选 `K`/`T` 后缀），取自「专业代码」行，原文照录 |
| `major_label` | 专业名，取自紧随其后的「专业名称」行；去掉括号方向、「来华留学生」前缀与「专业」后缀 |
| `program_track` | 培养方向，取自专业章节标题的括号内容；无方向固定为 `"none"`（契约哨兵值） |
| `track_label` | 方向原始串；无方向为 `null` |

- 双学士 / 联合学士 / 第二学士 / 辅修 / 双培属于项目或教学计划，不含独立专业代码，**不进入**本字典。
- `curriculum_id` / `curriculum_version` 不在原文中，本脚本不生成，**由方案目录方后续指定**（已知缺口）。
- 去重键：`(cohort, major_code, program_track)`；重复执行按届 `DELETE` 后 `INSERT`，可安全重跑。

## 四、最终数据

| 届别 | 专业代码数 | 方向组合数 | 无方向组合数 |
| --- | --- | --- | --- |
| 2024 | 50 | 68 | 29 |
| 2025 | 53 | 68 | 34 |
| 合计 | — | **136** | — |

### 原文笔误修正（`SOURCE_FIX`）

原文存在「同码不同专业」笔误，已核实后自动修正，并在 `data/curriculum_dictionary.review.json` 的 `source_fixes` 中留痕：

| 届别 | 专业 | 原文代码 | 修正为 | 来源文件 |
| --- | --- | --- | --- | --- |
| 2024 | 日语 | `050205`（西班牙语） | `050207` | `2024/08_外语学院本科培养方案` |
| 2025 | 日语 | `050205`（西班牙语） | `050207` | `2025/07_外语学院本科培养方案` |

> 修正后 `050205` 仅对应西班牙语（含其「维戈商学院 MBA 项目」方向），`050207` 对应日语，冲突清零。
> 其余未经核实的同码冲突不强行合并，写入 `review.json` 的 `conflicts` 供人工核对。

## 五、交付文件清单

| 文件 | 说明 | 是否入库 |
| --- | --- | --- |
| `scripts/import_curriculum_dictionary.py` | 清洗 + 导入脚本（幂等） | 是 |
| `data/curriculum_dictionary.json` | 按届聚合的专业/方向字典 | 是 |
| `data/curriculum_dictionary.review.json` | `{conflicts, source_fixes}` 冲突与修正留痕 | 是 |
| `data/curriculum-source/` | 原件 PDF、提取文本、来源索引 | 是 |
| `db/curriculum.sqlite` | SQLite 表 `curriculum_program`（PK 同上） | 否（`.gitignore`，本地生成） |

### SQLite 表结构（脚本自建，未动后端代码）

```sql
CREATE TABLE curriculum_program (
    cohort        INTEGER NOT NULL,
    major_code    TEXT    NOT NULL,
    program_track TEXT    NOT NULL,
    major_label   TEXT    NOT NULL,
    track_label   TEXT,
    raw_title     TEXT    NOT NULL,
    source_file   TEXT    NOT NULL,
    PRIMARY KEY (cohort, major_code, program_track)
);
```

## 六、复跑方式

在仓库根目录执行：

```powershell
python scripts/import_curriculum_dictionary.py            # 清洗 + 写 JSON + 写库
python scripts/import_curriculum_dictionary.py --dry-run  # 只清洗统计，不写库
```

## 七、变更历史

| 提交 | 说明 |
| --- | --- |
| `c6e918b` | 导入 UIBE 2024/2025 培养方案原件 PDF 与提取文本 |
| `968ec86` | 新增字典导入脚本与清洗数据（134 条，2 组冲突待人工核对） |
| `b1fa4f0` | 修正日语专业代码笔误 `050205→050207`，冲突清零；记录数 134→136；`review.json` 升级为 `{conflicts, source_fixes}`；JSON 输出改为原子写 |

## 八、待确认 / 已知缺口

1. `curriculum_id` / `curriculum_version`：原文无此字段，需方案目录方分配全局唯一版本键后回填。
2. `program_track` 取值为原文标题括号内容的清洗结果，如需规范枚举（如与前端下拉对齐），需另立方向字典。
3. SQLite 表结构由本脚本自建；若后端（组员 3）通过 migration 统一管理表结构，需对齐字段定义，避免重复建表。

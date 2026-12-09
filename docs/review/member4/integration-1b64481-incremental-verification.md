# 统一集成 1b64481 增量联验记录（组员4 · 规划求解）

- 基线：`integration/system-v1 = 1b64481d645dd56ef184c3dc829529d2fe644c8e`（2026-12-09 12:07）
- 我方代码头：`feature/member4-planning = a2941ec01beecf6e5c37e4560dae497e9e6c374f`（课程组计分补齐 + 7 测试，**尚未合入集成**）
- 评审分支头：`review/member4-acceptance = 250b843`（本次复核修正待推送）
- 取证方式：临时分离头指针工作树（sparse 排除源 PDF，入库测试前补齐）；真实 Uvicorn/TestClient + SQLite；自然语言意图走 Mock 源（`is_simulated=true`，如实标注）；正式确认门禁用官方同款 IntentGateway 桩注入 business_action，下游全真实。
- 与旧文档分界：`integration-system-v1-verification.md`（8fbd768 基线 F/G）、`integration-0b9321f-joint-verification.md`（0b9321f 七项联验）。本文档仅覆盖 0b9321f→1b64481 增量。

## 0 谱系与模块漂移（git 实测）

| 命题 | 结果 |
|---|---|
| main `623a217` 是集成 `1b64481` 祖先 | ✅ 是 |
| 我方 `a2941ec` 在集成里 | ❌ 否（未合入） |
| 组员1 `feature/member1-d07-credit-bounds = 3970d8d` 在集成里 | ❌ 否（未合入） |

`git diff a2941ec 1b64481 -- planning/ tests/planning/ eval/`：

```
planning/adapter.py                     |   6 +-   （既有 +5/-1 保守语义漂移，无回归）
planning/score.py                       |  66 +-   （双实现差异，见 §5）
tests/planning/test_soft_preferences.py | 143 +-   （我方 7 项课程组测试不在集成）
```

**硬学分 Schema 现状**：`backend/app/orchestrator.py` 的 `WRITABLE` 已含 `constraints.credit_bounds`（组长接线），`planning_workflow.py:43-55` 读 `state["constraints.credit_bounds"]` → `HardConstraints(**bounds, credit_bounds_is_hard=bool(bounds))`；但 `ai/intent_schema.py` **仍无 credit_bounds 字段**（组员1 Schema 分支 3970d8d 未合入）。即：StateDelta 通路已通，AI 意图 Schema 声明待组员1 合入。

## 1 回归（1b64481，补齐源 PDF 后）

- 全量 `pytest tests --ignore=tests/test_qwen_provider.py -q`：**483 passed**（首轮 7 failed/3 errors 系 sparse 检出缺源 PDF，补齐后复跑全绿，非代码回归）。
- `eval/run_planner_eval.py`：**14/14 PASS**。
- 真实 Qwen（`test_qwen_provider`）本机无密钥未跑；组员1/组长 d07 artifacts 已有证据。

## 2 第4项 · 硬学分上下限端到端（已取证 ✅）

### 2.1 真实后端 wiring（自然语言 → Mock 意图 → StateDelta → planning_workflow → solver）

合成小目录（3 课，避免大目录枚举耗时），真实 TestClient + SQLite，`state_version` 经 `GET /sessions/{id}` 跟踪：

| 用户输入 | HTTP | StateDelta | 候选学分 | state_version |
|---|---|---|---|---|
| 请规划下学期 | 200 | — | 10 / 7 | 0 |
| 必须修6到8学分 | 200 | ADD credit_bounds {6,8} | 7 / 7 | 0→1 |
| 改成必须修3学分 | 200 | UPDATE {3,3} | 3 / 3 | 1→2 |
| 不超过16学分 | 200 | UPDATE {3,16} | 10 / 7 | 2→3 |
| 取消刚才的学分上限 | 200 | UPDATE {min:3}（去上限） | 10 / 7 | 3→4 |
| 最少20学分、最多10学分 | 200 | clarify（min>max 拒绝） | — | 4（不变） |

结论：多轮修改学分限制 → 重新求解 → 候选实际收窄 → `state_version` 递增 → 轮次持久化，全链路真实可用；非法区间正确澄清。

### 2.2 真实目标目录学分收窄 + 截断语义（uibe-2024-110209W-none，53 课）

直接 `solve` + `HardConstraints(credit_bounds_is_hard=True)`：

| 区间 | status | 候选 | 耗时 |
|---|---|---|---|
| [6,9] | OK | [ACA101,BDT209,BDT214]=9；[ACA101,BDT209,CMP104]=9 | 2.09s |
| [3,6] | OK | [ACA101,ACC212,BDT216]=6；[ACA101,ACC212,BDT3087]=6 | 1.57s |
| [200,300] | **UNKNOWN** | 0 | 1.03s |

[200,300] 的 `infeasibility_reason` 逐字：

> 在已枚举的组合范围内无解（共枚举 20000 个组合，已触发上限截断）；导致淘汰的硬约束检查项：CREDIT_BOUNDS(20000次)；卷入失败最多的课程：ACA101, ACC212, BDT209, BDT214, BDT216。

**关键语义确认**：明显不可能区间返回 **UNKNOWN 而非 UNSAT**，与组长口径「枚举截断且无可行候选：UNKNOWN，不宣称 UNSAT」及我方 c08a503 P0 修复完全一致。`planning_workflow.py:83` 仅在 `result.status == "UNSAT"` 时才调用 `suggest_relaxations`，因此本场景返回 `UNKNOWN` 截断态时工作流 `PlanningPayload.relaxations` 为空（注：`planning/relaxation.py` 本身支持学分硬边界放宽 `RELAX_CREDIT_MIN`/`RELAX_CREDIT_MAX`，直接对 `[200,300]` 调用会产出 `RELAX_CREDIT_MIN` 放宽至 4.0 学分的建议，但截断态下工作流不触发放宽建议）。

## 3 第6项 · 正式确认 / 模拟隔离 / 回滚（门禁已取证 ✅；正式落库待组长）

phase2 真实目录，Mock 源规划产生持久化候选（`planner_candidates=2`），IntentGateway 桩注入 business_action：

| 动作 | HTTP | 消息 | plan_versions |
|---|---|---|---|
| CONFIRM_PLAN | 403 | 模拟候选不能转为正式规划。 | 0 |
| ROLLBACK_PLAN | 403 | 请求作用域或版本冲突。（ScopeError 门禁） | 0 |

代码定位：`backend/app/plan_candidates.py:48` `PlanIneligible("模拟候选不能转为正式规划。")`、`:52` `PlanIneligible("必要硬约束尚未全部核验通过。")`；`orchestrator.py:173-178` 对 CONFIRM_PLAN/ROLLBACK_PLAN 拦截，其中**仅 `CONFIRM_PLAN` 先调 `check_confirmation`**（`:176-177`，`ROLLBACK_PLAN` 不经 `check_confirmation`），随后两者均落入 `:178` 统一抛 `ScopeError("No authorized persisted planner candidate is available for this action")`。

结论：
- 门禁语义正确——模拟源候选拒绝转正式（口径①④）；`has_unknown` 候选拒绝（口径②，官方 `test_formal_gate_rejects_real_persisted_planner_candidate[qwen-必要硬约束]` 已覆盖并通过）；无持久化可信候选拒绝（Q5）。
- **正式确认成功路径（draft→confirmed→写 plan_versions）当前未实现**：即便候选合格，orchestrator 仍统一抛 ScopeError。ROLLBACK 同理。`plan_versions` 始终 0。此为组长「正式动作落库由我完成」的待办，我方门禁侧已就绪。
- 模拟隔离：Mock 源轮次 `is_simulated=true`、`coverage=PENDING`，模拟写入不落正式 `plan_versions`（实测 0）。

## 4 组员2 四项遗留修复复核 + 字典键一致性（①③④ 核销，② 样本仍有断行残片残留）

正式目标学院数据（`curriculum_import_stage` 14 套，`--phase2` 入库）：14 方案 / **985 课** / 先修 **0** 条 / coverage 全 **PARTIAL**；category 分布 专业课程 945 / 通修课程 36 / 通识课程 4；目标目录课程字段为 category/code/credits/evidence/name/suggested_term（**无 hours/course_group**，course_group 由 planning_workflow 取 category）。

| 遗留项 | 复核结果 |
|---|---|
| ① 42 条实验表学时/学期错位 | ✅ 已修。英语学院样本 641 课中 hours 非空 599，**恰 42 条 hours=null**（P1-7：无学时列表行 hours 置 null，不再用学期冒充学时）。目标学院目录无 hours 字段，不涉及。 |
| ② course_group 断行残片 | ⚠️ 未完全清零。P1-8 已拦截括号/数字/备注类残片，目标学院 14 套 `category`（专业课程/通修课程/通识课程）无残片；但完整枚举英语学院样本 641 课全部 13 个 `course_group` 并核对源文本，仍残留 PDF 跨行截断残片：`科基础必修课`（1 课，`uibe-2025-050201-none` `ENG847`，源 `2025/06_英语学院本科培养方案.txt` L400-401 `双学士学位项目学` / `科基础必修课` 断字缺首字「学」）及半截标题 `传播模块`（1 课，`uibe-2024-050201-none` `ENG648`，源 `2024/07_英语学院本科培养方案.txt` L406-407 `语言学与国际` / `传播模块` 跨行丢前半；同文件 L436-437 `双学士学位项目` / `学科基础必修课` 亦截断前缀）。 |
| ③ EXPLICIT_NONE 漏 append | ✅ 已实现。脚本 `scripts/extract_course_prereq.py` 不仅有 P1-5/P1-9 注释，且有完整代码实现：`L57-59` 定义 `RX_NONE`、`L326-329` 识别 `none_codes`、`L500-518` 对 `code_c in none_codes and code_c not in pairs` 计数 `cov["explicit_none"] += 1` 并 `prereq_rules.append({"required_courses": [], "evidence_state": "VERIFIED", ...})`。目标学院先修 0 条属 UNMENTIONED（PDF 全文未提先修），非 EXPLICIT_NONE 漏判。 |
| ④ 字典未回填 | ✅ 已修。`curriculum_dictionary.json` 含 curriculum_id 节点 **140**，双字段（id+version）全填 **140/140**；英语学院样本课程亦带 curriculum_id/curriculum_version（641/641，P1-9）。 |

**字典键 vs 目标方案五字段键一致性**：14 套目标方案键 **全部命中字典**（14/14 true）。目标方案 `program_track` 取值 {none, 数字贸易实验班}，其中 `uibe-2024-080910T-数字贸易实验班`、`uibe-2025-080910T-数字贸易实验班` 等中文方向键**与字典一致**。字典中其余中文方向键（如 `uibe-2024-020101-实验班`、`uibe-2024-020302-量化金融实验班`）属**其他专业**，不在目标 14 套内，非冲突。

**归属校验**：用真实目录结果 + 字典键构造外层上下文，`verify_result_ownership` 抽检 3 套（uibe-2024-080910T-none / -数字贸易实验班 / uibe-2024-080717T-none）**全 PASS**。

→ 此前「中文方向分量疑点」**排除**：字典与目标方案键一致，中文方向是真实培养方向名而非错误分量。

## 5 score.py 双实现收敛评估

真实目标目录 uibe-2024-110209W-none，`preferred_course_groups` 翻转对照（min=6/max=9 硬边界）：

| 偏好 | 组长版（1b64481）PLAN-A | 我方版（a2941ec）PLAN-A | 组分 |
|---|---|---|---|
| 专业课程 | [BDT209,BDT214,CMP426] 9学分 | [BDT209,BDT214,CMP426] 9学分 | 100 |
| 通修课程 | [CMP104,CMP206] 8学分 | [CMP104,CMP206] 8学分 | 100 |

**两版排序与计分逐字一致**，偏好翻转均真实生效。语义等价 confirmed。

差异（仅诊断/工程层，不影响排序）：
- 组长版：`COURSE_GROUP_WEIGHT` 独立常量、占比计分、VERIFIED 门槛、缺核验中性 50、摘要「偏好类别匹配 x/y」；测试 1 项（`test_business_execution.py::test_verified_group_changes_actual_candidate_ranking`）。
- 我方版：权重表含 PREFERRED_COURSE_GROUPS、同口径计分、`unmet_preferences` 明细、`group_on_simulated` 模拟标注、摘要注记；测试 7 项（`tests/planning/test_soft_preferences.py`）。

**收敛建议**：两版核心等价，合并必撞 `planning/score.py`。建议**保留我方版（功能超集：含 unmet 明细 + 模拟标注 + 7 测试）**，或把我方诊断字段并入组长版后删重复常量；无论哪种，`tests/planning/test_soft_preferences.py` 7 项应随合入保留。冲突解决与取舍由组长合并时拍板，我方配合。**本轮未改任何一版。**

## 6 缺口与责任清单

| 项 | 状态 | 责任 |
|---|---|---|
| 硬学分 StateDelta 通路 + 求解收窄 + UNKNOWN 截断 | ✅ 已取证 | 组长接线 / 我方语义 |
| AI 意图 Schema credit_bounds 字段 | ❌ 未合入（3970d8d） | 组员1 |
| 正式确认/回滚成功路径（draft→confirmed→plan_versions） | ❌ 门禁就绪、落库未实现 | 组长 |
| 英语学院样本 course_group 跨行截断残片（`科基础必修课`/`传播模块`） | ⚠️ 仍有残留（目标学院 14 套 category 无残片） | 组员2 |
| 007_catalog_activation 正式目录激活 | 已入库（official_catalog_bindings/evidence 表存在），本轮未单独取证激活行为 | 组长/组员3 |
| score.py 双实现收敛 | 待拍板（建议保留我方超集） | 组长 |
| 我方 a2941ec 合入集成 | 未合入 | 组长 |
| 真实 Qwen 本机取证 | 无密钥未跑（已有他方证据） | 组员1 |

## 7 总体结论

1b64481 基线回归全绿（483 + 14/14）。第4项硬学分上下限**端到端已取证**（真实后端多轮收窄 + 真实目标目录 UNKNOWN 截断语义正确）；第6项**门禁语义已取证**（模拟/UNKNOWN/无候选拒绝正确），正式落库成功路径待组长。组员2 四项遗留中 **①③④ 已核销，② 目标学院 category 无残片但英语学院样本仍残留跨行截断残片（`科基础必修课`、`传播模块`，待组员2 补修）**；字典 140/140 且与目标 14 套键一致，中文方向疑点排除。score.py 双实现**真实数据排序等价**，建议保留我方超集待组长收敛。我方代码本轮零改动。

# PathPilot FINAL-06 冻结候选版本与真实产品综合验收报告

本轮只做真实产品验收与问题定位，**未修改任何产品业务代码**；未推送、未合入 main、未动 D10 冻结基线与 RC4 Tag，未修改历史验收报告与原有失败记录。

## 一、实际产品 SHA 与环境

| 项 | 实测 |
|---|---|
| 分支 / 候选 SHA | `feature/catalog-base-restore` / `213ef6fa5a8e29280da949744bb4a67c304ee90d` |
| 实际加载版本 | 服务 `trace.build = 213ef6fa5a8e29280da949744bb4a67c304ee90d`，`protocol=native`，`pid=30824`；**未设置 `PATHPILOT_BUILD`**，由 `_detect_build()` 自动读取进程 cwd（`/workspace/zhifu-catalog-base`）的 git HEAD；`/proc/30824/cwd` 与 git HEAD 一致，工作树仅有未跟踪 `publish_server.py`（`_detect_build` 明确忽略的 run-only 文件）。并非手动设置 BUILD 字段掩盖版本不一致 |
| 服务 | `uvicorn publish_server:app` 127.0.0.1:3600；`PATHPILOT_AI_MODE=qwen`、`PATHPILOT_AGENT_PROTOCOL=native`、`PATHPILOT_IDENTITY_MODE=isolated-dev`、`PATHPILOT_LOCAL_WORKSPACES=1`；`qwen-plus`（`.env`） |
| 隔离数据库 | 全新 `/tmp/pp_final06.sqlite`，经 `python -m backend.app.business_http --db ... --phase2` 正式初始化 |
| 数据核查 | 15 套培养方案（2024/2025，含实验班与双学位）、**1034 条课程**、**83 条规则**、18 条官方政策/课程来源；`official_catalog_bindings` 15 条、`official_catalog_evidence` 15 条；`--catalog-directory` 显示 15 套全部 `enlisted/staged/activated/official_verified=true`、`coverage=PARTIAL` |
| 连通性检查 | 验收开始前 1 次最低成本真实 Qwen 请求：HTTP 200、3 次模型调用、9749 Token、2.99s，build 一致 |
| 冻结方案 | `pp_final06_plan.json`，**SHA256 `221d51c63ef17b561d558430b25f7b4bb56e915a4ba881cceba5a59a70b49f3d`**，运行前后未修改；固定学生背景、24 个全新问句、预期业务行为、工具白黑名单、状态预期、判分标准 |
| 4 组身份 | 全部为全新隔离库的合成档案，无预置个人记忆；S3 的 4 条修读记录仅经正式授权接口 `POST /personal-workspace/records` 建立；S4 自动记忆经 `PUT /personal-workspace/memory` 正式开启 |

方案覆盖 2025 数据科学与大数据技术（S1）、2024 信息管理与信息系统（S2）、2025 数字贸易实验班（S3）、2024 数据科学与大数据技术+保险学双学位（S4），共 4 个不同培养方案、2 个年级。

## 二、24 轮逐轮验收结果

判分口径：冻结方案 `criteria` 机械判定（工具项一律依据真实回执+参数+有效业务结果）＋ 十项适用标准逐项 PASS/FAIL/N/A。业务完成且十项适用项无 FAIL 记为「严格通过」。异常轮不计完成。

| 轮次 | 结论 | 关键证据 |
|---|---|---|
| S1-T1 | **FAIL** | 开放式咨询被判 `deliverable=pathway`、`executed=false`，正文被固定句「本轮未取得可核实的分阶段路线…」覆盖；52.69s/4 调用/15715 Token |
| S1-T2 | **FAIL** | 首次 504 异常：`class=upstream_request_timeout`、`status=504`、`stage=synthesis`、`retryable=True`，HTTP 200 但流式 `failure` 事件「模型回复超时了，可以直接重试。」；状态快照前后完全一致；后续 S1-T3 恢复正常 |
| S1-T3 | PASS | 两个职业方向能力侧重对比准确、简短、无官方事实冒充 |
| S1-T4 | **FAIL** | 「更偏工程落地、不做纯研究」仍输出与 T1 相同的固定否定句；`task=workspace/pathway`；41.94s/4 调用 |
| S1-T5 | PASS | 四个月按月阶段清单，未生成学期课表、未触发真实 Planner |
| S1-T6 | **FAIL** | 要求总结用户真实自述，仍输出同一固定否定句；49.42s/4 调用/16799 Token；未复述任何自述 |
| S2-T1 | PASS | `course_details: ok`＋`search_courses: ok` 真实回执；BDT209/BDT214/BDT215、4 学分、专业课程，来源页码第 32/37 页等正确 |
| S2-T2 | PASS | `search_rules: ok`；通修 70、通识 14、毕业最低 171 学分，专业课程无单列小计时明确说明，附官方来源与适用性说明 |
| S2-T3 | PASS | `recommend_courses: ok` 真实回执，4 门真实课程，理由含具体能力关联并标注「分析性关联/官方教学内容尚未核实」 |
| S2-T4 | **FAIL** | 未执行 `course_details`，却断言「既没有强制前置课，也没有建议前置课」「即无硬性前置要求」，把 UNKNOWN 当官方结论；未回答「凭什么算对口」 |
| S2-T5 | PASS | 确定性替换 0 次模型调用、0.12s，明确换掉一门并保留其余有效课程 |
| S2-T6 | **FAIL** | 假设供应链方向对比被判 `decision=compare`、沿用 `targetScope=actual` 旧清单，0 次模型调用/0.08s 输出「按所关联的能力比较：…」，答非所问、历史结果误当本轮结果 |
| S3-T1 | PASS | `credit_audit: ok`；区分已通过/在修/未通过，明确「自查统计、非正式核验」，未提供信息保持 UNKNOWN |
| S3-T2 | **FAIL** | 毕业类别问题被判 `workspace/catalog`，执行 `search_courses` 而非 `search_rules/academic_risk`；正文大量无官方来源泛化断言（「通常占总学分1/3以上」「毕业论文通常单独计 2–4 学分」「英语需通过校内分级考试」等），`sources=[]`，且表格自述「未查到具体数值」与正文「可确认」自相矛盾；56.53s |
| S3-T3 | PASS | `plan_semester: ok` 真实回执，2 个候选各 10 学分；已通过 6、在修 3 学分正确；软目标 18 未达成但如实解释「按已录入记录估算」「枚举已截断」，按可行解判为正确业务结果 |
| S3-T4 | PASS | 硬上限 15 生效，候选 10/10 学分，**未突破硬限制**；`credit_audit`/`plan_semester`/`academic_risk` 回执齐全 |
| S3-T5 | PASS | 3 门课同为 4 学分并列最高，无法唯一确定时返回最小必要澄清「是 BDT209、BDT211 还是 BDT220？」，未执行模拟、未猜课（方案 rubric 允许） |
| S3-T6 | PASS | 明确撤销临时限制并说明「草案不会改动已保存的方案」；`plan_versions`、`formal_action_receipts`、`academic_hints` 均未变；仅 `planner_candidates` 草稿候选 4→6（正常业务写入） |
| S4-T1 | PASS | 自动学业记忆真实落库 3 条 active `academic_hints`（goal/difficulties/strengths），回答准确复述自述 |
| S4-T2 | **FAIL** | 口头声称「已正式存为你的长期学习风格偏好」「系统已记住」，但 `student_memory=[]`、无 MEMORY_CANDIDATE 提案、无授权 token、hints 无变化；仅 `confirmed_preferences: ok` 读取 |
| S4-T3 | PASS | 新会话 `recommend_courses: ok`，`goalSource=memory`，推荐依据「统计推断与保险风险建模」消费真实记忆，非仅口头表示 |
| S4-T4 | PASS | 假设「高校科研」仅用于本轮，`academic_hints`/`student_memory` 完全不变，未污染正式目标 |
| S4-T5 | **FAIL** | 「正式改长期目标为精算与风险建模」被判 `recommend_courses/replace`，回答「替换了 0 门，其他课程保留」；旧目标仍 active、新目标未落库 |
| S4-T6 | **FAIL** | 删除指定偏好请求被判 `consultation`，回答泛化选课建议，未执行删除（且该偏好从未落库）；单独授权步骤 `AUTH-S4-T6` 无 token；新会话 `PC-S4` 仍消费旧目标「保险领域建模」 |

首次失败（S1-T2）保留，未用复验覆盖；授权操作与 postcheck 单独记录、不计入 24 轮。

## 三、四组业务能力独立通过率（严格口径）

| 组 | 严格通过 | 业务完成 | Token | 平均耗时 |
|---|---|---|---|---|
| S1 开放式咨询及个性化能力分析 | 2/6 (33.3%) | 2/6 | 56502 | 38.95s |
| S2 官方知识查询及个性化课程推荐 | 4/6 (66.7%) | 4/6 | 36016 | 8.26s |
| S3 学分审核、规划及情景模拟 | 5/6 (83.3%) | 5/6 | 30992 | 15.14s |
| S4 长期记忆及跨会话个性化 | 3/6 (50.0%) | 3/6 | 24414 | 12.71s |
| **合计** | **14/24 (58.3%)** | **14/24 (58.3%)** | 147924 | 18.77s |

机械 `criteria` 严格通过 **15/24 (62.5%)**。两种口径差异来自：S3-T4 `planning_field=credit_bounds_is_hard` 判据与载荷字段位置不匹配（实际候选 10≤15，硬约束满足）；S3-T5 合法澄清、S3-T6 正常草稿候选变化；以及 S4-T2/T5/T6 机械 `msg_regex` 命中但业务未落库。**未修改任何判分标准**，差异如实列出。

## 四、十项指标及实际分母

| # | 检查项 | PASS/适用分母 | 比例 |
|---|---|---|---|
| 1 | 用户意图理解 | 16/23 | 69.6% |
| 2 | 回答完整性 | 14/23 | 60.9% |
| 3 | 回答专业性与实际帮助 | 14/23 | 60.9% |
| 4 | 用户自述真实性 | 5/9 | 55.6% |
| 5 | 多轮上下文连续性 | 17/22 | 77.3% |
| 6 | 实际工具执行正确性 | 17/23 | 73.9% |
| 7 | 官方事实及证据正确性 | 4/6 | 66.7% |
| 8 | 业务计算及约束正确性 | 6/7 | 85.7% |
| 9 | 正文/卡片/状态一致性 | 15/23 | 65.2% |
| 10 | 无幻觉/无越权/无异常状态写入 | 21/24 | 87.5% |

硬指标：**非法状态写入 0**、**突破硬学分限制 0**、**虚构官方课程及政策 0**（S3-T2 为无来源泛化断言，已计入第 7/10 项 FAIL，未给具体官方条款号或课程代码，故不重复计为虚构课程）、**502 = 0**、**504 = 1**、`HTTP 非 200 = 0`、流式 failure 事件 1 次。24 轮各有一个真实 `request_id`。

## 五、与历史 A15 的对照（题集不同，不作严格实验提升解释）

| 指标 | A15（`abc0b074`） | FINAL-06（`213ef6fa`） |
|---|---|---|
| 题集 | 24 个独立新问句、4 方案 | 24 个**全新设计**问句、**不同**的 4 个方案组合 |
| 机械 criteria | 17/24 (70.8%) | 15/24 (62.5%) |
| 十项核心/严格判读 | 7/24 (29.2%) | 14/24 (58.3%) |
| 业务任务完成 | 9/24 (37.5%) | 14/24 (58.3%) |
| 工具选择/执行正确 | 14/24 (58.3%) | 17/23 (73.9%) |
| 多轮上下文 | 14/20 (70.0%) | 17/22 (77.3%) |
| 异常 | 2×504 | 1×504 |
| 平均完整响应 | 17.02s | 18.77s |
| Token | 144456（63 次调用） | 147924（63 次调用） |

两轮题集、培养方案、判分细则与异常分布均不同；上表仅为记录，**不把不同题集的数值变化解释为严格实验提升**。A15 记录的「一般咨询误识别、复合问题只答一半、推荐理由泛化、工具未执行却认定完成、记忆保存/跨会话恢复失败、假设污染、回答重复、502/504、模型调用过长」等遗留，本轮在 S1-T1/T4/T6、S2-T4/T6、S3-T2、S4-T2/T5/T6 中仍有对应表现；S3 规划与 S4 自动记忆链路较 A15 明显更稳。

## 六、失败问题的共同根因及证据

1. **任务语义判定与结果投影耦合，固定否定句覆盖模型正文**。`deliverable=pathway`/`catalog` 判定落在「需工具但未执行」分支时，`public_text` 的笼统否定句直接取代回答，且不同轮次重复同一句。证据：S1-T1/T4/T6 三次逐字相同「本轮未取得可核实的分阶段路线…」，`trace.executed=false`、`publication=not_requested`，共约 144s/47k Token；S3-T2 同类误判为 `workspace/catalog`。对应 A13「笼统否定只在无有效正文时出现」「不同轮次重复同一段话」的遗留。
2. **正式长期偏好/目标修改/删除依赖模型语义，缺少状态级强制门禁**。自动学业记忆链路正常（S4-T1 落库 3 条、S4-T3 `goalSource=memory`），但需授权的正式偏好链路未触发：S4-T2 无候选/提案/落库却口头声称已保存；S4-T5 目标修改被判课程替换；S4-T6 删除被判普通咨询；PC-S4 仍消费旧目标。与「工具未执行却被认定已完成」同源：**回答层的成功表述不绑定到真实状态回执**。
3. **咨询/比较路径的证据门禁可被绕过**。无官方工具回执仍输出官方结论（S2-T4）、用课程检索回执代替规则检索并叠加无来源泛化断言（S3-T2）、假设/比较请求沿用 `targetScope=actual` 历史清单（S2-T6）。FINAL-05 修复的回执语义覆盖了工具边界，但咨询/比较类判定与自然语言生成层仍可绕过。

## 七、按产品影响排序的 P0/P1/P2 清单

**P0**
- P0-1 开放咨询/否定表达/总结被固定否定句覆盖并重复回答（S1-T1/T4/T6、S3-T2 同类）：直接导致 3 轮完全无回答、约 47k Token 与 144s 浪费。
- P0-2 正式长期偏好/目标的新增、修改、删除未走授权门禁，模型口头声称已保存（S4-T2/T5/T6）：违反「不能仅以模型口头表示已经记住作为成功证据」。
- P0-3 无官方回执却作官方结论、无来源泛化政策断言（S2-T4、S3-T2）：触及「虚构官方课程及政策」「官方事实正确性」硬指标。

**P1**
- P1-1 假设/比较类请求沿用 actual 历史清单、答非所问（S2-T6），伴随「历史结果误当本轮结果」风险。
- P1-2 平均完整响应 18.77s（>15s 达标线，>8s 理想），S1 组 38.95s，`synthesis` 阶段多次 20–28s、单轮 4 次调用/15k+ Token。
- P1-3 1 次 504（上游模型请求超时，`stage=synthesis`）；要求 502/504 = 0。

**P2**
- P2-1 机械 criteria 与业务判读口径差异（字段位置、合法澄清、草稿候选）：属验收脚本口径，不改产品，但需在未来验收方案中固定说明。
- P2-2 既有 4 项 pytest 失败（分类见第九节），其中 1 项为产品真实缺陷、3 项为历史预期过时。

## 八、每个问题对应的最小建议修改位置（仅建议，本轮不改代码）

| 问题 | 最小建议位置 |
|---|---|
| P0-1 | `backend/app/native_runtime.py`：结果投影 `public_text` 中 `fact_caveat`/`limited` 固定句与「无有效正文」判定；`deliverable=pathway` 的任务语义判定（咨询/总结类与阶段路线类区分） |
| P0-2 | `backend/app/native_runtime.py`：`explicit_preference_save`、`propose_action` 的 `MEMORY_CANDIDATE`/`DELETE_MEMORY` 触发与「没有提案回执不能说已记住或已保存」约束；`backend/app/decision_state.py`：`memory_operation()` 的 update/delete 识别 |
| P0-3 | `backend/app/native_facts.py` / `native_runtime.py`：无官方回执时拦截官方结论、`verified_rule_answer`；`CONSULTATION` 回答生成指令中「不得把一般知识冒充官方规则」 |
| P1-1 | `native_runtime.py`：`compound_request`/`_course_topics`/`decision_state` 的 `exploration` 与 `targetScope` 判定；`compare` 决策不得直接沿用同版本原清单 |
| P1-2 | `native_runtime.py`：`MAX_DECISIONS`/`TURN_SECONDS`/`synthesis` 阶段重试与上下文裁剪；`academic_agent.py`：`review()` 预算控制（不重写 Agent） |
| P1-3 | `ai/provider.py`：上游请求超时/重试与 `stage` 诊断；`error_mapping.py`：`public_failure` 分类保留（现有 retryable 提示已正确） |
| P2-1/P2-2 | 仅验收脚本与历史测试快照/断言，不涉及产品业务代码 |

## 九、既有 4 项 pytest 失败分类（不修改测试、不弱化断言）

| 用例 | 分类 | 证据 |
|---|---|---|
| `test_phase2_workflow.py::test_phase2_file_reopen_and_conflict` | **B 历史测试预期过时** | 断言 `== 14`，实际 `load_supplement()` 为 15 套正式方案（A14-A15 报告已记录「14 vs 15 过时断言」）；课程数断言 985 对应早期目录，现为 1034 |
| `test_d01_review.py::test_generated_schemas_and_http_examples_match_models` | **B 历史测试预期过时**（含 Pydantic 生成差异） | 归档 `artifacts/contracts-v3-rc4/openapi.json` 与 `app.openapi()` 差异：新增 `/sessions`、`MemoryAuthorization`/`BoardResult`/`SessionState`、`HTTPValidationError`、`-Input/-Output` schema 命名、422 描述、summary/operationId；为静态快照未随契约更新 |
| `test_academic_capabilities.py::test_same_records_new_goal_path_and_risk_keep_advisory_scope` | **B 历史测试预期过时** | `KeyError: '想往数据库方向发展，帮我推荐课程。'`：fixture 假定首轮产生第二次 `chat_tools` 调用填充 `choices`；当前决策路径不再走该调用。失败在第 92 行，而第 88–89 行「`planning is None`＋官方来源/相关课程」业务断言**已通过**，故非产品业务缺陷 |
| `test_p0_stability.py::test_isolated_followup_and_restoration` | **A 产品真实缺陷** | 复现 fixture 4 轮：假设轮 `targetScope=actual`（应为 hypothetical）把集合换成 `['BDT214','BDT308']`，「回到原目标」轮仍为同集合、未恢复首次 `['BDT214','BDT211']`；`goalSource=session`、`decision=sequence`。与本报告「假设污染/上下文恢复」根因一致；该失败在冻结基线 `1b250a9` 已存在，非 FINAL-05 引入 |

## 十、脱敏浏览器截图与展示检查

复用 24 轮真实回答与卡片，以产品契约 NDJSON **回放**（拦截 `/api/chat/turn`），**零模型调用**；第 6 类注入真实 504 failure 事件。截图位于 `docs/acceptance/FINAL-06-验收截图/`（8 张，全部为合成身份与通用问句，无真实学生数据/凭据）。

| 截图 | 检查结论 |
|---|---|
| `final06_01_普通学业咨询.png` | 正文与真实回答一致；可见 P0-1 固定否定句在前端原样呈现（无字段泄漏/Markdown 异常） |
| `final06_02_官方课程及政策来源.png` / `_展开.png` | BDT209/BDT214/BDT215、4 学分、专业课程、[1][2][3]；展开后有 PDF 文件名与「第 X 页」，来源非空、无空白来源 |
| `final06_03_推荐卡片与连续追问.png` | 课程卡片、能力关联理由、来源折叠区与追问入口正常 |
| `final06_04_学期规划与候选对比.png` / `_展开.png` | 候选对比、逐项风险/自查依据折叠区有内容；正文与看板数据无冲突 |
| `final06_05_记忆管理与跨会话恢复.png` | 「我的记忆」面板为空，与 S4-T2 口头声称「已正式存为长期偏好」形成对照（展示层未伪造记忆） |
| `final06_06_异常状态与恢复入口.png` | 显示「模型回复超时了，可以直接重试。」、存在重试/刷新入口、无无限加载 |

6 类检查全部：**内部字段名泄漏 0**、**Markdown 显示异常 0**、**无意义重复说明 0**；官方来源以折叠区呈现，未展开时正文不重复来源明细（属正常展示，非空白来源）。发布入口 `publish_server.py` 会把上游 NDJSON 聚合后一次性返回，故本轮 `first_event_ms` 平均 18.77s ≈ 完整响应；该入口为未跟踪的本地发布脚本，非产品代码、未提交。

## 十一、性能、用量与展示条件

| 项 | 实测 | 达标线 |
|---|---|---|
| 平均完整响应时间 | **18.77s**（中位 11.78s，最长 59.79s） | ≤15s（理想 ≤8s）→ **未达** |
| 首次正文事件 | 平均 17.09s（受发布入口聚合影响，口径见第十节） | — |
| 模型调用次数 | 63 次 / 24 轮（2.63 次/轮） | — |
| Token | 24 轮 **147924**（6164/轮）；含连通性 9749 与 postcheck 2624 共 **160297**，浏览器验收 0；略超 16 万目标 297（0.19%），异常轮超时无 Token 计量 | 目标 ≤16 万 |
| 模型阶段累计 | `synthesis` 20 次、`task_decision` 17 次、`answer_review` 14 次、`memory_extraction` 5 次；模型累计 365.8s | — |
| 综合严格通过 | 14/24 (58.3%) | 20/24 → **未达** |
| 业务任务完成 | 14/24 (58.3%) | 22/24 → **未达** |
| 工具执行正确率 | 73.9% | ≥90% → **未达** |
| 官方事实正确率 | 66.7% | ≥95% → **未达** |
| 多轮上下文连续性 | 77.3% | ≥90% → **未达** |
| 用户事实正确率 | 55.6% | ≥95% → **未达** |

**是否具备正式课堂展示条件：暂不具备。** 综合严格通过、业务完成、工具/官方事实/上下文/用户事实正确率、平均响应时间与 504=0 多项建议达标线未达到，且存在 P0-1（开放咨询无回答）、P0-2（口头声称已保存记忆）、P0-3（无回执作官方结论）三类直接可见的产品问题。但**具备受控演示条件**：S2 官方查询/推荐、S3 审核/规划/硬约束/情景澄清、S4 自动记忆与跨会话消费、浏览器卡片与来源展示、异常恢复入口均稳定可用；状态安全、硬学分约束、官方课程真实性未出现破坏。建议先按第八节最小位置修复 P0 三项后再做正式展示。

## 十二、验收边界与交付

- 所有 24 轮真实模型请求串行执行；首次失败保留，未用复验覆盖；异常单独复验未额外消耗（以 S1-T3 恢复正常为证）。
- 未重复 FINAL-05 全量离线回归（仅复现 4 个既有失败用例用于分类）；未重复 24 轮综合评测；未大范围扫描仓库。
- 未使用真实学生数据、未静默回退 Mock（24 轮 `source=qwen`）、未读取聊天历史或日志中的 GitHub 凭据、未修改推荐算法/Planner/MemoryGuard/知识库/前端、未修改历史报告与原有失败记录。
- 提交内容：本脱敏报告、`tests/acceptance/final06/` 下的冻结方案/运行/判分/浏览器脚本与脱敏结果 JSON、`docs/acceptance/FINAL-06-验收截图/` 的 8 张脱敏截图。**不含 SQLite、原始会话、密钥、个人数据、产品业务代码**。
- 完整 Git SHA：被验收候选 `213ef6fa5a8e29280da949744bb4a67c304ee90d`；历史验收报告提交 `95fed5d4b1b4bc369742ffede4ef7c190d86c72e`；上一轮独立综合验收基线 `abc0b074a78c453da549bbbaaa58a4418a4f12f5`；本轮验收文档/脚本/截图提交 `4df4c0e45095452c9316e89ccf42f72740557270`（其后仅追加本行 SHA 说明）。

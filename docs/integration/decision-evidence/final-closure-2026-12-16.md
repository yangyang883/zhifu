# PathPilot 智辅：稳定性最终收口开发检查点（2026-12-16）

基线：`codex/academic-memory-v2` `761007cb5f186848ff863660be137988a1761ce7`（实际产品代码基线 `cd4601866c22d13f34956ca72699b04a202700fc`）。本轮在独立分支 `feature/member1-final-closure` 完成本地提交；未改动 `main`、D10 冻结实验基线和 RC4 Tag，未合入 `main`。验收只使用全新隔离 SQLite（`.venv/acceptance-closure/pathpilot-local.sqlite`）与合成身份 `workflow-demo`，未读取真实学生档案，未回退 Mock。

## 本轮代码修改

| 文件 | 修改 | 对应问题 |
| --- | --- | --- |
| `backend/app/native_runtime.py` | 非法 `target_scope` 不再统一降级为 `temporary`，改由用户原文证据推导（假设/临时/真实）；无原文证据的 `temporary` 回退 `actual`；显式保存长期偏好不再落入 `confirmed_preferences` 只读路径；明确的长期保存表达统一触发 `propose_action(MEMORY_CANDIDATE)`；政策问题及追问固定先取 `search_policies` 回执，无回执不生成政策规定；强化 `policy_explanation` 的数字、条款、要求句与现行适用性过滤 | README 下一轮问题 1、3、4；任务书二/四/六 |
| `backend/app/academic_memory.py` | `asserted()` 拒绝“不变/没变/维持/照旧”等无变化陈述作为新偏好，`credits` 必须有明确数字学分 | 任务书四；README 问题 2 |
| `tests/test_final_closure.py` | 新增 6 项回归：作用域证据、临时作用域隔离防护、显式保存路由、无变化偏好与重新求解、政策追问强制检索、政策答案证据过滤 | 防止回退 |

## 校验结果（本轮实际执行）

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| Python 全量回归 | **810 passed**（69.84s） | 基线 804 + 本轮 6 项新增；原有断言未弱化 |
| Planner 独立评测 | **14/14 PASS** | `python -m eval.run_planner_eval` |
| Vue 类型检查与生产构建 | 通过 | `vue-tsc --noEmit && vite build`，1603 modules，dist 正常生成 |
| Vitest | **10/10 passed** | `npm test` |
| Playwright 工作台回归 | **10/10 passed** | `npx playwright test e2e/workbench.spec.ts`（Edge） |
| 真实 Qwen 最小可用性 | 通过 | `qwen-plus` 最小 JSON 请求 526ms 返回 `{"ok":true}`，无账务异常 |
| 真实浏览器业务链路 | **core 流程通过** | 独立端口 8072/4272 + Edge，7 轮全部 `source=qwen`、`status=ok`；截图与原始合成日志仅留在本机 `.venv/acceptance-closure/`，未提交 |
| 求解器配对重放 | 通过（开发诊断） | `python -m eval.replay_personalization`：30 行；ranked/reversed 目标命中 24 次 vs 无目标 6 次；首门命中 10/8 vs 2；全部 ≤12 学分、unknown=true |
| 组合官方要求检索 | 通过（所测范围） | 单问返回 `search_rules: ok`、3 条来源：专业必修 45、通识课程 14、毕业总 170、课程学分 142、实践 28 |

## 真实 Qwen 关键行为复现（合成库）

- **非法作用域修复**：浏览器 core 第 2 轮模型输出非法 `target_scope`，修复后 trace 为 `targetScope=actual`、`publication=published`，第 3 轮可复用同版本原清单完成 `sequence`；修复前同类模型输出会降为 `temporary`，导致推荐快照丢失、下一轮 `missing_snapshot`。
- **假设隔离**：第 4 轮“如果换成人工智能算法研究…”`goalSource=hypothetical`、返回 6 门与 AI 方向相关课程；自动记忆仍是 `goal=以后想做Java后端开发`、`strengths=只会基础语法`、`credits=15学分`，真实目标未被覆盖。
- **显式保存长期偏好**：输入“以后我选课都优先选专业课程，请帮我记住这个长期偏好。”现产生 1 条 `pending` 记忆候选与本机确认提示，不再走 `confirmed_preferences: ok` 后声称“已记录/待确认”。自动记忆开启时由 `academic_memory` 提取并由设置管理，关闭时不生成自动条目。
- **无变化偏好不阻断重新求解**：自动记忆已存 15 学分后，第 6 轮“下学期最多只能修12学分…”生成 2 套 12 学分方案；第 7 轮“取消刚才的学分上限，长期偏好不变，再算一版方案。”执行 `credit_audit/recommend_courses/plan_semester/academic_risk`，生成 2 套 15 学分方案（软目标 15，无 12 硬上限），长期偏好仍是唯一 1 条 15 学分，未被误判为新增。
- **政策追问**：第 1 轮“对外经济贸易大学学士学位授予办法…”与第 2 轮“那这份文件是哪一年发布的？现在对2024级学生适用吗？”均先调用 `search_policies: ok`；修复前第 2 轮工具为空仍自行生成具体文号、发布日期与适用结论。无政策回执时正文不再输出学校具体政策规定。
- **少于要求数量**：证据不足时允许返回少于要求数量（本机探针返回 3/6 并标记 `fewer_eligible_matches`），未凑数推荐无关课程。

## 27 项产品差距逐项标记

> 原“27 项清单”未随当前分支文件提供，以下按任务书与 README 五类差距还原为 27 项，逐项给出本轮状态。仅具备真实回执或已执行回归的能力标记 PASS（所测范围）。

| # | 差距项 | 状态 | 依据与剩余限制 |
|---:|---|---|---|
| 1 | 统一任务语义解码与枚举归一化 | PASS | `decode_dependency` 单一契约，810 项回归通过 |
| 2 | 非法 `target_scope` 不再统一降级 `temporary` | PASS | 第 2 轮非法值按原文回退 `actual`，快照发布成功 |
| 3 | 作用域需原文证据（实际/临时/假设） | PASS | 假设句→`hypothetical`；无证据 `temporary`→`actual` |
| 4 | 只读会话快照与正式写入权限区分 | PASS | 假设/临时仍禁用 `plan_semester/draft_records/propose_action` 写入 |
| 5 | 任务判断失败不误转咨询/推荐/操作 | PARTIAL | 保护性回退与既有回归通过；仍依赖模型初判，不能证明任意句 |
| 6 | 歧义/缺任务回澄清或只读 | PARTIAL | 既有回归通过；未对任意自然语言覆盖穷举 |
| 7 | 假设改方向重新分析并真实推荐 | PASS | 真实浏览器第 4 轮返回 6 门 AI 相关课程 |
| 8 | 假设不沿用冲突真实职业目标 | PASS | `goalSource=hypothetical`，候选按 AI 目标检索 |
| 9 | 假设不覆盖真实目标/记忆/正式规划 | PASS | 第 4 轮后自动记忆目标仍为 Java 后端 |
| 10 | 验证模型输入、工具参数、最终候选 | PASS | 检查 trace、goal 来源、候选列表与学分 |
| 11 | 明确保存长期偏好产生待确认候选 | PASS | 真实探针生成 pending 候选与授权提示 |
| 12 | 读取已确认偏好不重复提案 | PASS | 既有回归 + 显式保存路由不读取 |
| 13 | 自动记忆与手动确认边界 | PASS | 关闭自动记忆时显式保存走 pending；开启时只存合法条目 |
| 14 | “长期偏好不变”不被当成新偏好 | PASS | `asserted` 拒绝无变化陈述；第 7 轮偏好仍仅 1 条 15 学分 |
| 15 | 长期记忆完整闭环（提取→保存→新会话→消费→修改→删除→不再消费） | PARTIAL | 新会话读取与 Planner/推荐消费真实通过；修改/删除仍由既有单测覆盖，未在本轮真实模型全程重跑 |
| 16 | 职业目标变化后推荐合理变化 | PARTIAL | 假设方向变化已验证；真实目标切换本轮未重跑 |
| 17 | 能力分析反映基础与真实缺口 | PARTIAL | 能力咨询正常，逐项缺口对照仍依赖模型表述 |
| 18 | 已有课程解释、排序、替换、反向分析 | PARTIAL | `sequence` 真实通过；`replace/lower/difference` 为既有回归 |
| 19 | 替换一门保留其他有效课程 | PARTIAL | 既有结构化回归通过，本轮未新增真实模型对照 |
| 20 | 学习顺序符合一般依赖与已核实先修 | PARTIAL | 真实返回学习顺序并标注先修待核验；完整官方先修覆盖仍受限 |
| 21 | 依据不足允许少于要求数量、不凑数 | PASS | 真实探针 3/6 且 `fewer_eligible_matches`；本轮浏览器 core 要求 6 返回 6 属有效命中 |
| 22 | 官方事实须由真实知识工具核验 | PASS | 政策/规则/目录均通过本轮工具回执；无回执不输出学校政策 |
| 23 | 政策及追问必须调用知识工具 | PASS | 修复后两轮均 `search_policies: ok` |
| 24 | 版本、历史、现行性、适用范围区分 | PARTIAL | 历史原件标记“现行性待核验”，过滤未经证据支持的年份/条款/现行结论；语义级改写仍需模型约束 |
| 25 | 跨课程、通识通修、专业要求、毕业规则组合完整性 | PASS | 本轮组合问句 `search_rules: ok`，返回 3 条来源覆盖 45/14/170/142/28 要求（所测范围） |
| 26 | 全量 Python、Planner、Vue、Vitest、Playwright 回归 | PASS | 810、14/14、typecheck+build、10/10、10/10 全通过 |
| 27 | 九组真实流程 + 至少三组新增泛化场景 + 独立盲评 | TODO | 本轮在隔离库重跑真实浏览器 core 流程（7 轮全 qwen ok）；其余 8 组、新增 3 组与独立盲评未在本轮预算内重跑；`eval/decision_evidence.py` 全流程导出待 9 组齐备后执行 |

## 实验与边界

- `eval/replay_personalization.py` 为开发诊断，不是独立盲评；ranked 与 reversed 总命中相同，说明目标信号影响“是否纳入排序”，但对同质候选的先后区分有限。结论不可当作推荐正确性金标准。
- 真实 Qwen 测试为串行、合成数据；未读取真实档案、未使用 Mock 兜底。模型仍存在措辞波动和未覆盖任意自然语言表达的风险。
- 未改动 `main`、RC4 Tag、D10 冻结实验基线；本分支仅作为本地收口提交，等待最终验收后再决定是否合入。

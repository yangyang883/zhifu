# PathPilot FINAL-07B 个性化长期记忆完整生命周期专项修复报告

在当前 `feature/catalog-base-restore` 最新本地 HEAD（`f8f8225293e4538d5a098c4bf37e8e38f8f2fcd5`，FINAL-07A 完成态）上继续，保留 FINAL-07A 全部修改。本轮只修长期记忆业务，未动推荐评分、Planner 求解、知识库、MemoryGuard 结构、授权机制、测试标准与冻结基线。

## 一、共性根因

读取 FINAL-06 报告 S4-T2/T5/T6 后逐层检查 `academic_memory.py`、`decision_state.py`、`native_runtime.py`、`memory/{service,classifier,lifecycle,preferences,scope}.py`、`chat_context.py`、`session_board.py`、`intent_gateway.py`、产品正式入口 `PUT /personal-workspace/memory` 与「确认 <token>」授权链路，确认三个失败同源：

**记忆业务没有独立任务类别**。明确记忆操作依赖模型语义分类，因而落到三条错误路径：正式保存被当普通咨询（口头宣称已保存，无提案/落库）、目标修改被 `followup_on_prior` 判为推荐清单 `replace`、删除偏好被判 `consultation`。同时词表有三处共性缺口：保存动作词表不含「存成/设成/定成」等通用表达、`leaves_scenario` 把「之前那个方向不要了」误判为退出假设、refuse 正则把「类别的自动记忆」里的「别」当否定词。

## 二、实际修复

| 文件 | 修复 |
|---|---|
| `backend/app/decision_state.py` | 新增 `MemoryRequest`/`memory_contract()`：把自然语言收敛为「操作 + 对象 + 是否需授权 + 是否歧义」，区分 add/read/update/replace/unchanged/revoke_temporary/delete/clear/explore/refuse；新增 `formal_save_request()` 作为正式偏好保存的单一判据；扩展保存动作词表与跨分句句末保存请求；收紧 `leaves_scenario`、refuse 正则；排除「按我保存的偏好」等引用型表达 |
| `backend/app/native_runtime.py` | `evidence_decision` 增加确定性记忆门禁（不调用任务分类模型）：记忆操作统一钉在 advice 路径，禁止继承上轮推荐对象、禁止 `followup_on_prior` 复用、禁止额外目标抽取；正式偏好 add/replace 触发 `MEMORY_CANDIDATE` 提案，delete/clear/replace 走 `DELETE_MEMORY`/`MEMORY_CANDIDATE` 授权链路；`explicit_preference_save` 委托共享判据；新增 `memory_status_note()` 把回答的成功表述绑定到真实提案/写入/删除回执；歧义时最小澄清；prompt 按契约区分「待授权」与「已生效」 |
| `backend/app/academic_memory.py` | 支持清空指定类别记忆（`_MEMORY_INTENT`、delete quote 词表、提取提示）；`asserted()` 增加推测/推断措辞门槛，模型推断不得作为本人明确自述持久化 |

A-E 五类边界：A 普通个人信息由 opt-in 自动学业记忆的结构化提取承载；B 正式长期偏好保留既有 MemoryGuard 候选/确认/撤销/授权回执；C 临时条件只进 `session_limits`；D 假设表达只用于本轮；E 模型推断被 `asserted` 拦截。重复授权由 `MemoryService.persist_candidates` 内容去重、`MemoryLifecycle.receipt` 与幂等 execute 覆盖，未改动这些机制。

## 三、真实验收证据

全新隔离 `/tmp/pp_final07b.sqlite`（`--phase2` 正式初始化，15 套方案）、全新合成身份 `5aa55daa312c9961`（2025 数据科学与大数据技术+保险学双学位），`student_memory`/`academic_hints`/`hint_settings`/`chat_sessions` 初始均为 0；自动学业记忆经产品正式入口开启（HTTP 200，`enabled=true, revision=1, items=[]`）。服务 `uvicorn publish_server:app` 127.0.0.1:3700，`native` + `qwen-plus`，`trace.build=f8f822…-dirty`（工作树含本轮未提交修复，未手动设置 PATHPILOT_BUILD）。冻结方案 `pp_final07b_plan.json` SHA256 `2f0da7c93a5b5e2199d8f1326371a65564b0119ad10c4dc47ad7e123b926bb9e`，运行前后未改。8 轮全部 HTTP 200、无 502/504、无 failure 事件。

| 轮 | 真实业务参数与 SQLite 状态 |
|---|---|
| C1 自然表达目标/学习特点 | `academic_hints` 0→4：goal「以后想做保险精算方向的数据建模」、strengths「写 Python 还顺手」、difficulties「概率统计一直学得吃力」、method「平时更习惯周末集中啃难点」，均 active；回答准确复述 |
| C2 明确保存正式偏好 | `student_memory` 0→1（pending `target_credits=12`），`intent.business_action=CONFIRM_MEMORY`，`memory_authorization.token` 存在；回答「长期偏好待确认。请在『我的记忆』中核对后授权。」；0 次模型调用/0 Token/0.07s |
| A1 授权（单独记录） | 「确认 <token>」→ `status=confirmed`、`state_version=1`；重复授权答「该记忆操作已处理。」，`memory_action_receipts` 仍 1 条 |
| C3 新会话恢复 | 新 session，`goalSource=memory`，回答复述真实自述（概率统计吃力、精算建模目标、Python），不索要背景 |
| C4 Planner 消费尝试 | `plan_semester: unavailable`（`plan_unknown_courses count=4`，该方案 PARTIAL 覆盖）、`search_courses: ok`；`execution` 如实为 succeeded=false，回答不冒充已求解 |
| C5 明确更新长期目标 | `memoryOperation=update, memorySubject=goal`，`academic_hints` 4→5（旧 goal superseded、新「精算与风险建模」active），`student_memory` 不变，未进 `recommend_courses/replace` |
| C6 保持长期偏好不变 | 无新增提案、`student_memory` 无变化；首次运行被模型判 `recommend_courses`（残留问题，见下）；推荐卡 `stated_background` 含「目标学分 12」，`goal` 为「精算与风险建模」——**已确认偏好与自动记忆被推荐业务参数真实消费**，非口头表示 |
| C7 删除指定记忆 | `intent.business_action=DELETE_MEMORY`，回答「请回复『确认 …』授权本次记忆操作。」（未宣称已删除），0 Token |
| A2 删除授权（单独记录） | 「确认 <token>」→ `status=deleted, revision=2`，历史行与内容保留；重复授权「该记忆操作已处理。」，`memory_action_receipts` 2 条无重复 |
| C8 再建会话验证 | 新 session，`memories=[]`、`memory_authorization=null`，回答不含 12 学分旧偏好且仍消费新目标与自述 |

删除后分层状态检查（`/tmp/pp_final07b_state_check.json`，只读、0 模型调用）：`db_status_deleted`、`history_row_preserved`、`receipts_no_duplicate`、`effective_state_without_old_preference`（`ChatContextBuilder` 重建上下文，无 `target_credits`）、`effective_preferences_empty`、`board_without_old_preference`、`answer_without_old_credit`、`new_goal_active` 全部为 true。即数据库、会话缓存（`chat_turn_state`/`advice.focus`）、个人画像、`confirmed_preferences`、推荐/Planner 输入 `effective_state`、模型上下文均不再消费旧偏好；`status='deleted'` 的历史行与 `superseded` 的旧目标仍可审计。

**补充复验（单独记录、不覆盖首次结果、不计入 8 轮）**：针对 C6 首次暴露的「保持不变被判推荐生成」增加确定性门禁（无其他业务动作时 `unchanged` 直接 advice，复合求解轮不受影响），重启服务后在同库复验该原句：`decisionBasis=保持长期偏好不变，不生成新增操作`、`memoryOperation=unchanged`、`tools=[]`、无推荐卡、`publication=not_requested`，回答正常回应状态确认；2791 Token/2 次调用/7.23s。

## 四、新增回归

`tests/test_p0_final07b_memory_lifecycle.py`（43 例）：三个历史失败原句离线复现、不同措辞的正式保存/目标修改/删除/清空泛化、A-E 五类边界、引用型表达不误判、歧义最小澄清、回答与真实状态一致、去重/删除后有效记忆与历史分离、真实业务边界不回退。验收脚本 `tests/acceptance/final07b/{pp_final07b_make_plan,pp_final07b_run,pp_final07b_recheck,pp_final07b_state_check}.py`。

全量回归：**1098 passed / 4 failed**；4 项失败与 FINAL-06 冻结基线完全一致（3 项历史预期过时、1 项 `test_p0_stability` 假设恢复真实缺陷），用 HEAD 基线副本复现确认非本轮引入，未修改任何测试或判分标准。

## 五、剩余问题

1. C4 的 `plan_semester` 因该双学位方案 4 门未知课程返回 unavailable（PARTIAL 覆盖），未能在本轮直接取得 Planner 成功回执；已确认偏好的真实消费由 C6 推荐卡业务参数证明。
2. 正式长期偏好仍是结构化键（如 `target_credits`）；「先摆例子再讲理论」这类自由文本偏好不会被静默保存，只会得到待授权提案或最小澄清，符合「不谎称已保存」但不支持该类内容持久化。
3. 复合轮「删除记忆 + 一句选课建议」优先走授权门禁，本轮只返回授权说明，未同时生成建议文本。
4. FINAL-06 记录的 4 项 pytest 失败未在本轮范围内修复（不属长期记忆业务）。

## 六、用量

真实 `qwen-plus`：8 轮核心业务 54583 Token / 26 次调用；补充复验 2791 Token / 2 次调用；授权与状态检查 0 Token；合计 **57374 Token / 28 次模型调用**。8 轮平均完整响应 14.75s（含 C1 29.72s、C4 29.02s）。

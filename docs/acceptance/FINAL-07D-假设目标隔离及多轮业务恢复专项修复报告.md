# FINAL-07D 假设目标隔离及多轮业务恢复专项修复报告

## 一、复现与真实根因

在 `2e0ca90`（FINAL-07C HEAD）上运行 `tests/test_p0_stability.py::test_isolated_followup_and_restoration`，失败于第 4 轮：

```
assert {'BDT214','BDT308'} == {'BDT211','BDT214'}
```

未修改原断言。逐轮 dump `chat_turn_state` 与 `recommendationTrace` 后确认三层共性根因：

1. **假设语义被对象复用抢占**。`followup_on_prior("假设方向换成算法研究，推荐两门课程", 正式快照)` 返回 `replace`（S2-T6 的同类句返回 `compare`），使 `conditional_follow=True`、`hypothetical=False`。于是「假设轮」被当成对正式清单的替换：不重跑目标能力分析、不重新召回目录，只把一门课换掉，并把假设结果写入 `advice.last_recommendation`／`advice.focus`／`advice.skills`／`advice.self_report`，正式快照与个人画像一同被污染。这与 FINAL-06 报告 S2-T6「沿用 `targetScope=actual` 旧清单」、第九节 `test_p0_stability`「假设轮 `targetScope=actual` 应为 hypothetical，回到原目标未恢复」完全同源。
2. **场景续问没有绑定场景快照**。`advice.scenario` 虽已落库，但 `following` 轮仍用正式 `advice.last_recommendation` 与正式 `focus` 计算 `followup_on_prior`，`hypothetical` 又被 `and not conditional_follow` 关掉，导致一次假设追问就把假设结果写进正式状态。
3. **退出表达覆盖不足**。`leaves_scenario()` 不识别「回到原目标」「按照我原本的目标规划」「继续之前的推荐」「暂时不考虑刚才的假设」；`trace.targetScope` 在场景续问里也仍写 `actual`，出现「状态已隔离但诊断仍写实际」的不一致。

## 二、实际修复（2 个产品文件，+55/−11）

| 文件 | 改动 |
|---|---|
| `backend/app/decision_state.py` | 扩展 `leaves_scenario()` 的退出语境与结构：回到原目标/原来的方向、按我原本的目标、继续之前的推荐、恢复推荐清单、暂时不考虑假设；保留 FINAL-07B 的「放弃某个对象 ≠ 退出假设」约束（「之前那个方向不要了」仍不判退出）。 |
| `backend/app/native_runtime.py` | 新增 `opens_scenario()`：明确新假设方向/任务优先于沿用上轮推荐对象；`scenario_opening` 禁用 `conditional_follow` 并计入 `fresh_direction`；`following` 时把 `prior_advice`/`saved_skills`/`focus` 绑定到场景快照；`hypothetical` 判定不再被 `conditional_follow` 关掉；新假设轮强制 `need.reuse=False, recommendation=new`，清空 `scope.previous_advice`，保证重新抽取目标能力与真实召回；统一 `trace.targetScope=hypothetical`（temporary 条件保留原值）；上下文追问与 follow-route 的作用域说明按场景区分。 |

未改推荐评分权重、课程能力标签、Planner 求解、官方资料与前端，未删除或弱化任何既有测试。正式目标更新仍走 `memory_contract`／自动学业记忆与现有授权状态规则；退出假设且无可恢复对象时沿用既有 `missing_snapshot` 最小澄清，不虚构历史清单。

## 三、离线回归

- 原有 `test_p0_stability.py::test_isolated_followup_and_restoration` **由 FAIL 转 PASS**（断言未改）：真实集合 `{'BDT214','BDT211'}` → 假设集合 `{'BDT209','BDT215'}` → 假设续问保持假设集合 → 退出恢复真实集合，且模型目标能力分析恰好 2 次。
- 新增 `tests/test_p0_final07d_scope_isolation.py`（28 例）：作用域词泛化正反例、真实目标/退出/续问/临时/元问句边界、对象复用不得压过新假设（含 S2-T6 的 compare 形状）、真实目标更新的授权路径、无快照不虚构清单，以及 5 轮集成生命周期（模型输入不含旧目标、正式状态键与 SQLite 持久表在假设轮前后完全一致）。
- 全量 `1172 passed / 3 failed`；3 项均为 FINAL-06 第九节分类的 B 类历史预期过时（15 vs 14 方案、openapi 静态快照、fixture 假定模型调用路径）。修复前为 4 failed，减少的正是 A 类真实缺陷 `test_p0_stability`。

## 四、真实 qwen-plus 6 轮连续验收

全新 `/tmp/pp_final07d.sqlite` + 全新合成身份 `73bc9c89cd30bc7a`（2025 级 `uibe-2025-080910T-none`），无预置记忆；自动学业记忆经产品正式入口开启并单独记录（不计入 6 轮）。冻结方案 SHA256 `864fbd1e08899f747d06861b34748fcf5cf1dda8a105e57c6fc7e93269d3cf22`；主会话 `a8ee76…`，核查会话 `bb0367…`。

| 轮 | 真实业务与 SQLite 证据 |
|---|---|
| D1 | `academic_hints` 0→4 条 active（goal／strengths／difficulties／interest）；`advice.skills.goal=以后想做数据库系统开发`；`student_memory=[]` |
| D2 | `recommend_courses: ok`，`extraction.call=ok`（5 项能力：数据库系统原理等），目录 `searched=306 / eligible=306`，评分 `semantic_rank/gap` 齐全；候选 `AIF111, BDT209, BDT102`；正式快照 `scope=actual` 落库 |
| D3 | `targetScope=hypothetical`、`goalSource=hypothetical`、`goal=算法研究`；**重新**抽取 4 项能力（算法设计与分析等，与 D2 无交集），`searched=306`，候选 `BDT102, BDT201, BDT211`；与 D2 仅共享 `BDT102`（合法共同基础课）；只新增 `advice.scenario`（snapshot.scope=hypothetical），4 个正式状态键与 6 张持久表全部不变 |
| D4 | `targetScope=hypothetical`、`goalSource=hypothetical`，确定性 `compare`（0 模型调用 / 0.06s）复用**假设**快照，正式状态仍不变 |
| D5 | `targetScope=actual`、`goalSource=session`、目标恢复为真实目标；`advice.scenario` 清除；`matching.strategy=原推荐快照复核`，候选回到 `AIF111, BDT209, BDT102` |
| D6 | 新会话 `goalSource=memory`、`goal_certainty=established`、无 scenario、回答不含假设方向；合法 goal 记忆与 D1 一致，`student_memory=[]` |

`pp_final07d_verify.py` 基于工具回执、`recommendationTrace`、`cards` 评分与 `advice.*`／SQLite 前后差异做 **28/28 状态级检查通过**（不只依据回答文本）；6 轮全部 HTTP 200、无 failure/502/504。

## 五、剩余问题

- D4「对比两个方向及能力差异」被场景内 `compare`（课程能力比较，0 模型调用）承接，回答为「按所关联的能力比较：…」，未直接给出两方向能力差异说明；作用域与状态隔离正确，内容覆盖不完全。属场景续问与开放式咨询边界，非本轮状态隔离范围。
- D5 替换 0 门并如实说明「没有足够的相关替代课，未能替换的位置保留原课」；受既有目录覆盖与替代池限制，未强制换课（符合「不得为制造差异强制更换课程」），业务完成度为 PARTIAL。
- 官方目录 `coverage=PARTIAL`（本专业 47 门 + 同届共享 259 门，306 门有来源）；D3 `unmatched=["概率建模与随机算法","计算理论基础"]` 是真实资料缺口。
- 既有 3 项 B 类 pytest 失败不在本轮范围；未推送，`publish_server.py` 保持未跟踪。

## 六、用量与提交

真实 qwen-plus **16584 Token / 16 次模型调用**（6 轮核心对话，授权与状态检查不计入）。独立提交、不推送。

四轮专项累计 Git SHA（按提交顺序）：

| 轮次 | 完整 SHA |
|---|---|
| FINAL-07A | `f8f8225293e4538d5a098c4bf37e8e38f8f2fcd5` |
| FINAL-07B | `72778fd30addd63d9f4f33083a3257ee68704d58` |
| FINAL-07C | `2e0ca9023e2415b25fdffebd07abfb5b676460fb` |
| FINAL-07D | 本轮独立提交的完整 SHA 见最终验收回复 |

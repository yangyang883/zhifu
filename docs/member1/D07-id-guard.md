# D07 交付：记忆目标 ID 防伪 + 两个学分语义缺陷

分支 `feature/member1-d07-id-guard`，基线 `f8c391b720477157cabf01c314800907a068fb70`（你指定的协作基线）。
Prompt `pathpilot-intent-v1.2.9`，指纹 `263586837136`。RC4 公共契约**零改动**。

本轮只做你批准的三件事：ID 防伪、两个语义缺陷、对应回归。没有扩 Prompt 功能，没有重复实现
`MemoryService` / 生命周期，没有引入 `constraints.credit_bounds` 第二条路线（`3970d8d` 保留历史，不合入）。

## 0. 一句话结论

在基线上用真实 Qwen 复跑，三个缺陷**全部可复现**，现已修复并留证：

| # | 现象（基线实测） | 根因 | 归属 |
| --- | --- | --- | --- |
| 1 | 「把上限改成 22 学分」→ `E-SCHEMA-INVALID`，整轮 500/502 | `GoalUpdate.credit_range` 写死 `tuple[int, int]`，一侧为 null 就校验失败 | 我 |
| 2 | 「撤销学分限制」→ `CLARIFY / missing_field ['plan_version']` | `has_rollback_marker` 把「撤销」无条件当方案回滚 | 我 |
| 3 | 模型自造 `memory_id` 被放行 → 后端 403 | 原逻辑「模型给了 ID 就信任，交给后端校验」 | 我 |

另外本轮真实调用又抓到两个只在多轮里出现的方言（`goal.partial="是"`、`goal.min_credits/max_credits`），
一并归一——它们同样会把整轮打成「模型输出未通过校验」。

## 1. 缺陷 1：局部修改被 schema 拒

真实模型原话（`probe.json` → `credits[1]`，修复前）：

```json
"operation": "UPDATE_GOAL",
"goal": {"target_credits": 22, "partial": false, "credit_range": [null, 22]}
```

`credit_range: tuple[int, int] | None` 收到 `[null, 22]` → `goal.credit_range.1 Input should be a
valid integer` → `E-SCHEMA-INVALID` → HTTP 502「模型输出未通过校验」。

**改法**：`credit_range: tuple[int | None, int | None] | None`，并在模型边界把三种写法归一到
`[最低, 最高]`：`[18, null]`、`[null, 22]`、`{"min": 18, "max": 22}`、`{"min_credits": …}`；
两端都空或长度不对就**删掉该字段**，而不是让整条意图被拒。缺的那一端由后端按生效状态合并，AI 不替它猜。

修复后同一句：`UPDATE_GOAL`，`goal.credit_range = [null, 22]`，HTTP 200。

## 2. 缺陷 2：撤销学分限制被当成方案回滚

真实模型原话（`probe.json` → `credits[2]`，修复前）：

```json
"operation": "REMOVE_CONSTRAINT",
"constraints": [{"key": "credit_target", "action": "remove", "params": {}, "scope": "current_plan"}]
```

原 `apply` 第 5 步见「撤销」即改写成 `ROLLBACK_PLAN`，随后去要 `plan_version`，用户只是要改学分条件。

**改法**（两条，都在 AI 侧）：

1. 新增 `CREDIT_LIMIT_OBJECTS` / `mentions_credit_limit()`：宾语是「学分上限/下限/限制/区间」
   时，「撤销」不算方案回滚词。真正的回滚（「改回去」「退回上一版」）不受影响。
2. 模型自造的学分键（`credit_target` / `credit_bounds` / `credit_limit`）不在 AI 词表里，
   留着必然 schema 拒绝。含学分条件的句子里这类键被丢弃并记进 notes；若丢完这一句就只剩
   学分条件、且操作是 ADD/REMOVE_CONSTRAINT，则转
   `CLARIFY / unsupported_operation`、`missing_fields=["credit_bounds"]`——
   **如实说"这一项由后端学分解析负责"**，不再伪装成回滚，也不假装已经改好。
   HTTP 路径上该轮由你的 `credit_limits.py` 接手（实测第 9 轮 200 `PLAN_UPDATE`），用户无感。

同句里如果还有别的合法约束（「取消学分限制，早八也不要了」），学分键丢掉、早八照常执行——
不因为一个键不认识就把整句废掉。

## 3. 缺陷 3：记忆目标 ID 防伪

### 3.1 现在的口径

- **只认后端下发且属于本动作合法集合的 ID**。合法集合 = `context.memory_candidates(action)`：
  确认只收 `status="pending"`，删除只收 `status="confirmed"`——与
  `MemoryRepository.action_targets(status=…)` 一一对应，AI 侧提前按同一口径过滤，
  不再把拒绝留给后端（那是 403 的来源）。
- 模型自报 ID 不在集合里 → **剥掉该 ID**，返回 `target_confirmation_required`，绝不下传。
  真实样本：第 7 例模型编出 `pref-avoid-early-class-2025-080910T-none`（后端从未下发）。
- 合法目标不止一条时，**只认用户原句的点名**（「那条早八的」）。实测模型会在两条候选里
  自己挑第一条填进 `memory_id`，那不是用户指认，一律澄清。
- 一条候选时，模型给的 key 与候选冲突 → 澄清；不冲突才采纳。
- 条目 key/value **以候选为准**，模型只负责指认 ID。
- 无任何候选 → `missing_field`（"没得选"），有候选但不合法/不唯一 → `target_confirmation_required`
  （"选不出/选错"）——两种原因分开报，不再混成一个。

### 3.2 一处明确的例外，请你确认

`mode="mock"` 时白名单**不生效**（`apply(..., enforce_legal_ids=False)`）。
原因：D5 生命周期/授权测试（`tests/test_d05_memory_lifecycle.py`）是
`MockTable` 里写死 `memory_id` 的脚本，用来验证**后端**的归属、作用域、版本与事务；
在那里强制白名单，这 5 项授权用例会全部变成"AI 先拒"，后端授权分支再也测不到。
mock 不是模型生成，后端仍独立校验。真实模式（`mode="qwen"`）无例外。

如果你要求 mock 也强制，请告诉我——那 5 项测试需要改成"由上下文下发候选"的构造方式。

## 4. 字段映射（给后端对齐用）

| 语义 | AI 侧字段 | 落点 / 说明 |
| --- | --- | --- |
| 软目标学分 | `goal.target_credits` + `goal.partial` | 既有落点，`credit_range` 必须为 null |
| 硬性上下限 | `goal.credit_range = [最低, 最高]` | 任一端可为 null；**AI 不合并、不补另一端** |
| 硬性固定值 | `goal.credit_range = [n, n]` | 「必须修 3 个学分」 |
| 软硬分流兜底 | — | 无「必须/最少/最多/不超过/上限/下限/固定/区间/范围」措辞时，`credit_range` 被撤掉 |
| 待确认记忆（单条） | `context.pending_memory` | **兼容旧形状，保留** |
| 合法目标集合（多条） | `context.pending_memory_candidates: list[PendingMemory]` | **新增 additive**，AI 侧 `TurnContext` 字段，不进 RC4 `ChatContext`（同 `pending_memory` 的注入方式） |
| 记忆操作目标 | `memory_id`（顶层） | 只允许出现在 CONFIRM/DELETE_MEMORY |

`pending_memory_candidates` 的元素形状与 `PendingMemory` 相同：
`{memory_id, key, value, scope, source, status, curriculum_id?}`，最多 8 条（后端 `LIMIT 2` 已够）。

## 5. 真实证据

### 5.1 直接解析（`artifacts/member1-d07-semantics/probe.json`）

`qwen-plus`，temperature 0，`scripts/member1/d07_semantic_probe.py --credits --memory`。
每轮含模型**原话**、解析结果、`resolution_notes`（AI 为什么这么判）。

学分三句：

| # | 输入 | 结果 |
| --- | --- | --- |
| 1 | 下学期至少 18 学分 | `UPDATE_GOAL`，`credit_range=[18, null]` |
| 2 | 把上限改成 22 学分 | `UPDATE_GOAL`，`credit_range=[null, 22]`（修复前：E-SCHEMA-INVALID） |
| 3 | 撤销学分限制 | `CLARIFY / unsupported_operation`（修复前：要 plan_version） |

记忆七句：

| # | 上下文 | 输入 | 结果 |
| --- | --- | --- | --- |
| 1 | 单条 pending | 确认刚才的长期偏好 | `CONFIRM_MEMORY` + 正确 ID |
| 2 | 单条 pending | 确认刚才关于课程类别的偏好 | `CONFIRM_MEMORY` + 正确 ID |
| 3 | 两条候选 | 确认那条早八偏好 | 命中早八那条（用户点名） |
| 4 | 两条候选 | 确认刚才的长期偏好 | `target_confirmation_required`（模型自己挑了，没采纳） |
| 5 | 单条 pending | 取消上一条偏好 | `target_confirmation_required`（pending 不可删） |
| 6 | 已确认候选 | 删除之前确认的课程偏好 | `DELETE_MEMORY` + 正确 ID |
| 7 | 无候选 + 历史有提案 | 确认刚才的长期偏好 | `target_confirmation_required`，**剥掉自造 ID** `pref-avoid-early-class-2025-080910T-none` |

### 5.2 真实 HTTP（`artifacts/member1-d07-semantics/http-after.json`）

`uvicorn` + TCP，`PATHPILOT_AI_MODE=qwen`，你的 `scripts/verify_d07_qwen_http.py` 原样跑，11 轮：

`11/11 HTTP 200`，无 403、无 500/502。第 5 轮（确认记忆）由 403 变为
`CLARIFY / target_confirmation_required`——**没有任何自造 ID 到达后端**。

> 注意：第 5 轮仍无法真正确认成功，原因是 `student_memory.simulated=1`（你①②正在修的那条），
> 网关查不到候选，AI 无从指认。这一层我按你的分工没碰。

## 6. 测试

`503 passed`（基线 483 + 新增 20），`tests/test_d07_id_guard_and_credit_semantics.py`。
新增用例覆盖：伪造 ID 必拒、合法 ID 采纳、删除只认 confirmed、多候选不擅自选取、
候选 key 冲突澄清、mock 例外、软目标不继承区间、硬条件保留区间、`goal` 方言归一、
撤销语义二分（学分 vs 方案）。

## 7. 仍在你侧的三点（我没动）

1. `backend/app/intent_gateway.py:82`：`native.goal.credit_range is not None` 直接转澄清。
   现在 AI 输出的 `credit_range` 语义正确，但这一行会把含区间的句子提前拦掉；
   实测「限制在 18 到 20 之间」这类句子到不了你的 `credit_limits.py`。
2. `backend/app/credit_limits.py` 的 `REMOVE` 只认「撤销/取消 + 上限|下限|限制」，
   没有「把上限改成 X」这类**局部修改**句式——第 2 条缺陷在 HTTP 上能否生效取决于这里。
3. `curricula.simulated` / `MemoryService._scope`：不解决，确认链路仍无候选可指认（你①②）。

## 8. 可直接发给组员3

> 基线 `f8c391b` 已建独立分支 `feature/member1-d07-id-guard`，只做你批准的三件，RC4 零改动，
> `3970d8d` 未合入（保留历史）。
> ①局部修改：真实模型吐 `credit_range=[null,22]`，原 `tuple[int,int]` 直接 E-SCHEMA-INVALID，
> 现改为一侧可为 null，缺的一端交后端合并；另外无硬性措辞时撤掉区间，避免软目标被当硬约束。
> ②撤销：`撤销学分限制` 不再命中回滚词；模型自造的 `credit_target` 键会被丢弃，整句只剩学分条件时
> 转 `unsupported_operation` 交回你的 `credit_limits.py`，HTTP 上该轮仍是 200 `PLAN_UPDATE`。
> ③ID 防伪：合法集合 = 你下发的候选（确认只收 pending / 删除只收 confirmed，与 `action_targets` 对齐）；
> 集合外 ID 一律剥掉并澄清；多条候选只认用户原话点名。真实样本：模型编了
> `pref-avoid-early-class-2025-080910T-none`，已被挡在业务动作之前。
> 新增 additive 上下文键 `pending_memory_candidates`（AI 侧字段，形状同 `PendingMemory`），
> 单条仍走 `pending_memory`。mock 模式白名单例外，否则 D5 那 5 项授权测试测不到后端。
> 证据：`artifacts/member1-d07-semantics/{probe.json,http-after.json}`；
> 11 轮真实 HTTP 全 200，无 403/500。测试 503 passed。Prompt `v1.2.9`（指纹 `263586837136`）。
> 两处仍在你侧：`intent_gateway.py:82` 会把带区间的句子提前转澄清；`credit_limits.py` 没有
> 「把上限改成 X」的句式。等你修完 `simulated` 与真实 `pending_memory` 投影，我们再跑同
> memory_id 的生成→确认→Planner→跨会话→删除。

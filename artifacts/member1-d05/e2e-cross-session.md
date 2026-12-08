# D5 · 跨会话记忆链路记录（组员1）

- 生成时间：2026-12-08 14:00
- 脚本：`ai/fixtures/d05_memory.json` · `memory-cross-session`
- 场景：会话 A 记偏好 → 会话 B 恢复后不重复提案
- 结果：**6/6 轮通过**
- 说明：两段会话共享 student_id，session_id 不同；AI 侧只看上下文，不依赖进程内状态。

## 逐轮记录

| 会话 | 轮 | 用户输入 | 预期意图 | 实际意图 | scope | 待确认 | 澄清 | 投影 intent_type | 提案 | 记忆链路 | losses | 结论 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| sess-a | 1 | 以后都尽量别给我排早八 | ADD_CONSTRAINT | ADD_CONSTRAINT | long_term | 是 | — | PREFERENCE_UPDATE | — | avoid_early_class=true@9a75d612 | — | PASS |
| sess-a | 2 | 确认那条早八偏好 | CONFIRM_MEMORY | CONFIRM_MEMORY | — | 是 | — | CONFIRM_MEMORY | CONFIRM_MEMORY→9a75d612-d4a2-5fbc-b0d1-80c963d3ba0c | avoid_early_class=true@9a75d612 confirmed | — | PASS |
| sess-b | 3 | 帮我排一份2024级金融学下学期的课 | CREATE_PLAN | CREATE_PLAN | — | — | — | PLAN_CREATE | — | — | — | PASS |
| sess-b | 4 | 我今年还差多少学分 | QUERY_CREDITS | QUERY_CREDITS | — | — | — | CREDIT_AUDIT | — | — | — | PASS |
| sess-b | 5 | 这周先别排早八 | ADD_CONSTRAINT | ADD_CONSTRAINT | current_plan | — | — | PREFERENCE_UPDATE | — | — | — | PASS |
| sess-b | 6 | 忘掉我那条早八偏好 | — | CLARIFY | — | — | missing_field | CLARIFY | — | — | — | PASS |

## 记忆链路（提案 → 声明 → 核对 → 去重 → 授权）

按组员3 的口径：跨会话演示走**显式用户声明** `source=user`，不等 D7。

### 1. 结构化用户声明（创建候选时提交）

```json
{
  "student_id": "stu-e2e",
  "session_id": "sess-a",
  "curriculum_id": "fin-2024",
  "request_id": "e2e-sess-a-1",
  "key": "avoid_early_class",
  "value": "true",
  "content": "avoid_early_class=true",
  "scope": "long_term",
  "source": "user"
}
```

### 2. 一致性核对与去重

- `以后每次期末周都尽量别给我排早八` → content=`avoid_early_class=true` · 去重命中已有记录 9a75d612-d4a2-5fbc-b0d1-80c963d3ba0c（未新建）
- `别再给我排早八了` → content=`avoid_early_class=true` · 去重命中已有记录 9a75d612-d4a2-5fbc-b0d1-80c963d3ba0c（未新建）
- `给我记住，以后都避开早八` → content=`avoid_early_class=true` · 去重命中已有记录 9a75d612-d4a2-5fbc-b0d1-80c963d3ba0c（未新建）

- 去重后 memory_id 唯一集合：`['9a75d612-d4a2-5fbc-b0d1-80c963d3ba0c']` → 收敛到一个 ID ✅

### 3. 授权与状态机

| memory_id | content | source | status | 结论 |
| --- | --- | --- | --- | --- |
| `9a75d612…` | `avoid_early_class=true` | user | confirmed | 可跨会话召回 |

### 4. 链路事件

- #1 声明核对一致 → 首次入库 9a75d612-d4a2-5fbc-b0d1-80c963d3ba0c（source=user）
- #2 声明核对一致 → 去重命中已有记录 9a75d612-d4a2-5fbc-b0d1-80c963d3ba0c（未新建）
- #2 授权 9a75d612 → 确认成功：pending -> confirmed（source=user，可跨会话召回）

## 作用域统计

- 出现的 scope：{'long_term': 1, 'current_plan': 1}
- 生成的业务动作提案：1 条

## 口径

- AI 只读上下文：两段会话共享 `student_id`、`session_id` 不同，解析结果不依赖进程内状态；
- 长期偏好必须 `requires_confirmation=true`；作用域为 `current_plan` 的不得升成长期；
- 长期偏好同时产出 `memory` 提案（`key`/`value`/`source_text`），后端据此建候选与去重；
- `memory_id` 由后端生成并随上下文下发，AI 不猜 ID；缺 ID 的确认/删除一律澄清；
- `source=mock` 的候选只能停在 `pending`；跨会话生效只认 `source=user` + 用户授权；
- 本记录的 `SimulatedMemoryStore` 只演示协议与状态机，真实落库由组员3 的 MemoryGuard 执行。

# D5 · 跨会话记忆链路记录（组员1）

- 生成时间：2026-12-07 15:16
- 脚本：`ai/fixtures/d05_memory.json` · `memory-cross-session`
- 场景：会话 A 记偏好 → 会话 B 恢复后不重复提案
- 结果：**6/6 轮通过**
- 说明：两段会话共享 student_id，session_id 不同；AI 侧只看上下文，不依赖进程内状态。

## 逐轮记录

| 会话 | 轮 | 用户输入 | 预期意图 | 实际意图 | scope | 待确认 | 澄清 | 投影 intent_type | 提案 | losses | 结论 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| sess-a | 1 | 以后都尽量别给我排早八 | ADD_CONSTRAINT | ADD_CONSTRAINT | long_term | 是 | — | PREFERENCE_UPDATE | — | — | PASS |
| sess-a | 2 | 确认那条早八偏好 | CONFIRM_MEMORY | CONFIRM_MEMORY | — | 是 | — | CONFIRM_MEMORY | CONFIRM_MEMORY→mem-avoid-early-001 | — | PASS |
| sess-b | 3 | 帮我排一份2024级金融学下学期的课 | CREATE_PLAN | CREATE_PLAN | — | — | — | PLAN_CREATE | — | — | PASS |
| sess-b | 4 | 我今年还差多少学分 | QUERY_CREDITS | QUERY_CREDITS | — | — | — | CREDIT_AUDIT | — | — | PASS |
| sess-b | 5 | 这周先别排早八 | ADD_CONSTRAINT | ADD_CONSTRAINT | current_plan | — | — | PREFERENCE_UPDATE | — | — | PASS |
| sess-b | 6 | 忘掉我那条早八偏好 | — | CLARIFY | — | — | missing_field | CLARIFY | — | — | PASS |

## 作用域统计

- 出现的 scope：{'long_term': 1, 'current_plan': 1}
- 生成的业务动作提案：1 条

## 口径

- AI 只读上下文：两段会话共享 `student_id`、`session_id` 不同，解析结果不依赖进程内状态；
- 长期偏好必须 `requires_confirmation=true`；作用域为 `current_plan` 的不得升成长期；
- 缺 `memory_id` 的记忆删除一律澄清，不拿 `key` 当身份；
- 本记录只到 AI → 契约链路；确认、去重、跨会话恢复的实际落库由组员3 的 MemoryGuard 执行。

# D4 · 6 轮 Mock E2E 记录（组员1）

- 生成时间：2026-12-06 22:35
- 脚本：`ai\fixtures\d03_scripts.json`（4 组 × 6 轮）
- 结果：**24/24 轮通过**
- 环境：Python 3.13.14

## 逐轮记录

| 组 | 轮 | 用户输入 | 预期意图 | 实际意图 | 状态 | 业务动作提案 | losses | 结论 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fin-2024-six-turns | 1 | 帮我排一份2024级金融学下学期的课 | CREATE_PLAN | CREATE_PLAN | ok | — | — | PASS |
| fin-2024-six-turns | 2 | 别给我排早八 | ADD_CONSTRAINT | ADD_CONSTRAINT | ok | — | — | PASS |
| fin-2024-six-turns | 3 | 以后都想避开早八 | ADD_CONSTRAINT | ADD_CONSTRAINT | ok | — | — | PASS |
| fin-2024-six-turns | 4 | 不是周五，是周一 | ADD_CONSTRAINT | ADD_CONSTRAINT | ok | — | — | PASS |
| fin-2024-six-turns | 5 | 改回去 | ROLLBACK_PLAN | ROLLBACK_PLAN | ok | ROLLBACK_PLAN→plan-e2e@v1 | — | PASS |
| fin-2024-six-turns | 6 | 我今年还差多少学分 | QUERY_CREDITS | QUERY_CREDITS | ok | — | — | PASS |
| ai-2025-identity-switch | 1 | 我是2025级人工智能 | PROFILE_SETUP | PROFILE_SETUP | ok | — | — | PASS |
| ai-2025-identity-switch | 2 | 我是2025级人工智能，人工智能方向 | PROFILE_SETUP | PROFILE_SETUP | ok | — | — | PASS |
| ai-2025-identity-switch | 3 | 帮我排课 | CLARIFY | CLARIFY | missing_curriculum | — | — | PASS |
| ai-2025-identity-switch | 4 | 换成2025级数据科学 | SWITCH_CURRICULUM | SWITCH_CURRICULUM | TARGET_CONFIRMATION_REQUIRED | — | CURRICULUM_TARGET_UNRESOLVED | PASS |
| ai-2025-identity-switch | 5 | 就按刚才那个方案吧 | CONFIRM_PLAN | CONFIRM_PLAN | ok | CONFIRM_PLAN→plan-e2e@v1 | — | PASS |
| ai-2025-identity-switch | 6 | 帮我排一份2025级数据科学下学期的课 | CREATE_PLAN | CREATE_PLAN | ok | — | — | PASS |
| ds-2024-memory | 1 | 如果我不修这门课会怎样 | SIMULATE_CHANGE | SIMULATE_CHANGE | ok | — | — | PASS |
| ds-2024-memory | 2 | 以后都想避开早八 | ADD_CONSTRAINT | ADD_CONSTRAINT | ok | — | — | PASS |
| ds-2024-memory | 3 | 确认这条早八偏好 | CONFIRM_MEMORY | CONFIRM_MEMORY | ok | CONFIRM_MEMORY→mem-avoid-early-001@vNone | — | PASS |
| ds-2024-memory | 4 | 把那条早八偏好删掉 | DELETE_MEMORY | DELETE_MEMORY | ok | DELETE_MEMORY→mem-avoid-early-001@vNone | — | PASS |
| ds-2024-memory | 5 | 这门课有什么先修 | COURSE_QUERY | COURSE_QUERY | ok | — | — | PASS |
| ds-2024-memory | 6 | 改回去 | CLARIFY | CLARIFY | missing_field | — | — | PASS |
| econ-2024-cross-major | 1 | 「国际贸易实务」能算我的专业选修吗 | COURSE_QUERY | COURSE_QUERY | ok | — | — | PASS |
| econ-2024-cross-major | 2 | MATH101 有什么先修 | COURSE_QUERY | COURSE_QUERY | ok | — | — | PASS |
| econ-2024-cross-major | 3 | 别给我排早八 | ADD_CONSTRAINT | ADD_CONSTRAINT | ok | — | — | PASS |
| econ-2024-cross-major | 4 | 早八不要了 | REMOVE_CONSTRAINT | REMOVE_CONSTRAINT | ok | — | — | PASS |
| econ-2024-cross-major | 5 | 这学期想修到18学分 | UPDATE_GOAL | UPDATE_GOAL | ok | — | — | PASS |
| econ-2024-cross-major | 6 | 我今年还差多少学分 | QUERY_CREDITS | QUERY_CREDITS | ok | — | — | PASS |

## 覆盖矩阵（14 类 × 单轮样例 × 六轮出现）

| 内部操作 | 单轮样例 | 六轮出现 | 业务动作提案 | 澄清降级 |
| --- | --- | --- | --- | --- |
| PROFILE_SETUP | 2 | 2 | — | — |
| CREATE_PLAN | 2 | 2 | — | — |
| ADD_CONSTRAINT | 3 | 5 | — | — |
| REMOVE_CONSTRAINT | 1 | 1 | — | — |
| UPDATE_GOAL | 1 | 1 | — | — |
| QUERY_CREDITS | 1 | 2 | — | — |
| COURSE_QUERY | 3 | 3 | — | — |
| SIMULATE_CHANGE | 1 | 1 | — | — |
| CONFIRM_PLAN | 1 | 1 | 是 | — |
| ROLLBACK_PLAN | 1 | 1 | 是 | — |
| CONFIRM_MEMORY | 1 | 1 | 是 | — |
| DELETE_MEMORY | 1 | 1 | 是 | — |
| SWITCH_CURRICULUM | 1 | 1 | — | 是 |
| CLARIFY | 1 | 2 | — | 是 |

## 覆盖统计

- 出现的意图：14 类 — ADD_CONSTRAINT×5、CLARIFY×2、CONFIRM_MEMORY×1、CONFIRM_PLAN×1、COURSE_QUERY×3、CREATE_PLAN×2、DELETE_MEMORY×1、PROFILE_SETUP×2、QUERY_CREDITS×2、REMOVE_CONSTRAINT×1、ROLLBACK_PLAN×1、SIMULATE_CHANGE×1、SWITCH_CURRICULUM×1、UPDATE_GOAL×1
- 生成的业务动作提案：4 类 — CONFIRM_MEMORY×1、CONFIRM_PLAN×1、DELETE_MEMORY×1、ROLLBACK_PLAN×1
- 有损降级（均在白名单内）：CURRICULUM_TARGET_UNRESOLVED×1

## 口径

- 每一轮都经过 `IntentParser.parse()` → `project_to_v3()`，投影由 RC4 的 `PublicIntent` 校验；
- `business_action` 只有目标明确时才出现，且 `state_delta` 必须为空（提案不等于执行）；
- `CURRICULUM_TARGET_UNRESOLVED` 是声明降级：SWITCH 的完整方案键只能由 Resolver 解析，
  AI 侧给身份线索后转澄清，不允许自锁方案键；
- 本记录只覆盖 AI → 契约单向链路；后端编排（ChatContextBuilder、生命周期事务）属组员3 的 D4 范围。

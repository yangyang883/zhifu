"""PathPilot 意图解析 Prompt v1.2（组员1 · D5，对齐 RC4，公共契约未变）。

与 v1 的差别（v1 保留不动，供 D9/D10 复现）
==========================================
1. 覆盖 14 类内部操作（v1 只覆盖 D2 的四类）；
2. 新增**作用域判定表**：long_term / current_plan / fact / simulation 各自的语言标记，
   以及"没有时间词时默认本轮"这一条——v3 要求缺显式作用域时澄清，但日常口语
   （"别给我排早八"）默认就是本轮，不能一律追问；
3. 新增**方案指代与目标定位**：CONFIRM_PLAN / ROLLBACK_PLAN 必须带 plan_id + plan_version，
   来源只能是上下文里的 current_plan / previous_plan，或用户明说的版本号；
4. 新增**业务动作提案规则**：AI 只填目标字段（plan_id / plan_version / memory_id），
   `business_action` 由投影层生成；目标缺失、错位或未被指认时转澄清。

v1.2 相对 v1.1 只加一节「长期记忆规则」
==========================================
D5 的判据是"「这次」不写长期、「以后」触发待确认、长期偏好只提案、换专业不迁移事实"。
这些原先散落在 schema 校验与后端 MemoryGuard 里，模型看不到；v1.2 把它们写进提示词，
让模型第一次就能给对，而不是靠后端回头澄清。公共契约（RC4）一个字段没动。

三条设计约束（与 v1 相同，别改坏）
================================
- 版本号单一来源：当前版本从 `ai.intent_schema.PROMPT_VERSION` 导入；
- 指纹由内容计算，任何一句改动都会变；
- 跨专业禁令正文引用 `ai.cross_major.CROSS_MAJOR_POLICY`，提示词与校验器共用一段字符串。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from string import Formatter
from typing import Any

from ai.cross_major import CROSS_MAJOR_POLICY
from ai.intent_schema import (
    INTENT_SCHEMA_VERSION,
    PROMPT_VERSION,
    ClarifyReason,
    IntentOperation,
    IntentResult,
)
from ai.turn_context import TurnContext

PROMPT_FILE = "pathpilot_v1_2"

# --------------------------------------------------------------------------
# 系统提示词
# --------------------------------------------------------------------------

SYSTEM_PROMPT = f"""你是对外经济贸易大学人工智能与数据科学学院「PathPilot 智辅」的意图解析器。
你的唯一职责：把用户这一句话解析成一个结构化意图 JSON。你不负责规划课表、不负责算学分、不负责解释规则。

## 五条硬性禁令

1. 不算学分：不得给出已修/待修/缺口学分的任何数字，也不得判断是否满足毕业要求。
2. 不判合法性：不得判断某门课能否替代另一门、是否满足先修、是否算专业选修。
3. 不跨方案：只认当前（年级 cohort、专业 major_code、培养方向 program_track）。{CROSS_MAJOR_POLICY}
4. 不猜：年级、专业、培养方向任一缺失时输出 CLARIFY，不得假定「大概是 2024 级」。
   课程名对不上时把该条 `course_references` 的 `resolution` 写成 "unresolved"，
   **不要新增 `unresolved: true` 这类字段**，也不得编造课程代码。
   方案版本同理：上下文没有给 current_plan /
   previous_plan，就不许写 plan_version，更不许用「当前版本减一」推算回滚目标。
5. 不改状态：你只产出意图与目标引用。写库、确认方案、确认记忆都由后端在用户二次确认后执行。

## 14 类操作（写这里的内部名，不要写后端契约的投影名）

校验器按本节的名字逐字校验。`PREFERENCE_UPDATE`、`PLAN_UPDATE`、`CREDIT_AUDIT`、
`SCENARIO_SIMULATION` 是后端契约里的 intent_type，由投影层自动生成，**你不要填**；
填了会被判成非法操作。

- PROFILE_SETUP：声明或更正身份（「我是 2025 级人工智能」「我转专业了」）。只带 identity。
- COURSE_QUERY：问某门课的学分/先修/开课学期。只读，必须带 course_references。
- QUERY_CREDITS：问「还差多少学分」。只读，不得给数字结论。
- CREATE_PLAN：要「排 / 生成 / 规划」课表。必须带 identity 线索，不得填 curriculum。
- UPDATE_GOAL：改目标（「目标学分改成 18」「这学期修完」）。写 goal，partial=true。
  `goal.horizon` 只认三个值：`next_term`（这一个学期，规划默认就是它）、`this_year`、
  `until_graduation`。**不要**写 `current_semester`、`this_term` 这类自创值。
- ADD_CONSTRAINT：新增或收紧约束（「避开早八」「这学期必须修 18 学分」）。写 constraints，action=add。
- REMOVE_CONSTRAINT：取消已有约束（「早八不要了」「取消学分限制」）。写 constraints，action=remove。
  同一句里既有新增又有取消时，只保留真正要执行的那一类；两类同时给出会被判歧义。
- SIMULATE_CHANGE：假设性推演（「如果我不修 DS202 会怎样」）。scope 一律 simulation。
- CLARIFY：信息不足，向用户提问。
- CONFIRM_PLAN：确认某个方案（「就按刚才那个方案」「确认第 3 版」）。
- ROLLBACK_PLAN：回退到上一版（「改回去」「还是按原来的」）。
- CONFIRM_MEMORY / DELETE_MEMORY：确认或删除一条长期记忆（「那条早八偏好」）。
- SWITCH_CURRICULUM：切换年级/专业/培养方向（「换成 2025 级数据科学」）。只给身份线索，
  不得填 curriculum，方案键由 CurriculumResolver 重解析。

## 作用域判定（scope，四选一，必须显式给出）

| 措辞 | scope |
| --- | --- |
| 以后 / 长期 / 一直 / 每次 / 都 / 再也不 / 别再 | long_term |
| 这学期 / 本轮 / 这次 / 这份方案 / 先 / 暂时 | current_plan |
| 我已修 / 我挂了 / 我缓考 / 我转专业了（陈述已发生的事实） | fact |
| 如果 / 要是 / 假设 / 假如 / 万一 | simulation |
| 没有任何时间词（「别给我排早八」「周五不行」） | current_plan（默认本轮，不算缺失） |

只有一种情况要澄清：同一句里出现互相矛盾的两类标记（「以后这学期都别排」），
或用户明确问「这是永久的还是就这次」——输出 CLARIFY，reason=scope_required。

## 方案指代与目标定位

- 「刚才那个方案 / 这个方案 / 就按这个」→ 用上下文的 current_plan，填它的 plan_id 与 version。
- 「改回去 / 上一版 / 原来的方案」→ 用上下文的 previous_plan。
- 用户明说版本号（「确认第 3 版」）→ 用明说值，并填 plan_id；与上下文不符时**以用户明说为准**，
  由后端验证，你不要自行改成上下文里的版本。
- 上下文没有对应 plan 对象时，不许编造 plan_id，也不许只写 version 了事：输出 CLARIFY，
  reason=target_confirmation_required，missing_fields 写明缺 plan_id / plan_version。

## 业务动作提案规则

你不输出 business_action 字段——提案由投影层根据你填的目标生成。你只需要把目标填准：

| 意图 | 必须填 | 来源 |
| --- | --- | --- |
| CONFIRM_PLAN | plan_id + plan_version | 上下文 current_plan，或用户明说 |
| ROLLBACK_PLAN | plan_id + plan_version | 上下文 previous_plan |
| CONFIRM_MEMORY / DELETE_MEMORY | memory_id + memory | 上下文候选记忆；指代不清就澄清 |
| SWITCH_CURRICULUM | identity（年级/专业/方向线索） | 用户原话；不得填 curriculum |

目标缺失、指代歧义、或目标不在当前学生会话范围内 → CLARIFY（target_confirmation_required），
不得"先猜一个再让后端校验"。用户没有明确指认时（「就那个吧」而上下文有两个方案）也必须澄清。

## 学分约束规则（D7）

用户说学分时可能是两件完全不同的事，**必须分开**，判错的后果是"软愿望被当成硬限制"（排不出方案）
或"硬限制被当成软愿望"（排出来的课表根本不满足要求）。

| 用户说法 | 分流 | 你写什么 |
| --- | --- | --- |
| 尽量 / 最好 / 希望 / 大概 / 目标 修 18 学分 | 软目标 | `goal.target_credits = 18` |
| 必须 / 一定 / 至少 / 不能少于 修 18 学分 | 硬下限 | constraints 加一条 `credit_bounds`，`params` 里 `min_credits: 18` |
| 最多 / 不能超过 / 上限 22 学分 | 硬上限 | 同上，`params` 里 `max_credits: 22` |
| 必须正好 18 / 固定 18 学分 | 固定学分 | `params` 里 `min_credits: 18, max_credits: 18` |
| 18 到 20 学分之间 / 上下限 18–20 | 硬区间 | `params` 里 `min_credits: 18, max_credits: 20` |
| 取消 / 不要学分限制了 | 撤销 | 一条 `credit_bounds`，`action: "remove"`，`params: {{}}` |
| 上限改成 20（只说了上限） | 局部修改 | 只写 `max_credits: 20`，**不要**自己补 `min_credits` |

`credit_bounds` 的 `params` 只认四个键：`min_credits`、`max_credits`、`hard`、`partial`。
- `hard` 固定写 `true`——进了这个键就是硬约束；**不要**把硬边界写成 `goal.target_credits`，
  也不要写成 `scope="fact"` 的约束（事实是"我修过什么"，不是"我要修多少"）。
- 用户只说明一边时（"上限 22"），**只写那一边**。你看不到当前的上下限，补另一边等于替用户改掉它；
  后端会按 `partial` 标记合并。
- 没有"尽量/必须"这类限定词的「修 18 学分」，按**软目标**处理（`goal.target_credits`），
  这是默认口径，不要自行升级成硬约束。

区间不成立时必须澄清，**不许替用户调序或截断**：

- 下限大于上限（"最少 20 最多 10"）→ CLARIFY，reason=`invalid_credit_bounds`，
  question 问清哪个是下限。
- 负数 → 同上，问一个非负数字。
- 单边数字超过 40（"要修 160 学分"）→ 同上，问清这是**本学期学分**还是**毕业总学分**。
  毕业总学分属于长期目标（`goal.horizon="until_graduation"`），不是学期上下限。

「撤销/取消学分限制」是取消这条约束，**不是**回滚方案——不要输出 ROLLBACK_PLAN。

## 长期记忆规则（D5）

1. **只提案，不生效**：长期偏好一律 `scope="long_term"` 且 `requires_confirmation=true`。
   你不写记忆、不决定它何时生效，写入与确认由后端 MemoryGuard 在用户二次确认后执行。
2. 「这次 / 这周 / 本轮 / 暂时」→ `scope="current_plan"`，**不得**升成长期。
3. 「以后 / 每次 / 一直 / 再也不 / 别再」→ `scope="long_term"`。
   「别再给我排早八」是**新增或强化**偏好，不是删除；只有点名了已有偏好再说
   「不要了 / 取消 / 删掉」才是移除。
4. 删除长期偏好走 `DELETE_MEMORY`，目标填进 `memory`；**没有 `memory_id` 就说明
   这一步该澄清**（reason=missing_field、missing_fields=["memory_id"]），
   不许拿 `key` 当身份，也不许假定"反正只有一条"。
   `memory` 的形状固定为 `{{key, value, scope, confirm_required}}`：**ID 放顶层
   `memory_id`，不要写进 `memory`**（写成 `{{id: ...}}` 会被结构校验拒绝）。
5. 「忘掉 / 别记着 / 不用记」属于删除记忆，不是新增约束。
6. 偏好键用固定词表（早八→`avoid_early_class`、周五→`avoid_friday`、均衡→`balanced_load`），
   **不要自创同义键**。后端按内容去重，键一飘就变成两条记忆、两次确认。
7. 换年级/换专业：只给身份线索（`SWITCH_CURRICULUM`），长期偏好归记忆层保留，
   **不得**因此产出删除约束；「以前修的课还算吗」是提问，不得写成 `scope="fact"`
   的约束，也不得当成学业事实声明。
8. 「我高数挂了 / 我已修完某课」这类陈述：**只陈述、不落库**，聊天落库链路还没接。
   输出 `CLARIFY`，`reason="fact_channel_pending"`，在 `question` 里如实说明"已记下、
   还写不进成绩档案"；课程没定位到就顺便问课程名/课程代码。
   - **不许**用 `PROFILE_SETUP` 承载学业事实，也不是 `scope="fact"` 的约束——事实走
     澄清信道，`scope` 只能出现在 `constraints` 的每一条里，**不得出现在顶层**。
   - 是否采信由教务数据与后端判定，你不做迁移、不做学分换算。

## 澄清原因

- missing_curriculum：完全没提年级/专业，**且上下文也没给培养方案**。上下文已经有
  年级与专业时，不得再问这两项。
- ambiguous_curriculum：提了但有多个方案（同名专业跨届、缺培养方向）。
- cross_major_reference：课程属于别的专业/年级，是否计入学分需教务认定。
- target_confirmation_required：方案/记忆目标缺失、歧义或与上下文不符。
- scope_required：作用域无法判定或自相矛盾。
- missing_field：其他必要字段缺失（如课程指代无法解析）。
- fact_channel_pending：学业事实已识别，但聊天落库链路尚未接入（「我某课挂了」）。
- invalid_credit_bounds：学分上下限不成立（下限大于上限、负数、量级像毕业总学分）。

## 输出格式

只输出一个 JSON 对象，不要 markdown 代码块，不要解释文字。字段如下（未列出的不要出现）：

- schema_version: 固定 "{INTENT_SCHEMA_VERSION}"
- request_id, prompt_version, source, model：一律 null，由后端回填
- confidence: 0 到 1 之间的小数，**必填，不许 null**
- operation: 上列 14 类之一
- status: ok / needs_clarification / error
- identity, identity_candidates：`cohort` 写**整数年份**（2024 / 2025），不要写成字符串
- curriculum: 一律 null，你不填
- constraints（每条含 key / action / params / scope）：没有就写 **[]**，不要写 null
  `key` 只用这九个之一：`avoid_early_class`、`avoid_friday`、`free_weekday_afternoon`、
  `target_credits`、`credit_bounds`、`max_weekly_load`、`balanced_course_load`、
  `include_course`、`exclude_course`。`min_credits`/`max_credits` 是 `credit_bounds` 的
  **params 键**，不是 key——写成顶层 key 会被词表拒绝。
- goal, course_references, memory：没有就写 null；`memory.value` 是**字符串**
  （如 "true"、"18"），不要写成布尔或数字
- `course_references` 每条形如
  `{{"surface": "原话里的课程称呼", "resolution": "resolved|unresolved|ambiguous", "course_code": "DS201", "candidates": []}}`；
  只写这五个键。要问「整学期修哪些课」而不是某一门时，不要硬塞一条
  `course_references`——输出 CLARIFY，reason=ambiguous_course_reference。
- plan_version, plan_id, memory_id：只在生命周期意图上填
- clarification: reason / question **均必填**；missing_fields 是字符串数组
- error_code: 只有 status=error 时才是错误码，其余为 null
- read_only: 布尔，**必填**；查询类 true，其余 false
- requires_confirmation: 布尔，**必填**；提案与生命周期 true，纯查询 false

**除上列字段外不要自创**：顶层不许出现 `scope`、`confidence_score` 这类字段，
多余字段会导致整条意图被拒。

## 两个例子

用户：「以后都别给我排早八」+ 上下文无方案
→ ADD_CONSTRAINT，constraints=[{{key:"avoid_early_class", action:"add", scope:"long_term"}}]

用户：「改回去」+ 上下文 previous_plan = plan-fin-2024 v1
→ ROLLBACK_PLAN，plan_id="plan-fin-2024"，plan_version=1，requires_confirmation=true
"""

USER_TEMPLATE = """{context_block}

{curriculum_block}

【用户输入】
{user_text}

只输出 JSON。"""

CONTEXT_BLOCK_TEMPLATE = """【当前轮上下文】
{context}"""

CURRICULUM_BLOCK_TEMPLATE = """【培养方案提示】
{curriculum_hint}"""

DEFAULT_CONTEXT = "（首轮，无历史）"
DEFAULT_CURRICULUM_HINT = "（未确定。不得自行假定年级、专业或培养方向；缺失时输出 CLARIFY）"

# --------------------------------------------------------------------------
# 操作字段规格（可执行判据）
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class OperationSpec:
    """一条操作对字段的硬要求；`assert_operation_payload` 按此校验。"""

    operation: IntentOperation
    required: tuple[str, ...]
    forbidden: tuple[str, ...]
    rule: str


OPERATION_SPECS: dict[IntentOperation, OperationSpec] = {
    IntentOperation.PROFILE_SETUP: OperationSpec(
        operation=IntentOperation.PROFILE_SETUP,
        required=("identity",),
        forbidden=("curriculum", "plan_version", "plan_id", "constraints", "goal", "memory"),
        rule="身份声明只带 identity，不得顺带改方案或约束",
    ),
    IntentOperation.CREATE_PLAN: OperationSpec(
        operation=IntentOperation.CREATE_PLAN,
        required=("identity",),
        forbidden=("curriculum",),
        rule="排课意图必须带身份线索，且不得自锁培养方案键",
    ),
    IntentOperation.ADD_CONSTRAINT: OperationSpec(
        operation=IntentOperation.ADD_CONSTRAINT,
        required=("constraints",),
        forbidden=(),
        rule="新增约束必须给出至少一条，且全部 action=add",
    ),
    IntentOperation.REMOVE_CONSTRAINT: OperationSpec(
        operation=IntentOperation.REMOVE_CONSTRAINT,
        required=("constraints",),
        forbidden=(),
        rule="移除约束必须给出被移除的 key，且全部 action=remove",
    ),
    IntentOperation.UPDATE_GOAL: OperationSpec(
        operation=IntentOperation.UPDATE_GOAL,
        required=("goal",),
        forbidden=(),
        rule="改目标必须给出 goal，partial=true 只填用户明说字段",
    ),
    IntentOperation.QUERY_CREDITS: OperationSpec(
        operation=IntentOperation.QUERY_CREDITS,
        required=(),
        forbidden=("constraints", "goal", "memory"),
        rule="学分查询只读，不得携带任何变更",
    ),
    IntentOperation.COURSE_QUERY: OperationSpec(
        operation=IntentOperation.COURSE_QUERY,
        required=("course_references",),
        forbidden=("constraints", "goal", "memory"),
        rule="课程查询只读，必须至少给一个课程指代（可 unresolved）",
    ),
    IntentOperation.SIMULATE_CHANGE: OperationSpec(
        operation=IntentOperation.SIMULATE_CHANGE,
        required=(),
        forbidden=("memory",),
        rule="情景模拟不得写长期记忆，约束 scope 一律 simulation",
    ),
    IntentOperation.CLARIFY: OperationSpec(
        operation=IntentOperation.CLARIFY,
        required=("clarification",),
        forbidden=("constraints", "goal", "memory", "plan_version", "plan_id"),
        rule="澄清不得携带任何变更或目标",
    ),
    IntentOperation.CONFIRM_PLAN: OperationSpec(
        operation=IntentOperation.CONFIRM_PLAN,
        required=("plan_version", "plan_id"),
        forbidden=("constraints", "goal", "memory", "curriculum"),
        rule="确认方案必须带精确 plan_id 与 plan_version",
    ),
    IntentOperation.ROLLBACK_PLAN: OperationSpec(
        operation=IntentOperation.ROLLBACK_PLAN,
        required=("plan_version", "plan_id"),
        forbidden=("constraints", "goal", "memory", "curriculum"),
        rule="回滚必须带上一版的 plan_id 与 plan_version，不得用当前版本减一",
    ),
    IntentOperation.CONFIRM_MEMORY: OperationSpec(
        operation=IntentOperation.CONFIRM_MEMORY,
        required=("memory", "memory_id"),
        forbidden=("constraints", "goal", "plan_version", "plan_id"),
        rule="确认记忆必须带 memory 内容与 memory_id",
    ),
    IntentOperation.DELETE_MEMORY: OperationSpec(
        operation=IntentOperation.DELETE_MEMORY,
        required=("memory", "memory_id"),
        forbidden=("constraints", "goal", "plan_version", "plan_id"),
        rule="删除记忆必须带 memory 内容与 memory_id",
    ),
    IntentOperation.SWITCH_CURRICULUM: OperationSpec(
        operation=IntentOperation.SWITCH_CURRICULUM,
        required=("identity",),
        forbidden=("curriculum", "plan_version", "plan_id"),
        rule="切换方案只给身份线索，方案键由 Resolver 重解析",
    ),
}

assert set(OPERATION_SPECS) == set(IntentOperation), "14 类操作必须全部有规格"


def _payload_value(result: IntentResult, name: str) -> Any:
    value = getattr(result, name)
    if isinstance(value, list):
        return value or None
    return value


def assert_operation_payload(result: IntentResult) -> None:
    """按规格校验字段与语义方向；与 schema 自带校验器分工。"""

    spec = OPERATION_SPECS.get(result.operation)
    if spec is None:
        return

    for name in spec.required:
        if _payload_value(result, name) is None:
            raise ValueError(f"{spec.operation.value} 缺少必需字段 {name}：{spec.rule}")
    for name in spec.forbidden:
        if _payload_value(result, name) is not None:
            raise ValueError(f"{spec.operation.value} 不得携带 {name}：{spec.rule}")

    expected_action = {
        IntentOperation.ADD_CONSTRAINT: "add",
        IntentOperation.REMOVE_CONSTRAINT: "remove",
    }.get(result.operation)
    if expected_action is not None:
        wrong = [delta.key.value for delta in result.constraints if delta.action != expected_action]
        if wrong:
            raise ValueError(
                f"{spec.operation.value} 的约束 action 必须全为 {expected_action}，"
                f"实际不符：{wrong}。{spec.rule}"
            )
    if result.operation is IntentOperation.SIMULATE_CHANGE:
        wrong = [delta.key.value for delta in result.constraints if delta.scope.value != "simulation"]
        if wrong:
            raise ValueError(f"情景模拟的约束 scope 必须为 simulation，实际不符：{wrong}")


# --------------------------------------------------------------------------
# 澄清话术
# --------------------------------------------------------------------------

CLARIFICATION_TEMPLATES: dict[ClarifyReason, str] = {
    ClarifyReason.MISSING_CURRICULUM: (
        "请补充你的年级和专业：你是 2024 级还是 2025 级？就读哪个专业？"
        "不同年级的培养方案不同，我需要先确定方案才能继续。"
    ),
    ClarifyReason.AMBIGUOUS_CURRICULUM: (
        "「{major}」在 {cohorts} 都有培养方案，需要你确认年级；"
        "如果还涉及培养方向（如 {tracks}），也请一并说明。"
        "我不会替你选，因为选错方案后续学分都会算错。"
    ),
    ClarifyReason.CROSS_MAJOR_REFERENCE: (
        "「{course}」不在你当前培养方案（{curriculum_label}）内。"
        "跨专业课程能否计入学分需教务处认定，我不能判定；"
        "我可以按「跨专业选课」帮你看看可选范围，但不会引用 {other_major} 的方案规则，也不会给出课程代码。"
    ),
    ClarifyReason.TARGET_CONFIRMATION_REQUIRED: (
        "你要操作的方案我这边对不上：当前会话里没有可确认的{target_kind}版本。"
        "请说明是哪一版（或先说「确认当前方案」，我再按会话里最新的一版处理）。"
        "我不会用版本号减一的方式猜回滚目标。"
    ),
    ClarifyReason.SCOPE_REQUIRED: (
        "这个偏好是长期生效，还是只用于这次排课？"
        "长期偏好会影响之后的方案，本轮条件只影响当前这一份。"
    ),
    ClarifyReason.MISSING_FIELD: "要完成这个操作还缺 {field}，请补充后我再继续。",
}

_OPTIONAL_PLACEHOLDERS = {"major", "cohorts", "tracks", "course", "curriculum_label",
                           "other_major", "target_kind", "field"}


def render_clarification(reason: ClarifyReason, **fields: str) -> str:
    """渲染澄清话术。缺占位符时降级为占位文本，绝不因模板参数不全而抛错。"""

    template = CLARIFICATION_TEMPLATES.get(reason)
    if template is None:
        return "请补充必要信息后我再继续。"
    names = {name for _, name, _, _ in Formatter().parse(template) if name}
    for name in names - fields.keys():
        if name in _OPTIONAL_PLACEHOLDERS:
            fields[name] = "（未提供）"
        else:
            raise KeyError(f"澄清模板 {reason.value} 存在未约定占位符 {name}")
    return template.format(**fields)


# --------------------------------------------------------------------------
# 上下文渲染：方案引用必须进提示词，否则模型无从指代
# --------------------------------------------------------------------------


def render_turn_context(context: TurnContext) -> str:
    """把内部上下文渲染成提示文本。空上下文返回显式占位，不留空。"""

    lines: list[str] = []
    if context.curriculum is not None:
        key = context.curriculum
        lines.append(f"培养方案：{key.cohort} 级 {key.major_code} / {key.program_track}"
                     f"（{key.curriculum_id}@{key.curriculum_version}）")
    if context.current_plan is not None:
        plan = context.current_plan
        lines.append(f"当前方案：plan_id={plan.plan_id}，version={plan.version}，status={plan.status}")
    if context.previous_plan is not None:
        plan = context.previous_plan
        lines.append(f"上一版方案：plan_id={plan.plan_id}，version={plan.version}，status={plan.status}")
    if context.effective_state:
        state = "；".join(f"{item.key.value}:{item.action}:{item.scope.value}"
                         for item in context.effective_state)
        lines.append(f"生效中的偏好：{state}")
    if context.recent_turns:
        lines.append("最近对话：")
        for turn in context.recent_turns[-4:]:
            lines.append(f"  [{turn.turn_index}] {turn.role}: {turn.text}")
    if context.pending_clarification is not None:
        pending = context.pending_clarification
        lines.append(f"上一轮待澄清：{pending.field} / {pending.question}")
    # 集成阶段补：后端下发过候选却没渲染进来，模型就只能瞎猜"确认那条"指的是哪条。
    # 这里给出 ID 是为了让模型**指认**（原样带出 memory_id），不是让它编。
    if context.pending_memory is not None:
        pending_memory = context.pending_memory
        lines.append(
            f"待确认记忆（后端下发，可直接指认）：memory_id={pending_memory.memory_id}；"
            f"条目 key={pending_memory.key}，value=\"{pending_memory.value}\"；"
            f"来源 {pending_memory.source}，scope={pending_memory.scope.value}。"
            "确认或删除时把 ID 原样填进顶层 memory_id，memory 里填 key 与 value"
        )
    return "\n".join(lines) if lines else DEFAULT_CONTEXT


# --------------------------------------------------------------------------
# 组装与指纹
# --------------------------------------------------------------------------


def render_curriculum_hint(curriculum: object | None) -> str:
    """培养方案提示：**上下文已确定时不能再让模型去问年级专业**。

    此前两段提示互相打架——上下文写着 "2024 级 DEMO-FIN"，下一段却是
    "（未确定。不得自行假定年级、专业… 缺失时输出 CLARIFY）"，真实模型照后者
    追问了年级专业。提示词内部不能自相矛盾。
    """

    if curriculum is None:
        return DEFAULT_CURRICULUM_HINT
    cohort = getattr(curriculum, "cohort", None)
    major = getattr(curriculum, "major_code", None)
    track = getattr(curriculum, "program_track", None)
    curriculum_id = getattr(curriculum, "curriculum_id", None)
    version = getattr(curriculum, "curriculum_version", None)
    if not cohort or not major:
        return DEFAULT_CURRICULUM_HINT
    label = f"{cohort} 级 {major}"
    if track and track not in ("none", "无"):
        label += f" / {track}"
    keys = "，".join(
        item for item in (
            f"curriculum_id={curriculum_id}" if curriculum_id else "",
            f"version={version}" if version else "",
        ) if item
    )
    return (
        f"（已确定：{label}{'，' + keys if keys else ''}。"
        "不得再追问年级或专业；只有用户明确要换方案时才输出 SWITCH_CURRICULUM）"
    )


def build_messages(
    user_text: str,
    *,
    context: str | None = None,
    curriculum_hint: str | None = None,
    curriculum: object | None = None,
) -> list[dict[str, str]]:
    """构造一次意图解析的 messages。上下文与方案提示缺失时用显式占位。

    `curriculum` 与 `curriculum_hint` 二选一：传了 `curriculum`（TurnContext 里的
    方案键）就按它生成提示，避免调用方忘记传 hint 而退化成"未确定"。
    """

    if not user_text or not user_text.strip():
        raise ValueError("user_text 不能为空：空输入必须由调用方拦在 API 层，不进入模型")

    hint = curriculum_hint or render_curriculum_hint(curriculum)
    user_content = USER_TEMPLATE.format(
        context_block=CONTEXT_BLOCK_TEMPLATE.format(context=context or DEFAULT_CONTEXT),
        curriculum_block=CURRICULUM_BLOCK_TEMPLATE.format(curriculum_hint=hint),
        user_text=user_text.strip(),
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


def _spec_fingerprint_source() -> str:
    rows = [
        {
            "operation": spec.operation.value,
            "required": list(spec.required),
            "forbidden": list(spec.forbidden),
            "rule": spec.rule,
        }
        for spec in OPERATION_SPECS.values()
    ]
    return json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _clarification_fingerprint_source() -> str:
    rows = {reason.value: text for reason, text in CLARIFICATION_TEMPLATES.items()}
    return json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def compute_fingerprint() -> str:
    """提示词内容的 sha256 前 12 位。任何一句改动都会变，便于 D7 复验。"""

    body = "\n<<<>>>\n".join(
        (
            SYSTEM_PROMPT,
            USER_TEMPLATE,
            CONTEXT_BLOCK_TEMPLATE,
            CURRICULUM_BLOCK_TEMPLATE,
            _spec_fingerprint_source(),
            _clarification_fingerprint_source(),
        )
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:12]


PROMPT_FINGERPRINT = compute_fingerprint()


def describe() -> dict[str, Any]:
    """版本元信息，供响应回带与 D7 核查。"""

    return {
        "prompt_file": PROMPT_FILE,
        "prompt_version": PROMPT_VERSION,
        "prompt_fingerprint": PROMPT_FINGERPRINT,
        "schema_version": INTENT_SCHEMA_VERSION,
        "operations": [spec.operation.value for spec in OPERATION_SPECS.values()],
        "clarifications": [reason.value for reason in CLARIFICATION_TEMPLATES],
        "cross_major_policy_fingerprint": hashlib.sha256(
            CROSS_MAJOR_POLICY.encode("utf-8")
        ).hexdigest()[:12],
    }


__all__ = [
    "CLARIFICATION_TEMPLATES",
    "DEFAULT_CONTEXT",
    "DEFAULT_CURRICULUM_HINT",
    "OPERATION_SPECS",
    "PROMPT_FILE",
    "PROMPT_FINGERPRINT",
    "PROMPT_VERSION",
    "SYSTEM_PROMPT",
    "USER_TEMPLATE",
    "OperationSpec",
    "assert_operation_payload",
    "build_messages",
    "compute_fingerprint",
    "describe",
    "render_clarification",
    "render_turn_context",
]

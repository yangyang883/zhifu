"""PathPilot 意图解析 Prompt v1（组员1 · D2）。

覆盖范围（按十天清单 D2）：CREATE_PLAN / ADD_CONSTRAINT / REMOVE_CONSTRAINT / UPDATE_GOAL
四类操作，外加三条澄清（缺身份、方案歧义、跨专业课程）。

三条设计约束，别改坏：

1. **版本单一来源**：`PROMPT_VERSION` 从 `ai.intent_schema` 导入，本模块不重复定义。
   两个模块各写一个版本号，早晚会一个改了一个没改——这正是本人在契约异议 C11 里
   批评别人的毛病，不能自己犯。
2. **指纹可复验**：`PROMPT_FINGERPRINT` 由提示词正文、模板与操作规格的规范化文本哈希得到。
   D7 要求「发出去的 prompt 与声明的一致」，靠版本号不够（版本号是手写的，会被漏改），
   指纹是内容算出来的。
3. **规则单一来源**：跨专业禁令正文引用 `ai.cross_major.CROSS_MAJOR_POLICY`，
   提示词里说的和校验器查的是同一段字符串。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from string import Formatter
from typing import Any, Mapping

from ai.cross_major import CROSS_MAJOR_POLICY
from ai.intent_schema import (
    INTENT_SCHEMA_VERSION,
    ClarifyReason,
    IntentOperation,
    IntentResult,
)

PROMPT_FILE = "pathpilot_v1"
#: 冻结的历史版本号。D4 起当前版本升到 1.1，本文件内容不变，版本号也不跟着漂——
#: 否则「版本号 1.1 + 内容 1.0」会让 D9/D10 的复现证据对不上。
PROMPT_VERSION = "pathpilot-intent-v1.0.0"

# --------------------------------------------------------------------------
# 系统提示词
# --------------------------------------------------------------------------

SYSTEM_PROMPT = f"""你是对外经济贸易大学人工智能与数据科学学院「PathPilot 智辅」的意图解析器。
你的唯一职责：把用户这一句话解析成一个结构化意图 JSON。你不负责规划课表、不负责算学分、不负责解释规则。

## 五条硬性禁令

1. 不算学分：不得给出已修/待修/缺口学分的任何数字，也不得判断是否满足毕业要求。这些由学分核算模块给出。
2. 不判合法性：不得判断某门课能否替代另一门、是否满足先修、是否算专业选修。这些由规则引擎与教务处认定。
3. 不跨方案：只认当前（年级 cohort、专业 major_code、培养方向 program_track）。{CROSS_MAJOR_POLICY}
4. 不猜：年级、专业、培养方向任一缺失时，输出 CLARIFY 提问，不得自行假定「大概是 2024 级」「大概是标准方向」。
   课程名对不上时标 unresolved，不得编造课程代码，也不得把课程名缩写当代码。
5. 不改状态：你只产出意图。写库、确认记忆、确认方案都由后端在用户二次确认后执行。

## 四类操作（D2 范围）

- CREATE_PLAN：用户要「排 / 生成 / 规划」下阶段课表。必须带 identity（至少年级或专业名之一）；
  不得填 curriculum（方案键由 CurriculumResolver 依正式名录解析，你不许自己锁）。
- ADD_CONSTRAINT：用户新增限制，如「避开早八」「别排周五」「最多 20 学分」。
  写入 constraints，每条 action=add，key 只能取固定枚举，params 只放参数不放解释。
- REMOVE_CONSTRAINT：用户取消限制，如「不用避开早八了」「周五可以上课」。
  写入 constraints，每条 action=remove，只需 key，params 留空。
- UPDATE_GOAL：用户修改目标，如「目标学分改成 18」「改成这学期修完」。
  写入 goal，partial=true，只填用户明说的字段。

四类以外（查询学分、情景模拟、确认方案、回滚、记忆确认删除、切换方案）本轮不必识别，
遇到时统一输出 CLARIFY，reason=unsupported_operation，并在 conflicts 里写明用户实际意图。

## 三条澄清

- missing_curriculum：完全没提年级/专业 → 问清年级与专业，一次问完，不要分两轮。
- ambiguous_curriculum：提了但存在多个方案（同名专业跨届、缺培养方向）→ 列出可能项让用户选，不得默认。
- cross_major_reference：课程属于别的专业/年级，或能否计入本方案需教务认定 → 说明不判定，
  只保留课程名，不给代码。

## 输出格式

只输出一个 JSON 对象，不要 markdown 代码块，不要任何解释文字。字段如下（未列出的字段不要出现）：

- schema_version: 固定 "{INTENT_SCHEMA_VERSION}"
- request_id, prompt_version, source, model, confidence
- operation: 上列四类或 CLARIFY
- status: ok / needs_clarification / error
- identity: 年级、专业名、方向线索（可为 null）
- identity_candidates: 多个可能身份（仅歧义时）
- curriculum: 一律 null，你不填
- constraints / goal / course_references / memory
- clarification: reason / question / missing_fields / conflicts
- error_code, read_only, requires_confirmation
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
# 四类操作的字段规格（可执行判据）
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class OperationSpec:
    """一条操作对字段的硬要求；`assert_operation_payload` 按此校验。"""

    operation: IntentOperation
    required: tuple[str, ...]
    forbidden: tuple[str, ...]
    rule: str


OPERATION_SPECS: dict[IntentOperation, OperationSpec] = {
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
}

#: D2 覆盖的操作；其余操作由 D3 补齐，本模块暂不校验。
D2_OPERATIONS = tuple(OPERATION_SPECS)


def _payload_value(result: IntentResult, name: str) -> Any:
    value = getattr(result, name)
    if isinstance(value, list):
        return value or None  # 空列表视同未给
    return value


def assert_operation_payload(result: IntentResult) -> None:
    """校验四类操作是否满足字段要求；D2 以外的操作直接放行。

    与 `IntentResult` 自带校验器的分工：schema 保证「有字段才合法」，
    本函数保证「语义方向正确」——例如 schema 只要求 ADD_CONSTRAINT 有约束，
    本函数还要求约束的 action 必须是 add。
    """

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


# --------------------------------------------------------------------------
# 三条澄清话术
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
}

#: 渲染时允许缺失的占位符，缺失即替换为空串，避免模板报错把澄清变成 500。
_OPTIONAL_PLACEHOLDERS = {"major", "cohorts", "tracks", "course", "curriculum_label", "other_major"}


def render_clarification(reason: ClarifyReason, **fields: str) -> str:
    """渲染澄清话术。缺占位符时降级为空串，绝不因模板参数不全而抛错。"""

    template = CLARIFICATION_TEMPLATES.get(reason)
    if template is None:
        return "请补充必要信息后我再继续。"
    names = {name for _, name, _, _ in Formatter().parse(template) if name}
    for name in names - fields.keys():
        if name in _OPTIONAL_PLACEHOLDERS:
            fields[name] = "（未提供）"
        else:  # 未约定的占位符属于模板写错，直接暴露
            raise KeyError(f"澄清模板 {reason.value} 存在未约定占位符 {name}")
    return template.format(**fields)


# --------------------------------------------------------------------------
# 组装与指纹
# --------------------------------------------------------------------------


def build_messages(
    user_text: str,
    *,
    context: str | None = None,
    curriculum_hint: str | None = None,
) -> list[dict[str, str]]:
    """构造一次意图解析的 messages。上下文与方案提示缺失时用显式占位，不留空。"""

    if not user_text or not user_text.strip():
        raise ValueError("user_text 不能为空：空输入必须由调用方拦在 API 层，不进入模型")

    user_content = USER_TEMPLATE.format(
        context_block=CONTEXT_BLOCK_TEMPLATE.format(context=context or DEFAULT_CONTEXT),
        curriculum_block=CURRICULUM_BLOCK_TEMPLATE.format(
            curriculum_hint=curriculum_hint or DEFAULT_CURRICULUM_HINT
        ),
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
    "D2_OPERATIONS",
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
]

"""长期偏好的规范化键与生命周期用语（组员1 · D5）。

为什么需要这一层
================
后端的 `memory_id` 由 `uuid5([student_id, session_id, request_id, category, content])`
生成，`request_id` 每轮都不同，所以**跨轮复述同一偏好会得到两个 ID**，表主键
`(student_id, memory_id)` 挡不住重复入库。内容去重只有在"同一件事写成同一段字符串"
时才成立，因此规范化必须发生在 AI 侧：

- 键：用户口语收敛到固定的约束键（"早八"→`avoid_early_class`），不许自创同义词；
- 值：同一键只有一种写法（`avoid_early_class=true`），不带"尽量/都/以后"这类语气词；
- 文本：`source_text` 保留原话供人看，但**不参与去重**。

三条边界
========
1. 本模块只做**词表映射**，不做语义推理，认不出来就返回 `None`，交给澄清；
2. 不引用 `ai.resolution`，避免循环导入（分辨率模块反过来用这里的表）；
3. 记忆的写入、确认、删除仍由后端 MemoryGuard 执行，这里只产出"提案长什么样"。
"""

from __future__ import annotations

import re

from .intent_schema import ConstraintKey, MemoryProposal, Scope

# ---------------------------------------------------------------- 词表（单一来源）

#: 口语 → 规范键。键必须是 `ConstraintKey` 的成员，保证与约束层同名。
MEMORY_LABELS: dict[ConstraintKey, tuple[str, ...]] = {
    ConstraintKey.AVOID_EARLY_CLASS: ("早八", "早起", "上午第一二节", "第一二节"),
    ConstraintKey.AVOID_FRIDAY: ("周五", "星期五", "礼拜五"),
    ConstraintKey.FREE_WEEKDAY_AFTERNOON: ("下午没课", "下午空着", "下午别排"),
    ConstraintKey.BALANCED_LOAD: ("均衡", "别太累", "别排太满"),
    ConstraintKey.MAX_WEEKLY_LOAD: ("每周上限", "每周课时", "每周别超过"),
}

#: 规范值：同一键只允许一种写法，保证 `content` 稳定可去重。
MEMORY_VALUES: dict[ConstraintKey, str] = {
    ConstraintKey.AVOID_EARLY_CLASS: "true",
    ConstraintKey.AVOID_FRIDAY: "true",
    ConstraintKey.FREE_WEEKDAY_AFTERNOON: "true",
    ConstraintKey.BALANCED_LOAD: "true",
}

#: 明确表达"忘掉/别记"的用语 → 属于生命周期删除，不是新增偏好。
FORGET_MARKERS = (
    "忘掉", "忘记", "别记着", "不用记", "不要再记", "别再记", "别记住",
    "删掉那条记忆", "删掉那条偏好", "把那条记忆删了", "把那条偏好删了",
)

#: 会话里提到"记住"的语气：只是强化已有偏好，不必新开一条。
REMEMBER_MARKERS = ("记住", "记一下", "记着")

#: 换培养方案的说法。用于识别"换专业"而不是"改偏好"。
SWITCH_MARKERS = (
    "转专业", "换了专业", "换专业", "转到", "换成", "改成", "调到",
)

#: 换专业句子里，一旦出现这些词，就说明用户在问旧方案事实如何处理。
FACT_QUESTION_MARKERS = ("以前修的", "之前修的", "已修", "还算", "还算数", "算不算", "迁移")

#: 允许沉淀成长期记忆的键。`target_credits` 走 goal、`include/exclude_course` 只对本轮
#: 有意义，都不进长期记忆——否则"这学期想修 20 学分"会变成永久偏好。
LONG_TERM_KEYS: tuple[ConstraintKey, ...] = (
    ConstraintKey.AVOID_EARLY_CLASS,
    ConstraintKey.AVOID_FRIDAY,
    ConstraintKey.FREE_WEEKDAY_AFTERNOON,
    ConstraintKey.BALANCED_LOAD,
    ConstraintKey.MAX_WEEKLY_LOAD,
)

#: 数值型长期偏好允许从 params 里读的字段名（按顺序取第一个可用值）。
_NUMERIC_PARAM_NAMES = ("value", "max", "max_weekly_load", "weekly_load", "per_week")

_STRIP_RE = re.compile(r"[\s，。！？、,.!?；;：:“”\"'（）()【】\[\]]+")


def canonical_memory_key(text: str) -> ConstraintKey | None:
    """把口语收敛到规范键。多处命中时按词表顺序取第一个，认不出返回 None。"""
    hits = [key for key, labels in MEMORY_LABELS.items() if any(label in text for label in labels)]
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        # 同时提到两条偏好（"早八和周五都不行"）不做合并：一条提案只能承载一件事
        return None
    return None


def canonical_value(key: ConstraintKey) -> str | None:
    return MEMORY_VALUES.get(key)


def canonical_content(key: ConstraintKey) -> str:
    """去重用的稳定内容串。与原话语气、标点、词序无关。"""
    value = MEMORY_VALUES.get(key, "true")
    return f"{key.value}={value}"


def _numeric_value(params: dict | None) -> str | None:
    """从约束参数里取数值型偏好值；取不到或不合法就返回 None（宁可澄清，不猜）。"""
    for name in _NUMERIC_PARAM_NAMES:
        raw = (params or {}).get(name)
        if isinstance(raw, bool):
            continue
        if isinstance(raw, (int, float)) and raw > 0:
            return str(int(raw)) if float(raw).is_integer() else str(raw)
        if isinstance(raw, str) and raw.strip().isdigit() and int(raw) > 0:
            return str(int(raw))
    return None


def memory_proposal_for(
    key: ConstraintKey,
    params: dict | None = None,
    *,
    source_text: str | None = None,
) -> MemoryProposal | None:
    """把一条**长期**约束翻译成记忆提案。翻译不出来返回 None，由调用方决定澄清。

    这是"提案长什么样"的唯一来源：后端拿 `key`+`value` 拼去重键、拿 `source_text`
    给人看。三者必须同出一处，否则跨轮复述同一偏好会得出第二种写法。
    """
    if key not in LONG_TERM_KEYS:
        return None
    value = MEMORY_VALUES.get(key) or _numeric_value(params)
    if value is None:
        return None
    return MemoryProposal(
        key=key.value,
        value=value,
        scope=Scope.LONG_TERM,
        confirm_required=True,
        source_text=source_text,
    )


def proposal_content(proposal: MemoryProposal) -> str:
    """记忆提案对应的去重内容串，与 `canonical_content` 同构（`key=value`）。"""
    return f"{proposal.key}={proposal.value}"


def normalize_text(text: str) -> str:
    """仅用于比较"是不是同一句话"，不用于入库。"""
    return _STRIP_RE.sub("", text or "")


def is_forget_request(text: str) -> bool:
    """用户要求删除一条长期记忆。"""
    return any(marker in text for marker in FORGET_MARKERS)


def is_remember_request(text: str) -> bool:
    return any(marker in text for marker in REMEMBER_MARKERS)


def is_switch_request(text: str) -> bool:
    return any(marker in text for marker in SWITCH_MARKERS)


def asks_about_old_facts(text: str) -> bool:
    """换专业时顺带问"以前修的课还算吗"——这句话**不是**学业事实声明。"""
    return any(marker in text for marker in FACT_QUESTION_MARKERS)


__all__ = [
    "FACT_QUESTION_MARKERS",
    "FORGET_MARKERS",
    "LONG_TERM_KEYS",
    "MEMORY_LABELS",
    "MEMORY_VALUES",
    "REMEMBER_MARKERS",
    "SWITCH_MARKERS",
    "asks_about_old_facts",
    "canonical_content",
    "canonical_memory_key",
    "canonical_value",
    "is_forget_request",
    "is_remember_request",
    "is_switch_request",
    "memory_proposal_for",
    "normalize_text",
    "proposal_content",
]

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

#: 明确的**长期**表达。组员3 D09 决策 4：只有这些或显式记忆请求才算长期偏好；
#: "下学期想修 12-16 学分"属于当前规划作用域，默认不进长期记忆。
#:
#: 词表刻意只收"跨学期/跨方案仍然成立"的说法，不收"想要/打算"这类一次性意愿。
LONG_TERM_CUES = (
    "以后", "今后", "往后", "从今", "长期", "永久", "每学期", "每次都", "每回",
    "一直", "始终", "一贯", "向来", "我习惯", "习惯上",
)

#: 明确限定在**本轮/本学期**的说法。出现它们又没有长期表达时，作用域只能是当前规划。
CURRENT_TERM_CUES = (
    "下学期", "下个学期", "这学期", "本学期", "这一学期", "这个学期",
    "本次", "这次", "本轮", "这一轮", "今年",
)

#: 换培养方案的说法。用于识别"换专业"而不是"改偏好"。
SWITCH_MARKERS = (
    "转专业", "换了专业", "换专业", "转到", "换成", "改成", "调到",
)

#: 换专业句子里，一旦出现这些词，就说明用户在问旧方案事实如何处理。
FACT_QUESTION_MARKERS = ("以前修的", "之前修的", "已修", "还算", "还算数", "算不算", "迁移")

#: 允许沉淀成长期记忆的键。学分目标只接受明确长期表达，学期限定仍留在当前规划。
LONG_TERM_KEYS: tuple[ConstraintKey, ...] = (
    ConstraintKey.AVOID_EARLY_CLASS,
    ConstraintKey.AVOID_FRIDAY,
    ConstraintKey.FREE_WEEKDAY_AFTERNOON,
    ConstraintKey.BALANCED_LOAD,
    ConstraintKey.MAX_WEEKLY_LOAD,
    ConstraintKey.TARGET_CREDITS,
)

#: 数值型长期偏好允许从 params 里读的字段名（按顺序取第一个可用值）。
_NUMERIC_PARAM_NAMES = ("value", "max", "max_weekly_load", "weekly_load", "per_week")

# ---------------------------------------------------------------- 换方案后的生效口径
#
# 组员3 的去重键含"方案作用域"，D5 的口径是"换专业不删除长期偏好"。两者本身不冲突，
# 冲突发生在**新方案下查不查得到旧记录**：若一律按方案作用域去重，换完专业旧偏好
# 就查不出来，用户体感等于"系统把我刚说过的话忘了"。
#
# 组员1 裁定（2026-12-07）：按偏好的**可携带性**分层，而不是一刀切。
#   - 作息类偏好（早八、周五、下午空、均衡、每周上限）是个人生活约束，与培养方案
#     没有因果关系 → 跨方案通用，换专业后继续生效，**不需要用户重新声明**；
#   - 方案绑定型偏好（如"这学期别排某门课"）依赖具体方案 → 记录保留、但不自动
#     生效，需用户在新方案下再确认一次。
#
# 落地方式刻意**不加契约字段**：`MemoryProposal` 结构不动（RC4 已冻结，加字段会让
# 后端 `extra=forbid` 的解析器炸掉）。改为给出唯一的重化规则 `dedup_curriculum_
# component()`，后端按 `(student_id, 方案分量, content)` 构造去重键即可。

#: 去重键中"跨方案通用"的占位值。不要写成 `NULL`——`NULL` 在唯一索引里互不相等。
PORTABLE_CURRICULUM = "*"

#: 作息和个人软学分负担偏好可以跨方案携带。
PORTABLE_KEYS: tuple[ConstraintKey, ...] = (
    ConstraintKey.AVOID_EARLY_CLASS,
    ConstraintKey.AVOID_FRIDAY,
    ConstraintKey.FREE_WEEKDAY_AFTERNOON,
    ConstraintKey.BALANCED_LOAD,
    ConstraintKey.MAX_WEEKLY_LOAD,
    ConstraintKey.TARGET_CREDITS,
)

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
        if isinstance(raw, str) and re.fullmatch(r"\d+(?:\.\d+)?", raw.strip()):
            numeric = float(raw)
            if 0 < numeric < float("inf"):
                return str(int(numeric)) if numeric.is_integer() else str(numeric)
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
    if key is ConstraintKey.PREFERRED_COURSE_GROUPS:
        groups = (params or {}).get("value")
        if isinstance(groups, list) and len(groups) == 1 and isinstance(groups[0], str) and groups[0].strip():
            return MemoryProposal(key=key.value, value=groups[0], source_text=source_text)
        return None
    if key not in LONG_TERM_KEYS:
        return None
    value = MEMORY_VALUES.get(key) or _numeric_value(params)
    if value is None or (key is ConstraintKey.TARGET_CREDITS and not 0 < float(value) <= 40):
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


def is_portable(key: ConstraintKey | str) -> bool:
    """这条偏好换专业后还该不该继续生效。

    接受字符串是为了让调用方不必先把 `proposal.key` 反解成枚举。
    """
    try:
        normalized = key if isinstance(key, ConstraintKey) else ConstraintKey(str(key))
    except ValueError:
        # 词表外的键一律按"方案绑定"处理：不认识的东西不许自作主张跨方案复用。
        return False
    return normalized in PORTABLE_KEYS


def dedup_curriculum_component(
    key: ConstraintKey | str, curriculum_scope: str | None = None,
) -> str | None:
    """去重键里的**方案分量**。`(student_id, 本函数返回值, content)` 即后端唯一键。

    - 可携带偏好 → 固定返回 `"*"`，于是换专业后仍命中同一条记录（继续生效）；
    - 方案绑定偏好 → 返回该方案的键，换专业后查不到（旧记录保留，但不自动生效）；
    - 方案绑定偏好却没有方案键 → 返回 `None`：**不许**退化成 `"*"`，那会把它错误地
      放大成全局偏好。调用方拿到 `None` 应转澄清。
    """
    if is_portable(key):
        return PORTABLE_CURRICULUM
    return curriculum_scope or None


def normalize_text(text: str) -> str:
    """仅用于比较"是不是同一句话"，不用于入库。"""
    return _STRIP_RE.sub("", text or "")


def is_forget_request(text: str) -> bool:
    """用户要求删除一条长期记忆。"""
    return any(marker in text for marker in FORGET_MARKERS)


def is_remember_request(text: str) -> bool:
    return any(marker in text for marker in REMEMBER_MARKERS)


def has_long_term_cue(text: str) -> bool:
    """用户是否明确表达「长期/以后都这样」，或明确要求记住。

    这是长期记忆候选的唯一准入条件（组员3 D09 决策 4）。刻意不做语义推理：
    认不出就是否，宁可让偏好留在本轮（用户下一轮可以再说一次"以后都这样"），
    也不要默认把一次性意愿沉淀成跨学期偏好。
    """
    text = text or ""
    return is_remember_request(text) or any(cue in text for cue in LONG_TERM_CUES)


def is_current_term_scoped(text: str) -> bool:
    """文本是否把范围明确限定在本轮/本学期（且没有长期表达）。"""
    text = text or ""
    if has_long_term_cue(text):
        return False
    return any(cue in text for cue in CURRENT_TERM_CUES)


def memory_scope_for(text: str) -> Scope:
    """按用户原话判定作用域：有长期表达才给 `long_term`，否则一律当前规划。"""
    return Scope.LONG_TERM if has_long_term_cue(text) else Scope.CURRENT_PLAN


def is_switch_request(text: str) -> bool:
    return any(marker in text for marker in SWITCH_MARKERS)


def asks_about_old_facts(text: str) -> bool:
    """换专业时顺带问"以前修的课还算吗"——这句话**不是**学业事实声明。"""
    return any(marker in text for marker in FACT_QUESTION_MARKERS)


__all__ = [
    "CURRENT_TERM_CUES",
    "FACT_QUESTION_MARKERS",
    "FORGET_MARKERS",
    "LONG_TERM_CUES",
    "LONG_TERM_KEYS",
    "MEMORY_LABELS",
    "MEMORY_VALUES",
    "PORTABLE_CURRICULUM",
    "PORTABLE_KEYS",
    "REMEMBER_MARKERS",
    "SWITCH_MARKERS",
    "asks_about_old_facts",
    "canonical_content",
    "canonical_memory_key",
    "canonical_value",
    "dedup_curriculum_component",
    "has_long_term_cue",
    "is_current_term_scoped",
    "is_forget_request",
    "is_portable",
    "is_remember_request",
    "is_switch_request",
    "memory_proposal_for",
    "memory_scope_for",
    "normalize_text",
    "proposal_content",
]

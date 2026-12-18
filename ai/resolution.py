"""指代 / 否定 / 撤销消解（组员1 · D3）。

设计原则：**规则消解，消解不了就澄清**
=====================================
D3 的目标不是"让模型猜对"，而是"让猜不出来的地方明确交回用户"。本模块只做四件
可判定的事，每件事都有"证据不足"的出口：

1. **指代**（"这门课 / 刚才那门"）——只在上下文能给出**唯一**课程代码时解析成
   `resolved`；给出多个标 `ambiguous` 并列出候选；一个也没有标 `unresolved`。
   任何情况下都不生成模型记忆里的课程代码（与 `cross_major` 禁令一致）。
2. **否定/纠正**（"不是周五，是周一" / "早八不要了"）——**只在这句话指向已有状态时**
   才改成 remove：要么点名了上下文里生效的约束（"早八"→`avoid_early_class`），要么用了
   "不是/改成/换成"这类修订词。单纯说"别给我排早八"是**新增**一条回避约束，不是删除，
   这一点不能搞反——否则用户一句正常的偏好会被执行成反操作。
3. **撤销**（"改回去"）——只认上下文给出的精确版本号（C13）。v3 `ChatContext` 目前
   没有当前/上一方案版本，拿不到就转 `CLARIFY + missing_field`，不推算、不猜 v-1。
4. **作用域**——出现"以后/每次/默认"升级为 `long_term`（写入长期记忆须用户确认），
   出现"这次/暂时/这学期"保持 `current_plan`；两者都没有时沿用调用方默认值。
5. **记忆生命周期**（D5）——"忘掉/别记着"是删记忆，走 `DELETE_MEMORY`，缺 ID 就澄清；
   "别再给我排早八"是新增/强化偏好，不是删除；换专业只给身份线索，不产出删除约束，
   也不把旧专业已修课程写成 `scope=fact` 的约束。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .intent_schema import (
    ClarifyReason,
    ConstraintKey,
    CourseReference,
    IntentOperation,
    IntentStatus,
    Scope,
)
from .memory_keys import (
    asks_about_old_facts,
    canonical_memory_key,
    canonical_value,
    is_forget_request,
    is_switch_request,
    memory_proposal_for,
    proposal_content,
)
from .turn_context import PendingMemory, TurnContext

# ---------------------------------------------------------------- 词表（单一来源）

#: D5 起"别再"不再算取消标记：「别再给我排早八」是**新增/强化**偏好，
#: 只有当句子点名了生效中的约束（"早八不要了"）才执行删除。
DISMISSAL_MARKERS = ("不要了", "不想要了", "取消", "撤掉", "去掉", "删掉")
CORRECTION_MARKERS = ("不是", "改成", "换成", "不对", "改为", "应该是")
LONG_TERM_MARKERS = ("以后", "今后", "一直", "每次", "默认", "长期", "从现在起", "往后",
                     "每学期", "每个学期", "再也不", "别再", "不要再")
TURN_MARKERS = ("这次", "本次", "暂时", "这学期", "这轮", "先", "当前")
COURSE_ANAPHORS = ("这门课", "那门课", "刚才那门", "刚说的课", "这门", "那门", "它")
PLAN_ANAPHORS = ("刚才的方案", "刚才那个方案", "上一个方案", "之前的方案", "原方案", "原来的方案")
ROLLBACK_MARKERS = ("改回去", "回退", "撤回", "撤销", "还原", "还是按原来的")

#: 学分上下限的宾语词。`撤销` 同时是方案回滚词，靠这张表把"撤销学分限制"挡回去：
#: 该句要撤的是**本轮的学分条件**，不是把课表退回上一版（实测会被误判成 ROLLBACK_PLAN）。
CREDIT_LIMIT_OBJECTS = ("学分上限", "学分下限", "学分限制", "学分区间", "学分范围",
                        "学分约束", "学分要求", "目标学分", "学分目标")

#: 只有这些说法才构成**硬性**学分条件；「尽量 / 希望 / 目标学分」是软目标。
HARD_CREDIT_MARKERS = ("必须", "最少", "至少", "最低", "最多", "至多", "不超过",
                       "不低于", "不高于", "上限", "下限", "固定", "区间", "范围")

#: 用户把**两端都说了**的区间（「12 到 16 学分」「12-16 学分」）。
#: 这类表达即使不带「必须/上限/区间」也明确是硬边界——真实 Qwen 对
#: 「规划下学期 12 到 16 学分的方案」正确产出 `credit_range=[12,16]`，
#: 但 D07 的软硬兜底只认硬性措辞，会把它当软目标撤掉，规划就丢了学分边界。
_EXPLICIT_CREDIT_RANGE = re.compile(
    r"(?<![\d.])(\d{1,2}(?:\.\d{1,2})?)\s*(?:到|至|-|~|～|—|–|/)\s*"
    r"(\d{1,2}(?:\.\d{1,2})?)\s*(?:个)?\s*学分")

def normalize_credits(text: str) -> str:
    """Convert quantities only next to a credit unit or a credit range."""
    digits = "零一二三四五六七八九"
    def convert(match):
        token = match[0].replace("两", "二").replace("〇", "零")
        whole, _, fraction = token.partition("点")
        if "十" in whole:
            left, right = whole.split("十")
            value = str((digits.index(left) if left else 1)*10 + (digits.index(right) if right else 0))
        else:
            value = "".join(str(digits.index(c)) for c in whole)
        return value + ("." + "".join(str(digits.index(c)) for c in fraction) if fraction else "")
    digit = "[零〇一二两三四五六七八九]"
    quantity = rf"(?:{digit}?十{digit}?|{digit}{{1,2}})(?:点{digit}{{1,2}})?"
    text = re.sub(rf"(?<![百千万十零一二三四五六七八九]){quantity}(?=\s*(?:个?\s*学分|[到至~～—–-]\s*(?:{quantity}|\d+(?:\.\d+)?)\s*个?学分))", convert, text)
    return re.sub(r"(?<=\d)\s*个\s*学分", "学分", text)


def credit_interval(text: str) -> tuple[float, float, bool] | None:
    match = _EXPLICIT_CREDIT_RANGE.search(normalize_credits(text))
    if not match:
        return None
    clause = re.split(r"[，,；;。！？]", text[:match.start()])[-1]
    strong = any(word in clause for word in HARD_CREDIT_MARKERS if word not in {"范围", "区间"})
    soft = any(word in clause for word in ("尽量", "希望", "最好", "优先", "目标", "可以的话", "争取"))
    return float(match[1]), float(match[2]), strong or not soft


COURSE_CODE_RE = re.compile(r"\b([A-Z]{2,4}\d{3,4})\b")
QUOTED_COURSE_RE = re.compile(r"[《「“\"]([^》」”\"]{2,24})[》」”\"]")

WEEKDAY_WORDS = {
    "周一": "Mon", "星期一": "Mon", "礼拜一": "Mon",
    "周二": "Tue", "星期二": "Tue", "礼拜二": "Tue",
    "周三": "Wed", "星期三": "Wed", "礼拜三": "Wed",
    "周四": "Thu", "星期四": "Thu", "礼拜四": "Thu",
    "周五": "Fri", "星期五": "Fri", "礼拜五": "Fri",
    "周六": "Sat", "星期六": "Sat", "礼拜六": "Sat",
    "周日": "Sun", "星期日": "Sun", "周天": "Sun", "星期天": "Sun", "礼拜天": "Sun",
}

# 用户口语 → 约束键：用于判断这句话是不是在点名一条已有约束
KEY_LABELS = {
    ConstraintKey.AVOID_EARLY_CLASS: ("早八", "早起", "上午第一二节"),
    ConstraintKey.AVOID_FRIDAY: ("周五", "星期五"),
    ConstraintKey.FREE_WEEKDAY_AFTERNOON: ("下午没课", "下午空着"),
    ConstraintKey.TARGET_CREDITS: ("学分目标", "目标学分"),
    ConstraintKey.PREFERRED_COURSE_GROUPS: ("课程类别", "类别偏好", "通识课程", "通识"),
    ConstraintKey.MAX_WEEKLY_LOAD: ("每周上限", "每周课时"),
    ConstraintKey.BALANCED_LOAD: ("均衡", "别太累"),
}

SWAPPED_KEY = {
    ConstraintKey.INCLUDE_COURSE: ConstraintKey.EXCLUDE_COURSE,
    ConstraintKey.EXCLUDE_COURSE: ConstraintKey.INCLUDE_COURSE,
}


# ---------------------------------------------------------------- 判定函数


def mentions_course_anaphor(text: str) -> bool:
    return any(marker in text for marker in COURSE_ANAPHORS)


def mentions_plan_anaphor(text: str) -> bool:
    return any(marker in text for marker in PLAN_ANAPHORS)


def has_rollback_marker(text: str) -> bool:
    return any(marker in text for marker in ROLLBACK_MARKERS)


def mentions_credit_limit(text: str) -> bool:
    """这句撤的是**学分条件**（不是方案版本）。"""
    return any(item in text for item in CREDIT_LIMIT_OBJECTS)


def _is_known_constraint(key: object) -> bool:
    """键是否在 AI 自己的约束词表里（模型自造的键不算）。"""

    try:
        ConstraintKey(str(key))
    except (KeyError, ValueError):
        return False
    return True


def has_correction_marker(text: str) -> bool:
    return any(marker in text for marker in CORRECTION_MARKERS)


def has_dismissal_marker(text: str) -> bool:
    return any(marker in text for marker in DISMISSAL_MARKERS)


def weekday_in(text: str) -> str | None:
    for word, value in WEEKDAY_WORDS.items():
        if word in text:
            return value
    return None


def scope_from_text(text: str, default: Scope = Scope.CURRENT_PLAN) -> Scope:
    """学期限定和明确拒绝保存优先，长期表达才可跨会话。"""
    if re.search(r"(?:这|本|下|当前)(?:个)?学期|(?:仅|只)限本轮", text):
        return Scope.CURRENT_PLAN
    if re.search(r"(?:不(?:需要|用|要)|无需|别)\s*(?:长期)?(?:记住|记下|保存)", text):
        return Scope.CURRENT_PLAN
    if re.search(r"(?:按|沿用|读取|查看|参考|使用).{0,18}(?:偏好|记忆)", text) and not re.search(
        r"(?:记住|记下|存为偏好|保存为.{0,4}偏好)", text,
    ):
        return Scope.CURRENT_PLAN
    if any(marker in text for marker in LONG_TERM_MARKERS) or re.search(
        r"(?:记住|记下|存为偏好|保存为.{0,4}偏好)", text,
    ):
        return Scope.LONG_TERM
    if any(marker in text for marker in TURN_MARKERS):
        return Scope.CURRENT_PLAN
    return default


def _codes_from_params(params: dict[str, Any]) -> list[str]:
    codes: list[str] = []
    for name in ("course_code", "course_codes"):
        value = params.get(name)
        if isinstance(value, str):
            codes.append(value)
        elif isinstance(value, (list, tuple)):
            codes.extend(str(item) for item in value if isinstance(item, str))
    return codes


def context_course_codes(context: TurnContext | None) -> list[str]:
    """上下文里出现过的课程代码（去重保序）。仅来自生效状态，不来自模型记忆。"""
    if context is None:
        return []
    seen: list[str] = []
    for delta in context.effective_state:
        for code in _codes_from_params(delta.params):
            if code not in seen:
                seen.append(code)
    return seen


def named_active_keys(text: str, context: TurnContext | None) -> list[ConstraintKey]:
    """这句话点名了上下文中哪些**生效中**的约束。"""
    if context is None:
        return []
    active = {delta.key for delta in context.effective_state if delta.action == "add"}
    hits: list[ConstraintKey] = []
    for key in active:
        labels = KEY_LABELS.get(key, ())
        if key.value in text or any(label in text for label in labels):
            hits.append(key)
    # avoid_friday 与 "周五" 同词，避免与 avoid_early_class 同时命中时重复
    return sorted(set(hits), key=lambda item: item.value)


# ---------------------------------------------------------------- 记忆目标指认


def memory_label(item: PendingMemory) -> str:
    """候选的人类可读标签（沿用约束标签表，回落到键名）。"""

    try:
        labels = KEY_LABELS.get(ConstraintKey(item.key), ())
    except ValueError:
        labels = ()
    head = labels[0] if labels else item.key
    return f"{head}={item.value}"


def _pick_memory_target(text: str, model_key: str | None,
                        legal: list[PendingMemory]) -> PendingMemory | None:
    """在"不擅自选取"的前提下，从合法目标里找出**唯一**能指认的那一条。

    判定顺序：
    1. 只有一条候选：模型给的 key 与它冲突就算没指认；不冲突就用它。
    2. 多条候选：**只认用户原句里的标签**（"那条早八的"）。模型自己挑的 key 不算证据——
       实测模型会在两条候选里随手挑一条，用户并没有说哪条（真实调用第 4 例）。
    3. 其余全部视为未指认，交给澄清。
    """

    if not legal:
        return None
    if len(legal) == 1:
        only = legal[0]
        return None if model_key is not None and model_key != only.key else only
    by_text = []
    for item in legal:
        try:
            labels = KEY_LABELS.get(ConstraintKey(item.key), ())
        except ValueError:
            labels = ()
        if item.key in text or any(label in text for label in labels):
            by_text.append(item)
    return by_text[0] if len(by_text) == 1 else None


def _memory_question(action: str, legal: list[PendingMemory],
                     pool: list[PendingMemory], text: str) -> str:
    """澄清问句：把"没候选"和"候选不止一条"分开说清楚。"""

    verb = "确认" if action == "confirm" else "删除"
    if legal:
        listed = "、".join(f"「{memory_label(item)}」" for item in legal)
        if len(legal) == 1:
            return f"要{verb}这条 {listed} 吗？请明确回复。"
        return f"现在有 {len(legal)} 条可{verb}的偏好：{listed}。请指明要{verb}哪一条。"
    if pool:
        if action == "delete":
            return ("这条偏好还没确认过，删除只作用于已生效的偏好；"
                    "要说撤掉这个提议，或者先确认再删。")
        return "眼下没有待确认的偏好，先说说你想长期保持什么，我建候选后再确认。"
    return ("要确认哪一条长期偏好？我这边没有拿到可确认的候选。"
            if action == "confirm"
            else "要删除哪一条长期偏好？我这边没有拿到可删除的条目。")


# ---------------------------------------------------------------- 主流程




def resolve_course_references(text: str, context: TurnContext | None,
                              surface: str | None = None) -> list[CourseReference]:
    """把"这门课/那门课"解析成课程指代；解析不出来一律 unresolved。"""
    codes = COURSE_CODE_RE.findall(text)
    if codes:
        return [CourseReference(surface=code, resolution="resolved", course_code=code)
                for code in dict.fromkeys(codes)]

    quoted = QUOTED_COURSE_RE.findall(text)
    if quoted:
        # 用户给的是课程名而非代码：名称→代码的匹配属方案目录职责，AI 不猜
        return [CourseReference(surface=name, resolution="unresolved") for name in quoted]

    if surface is None:
        if not mentions_course_anaphor(text):
            return []
        surface = next(marker for marker in COURSE_ANAPHORS if marker in text)

    known = context_course_codes(context)
    if len(known) == 1:
        return [CourseReference(surface=surface, resolution="resolved", course_code=known[0])]
    if len(known) > 1:
        return [CourseReference(surface=surface, resolution="ambiguous", candidates=list(known))]
    return [CourseReference(surface=surface, resolution="unresolved")]


#: 学业事实措辞 → 结论。取值对齐 v3 的 `CompletionStatus`。
FACT_STATUS_MARKERS: tuple[tuple[str, str], ...] = (
    ("挂了", "FAILED"), ("挂科", "FAILED"), ("不及格", "FAILED"), ("没过", "FAILED"),
    ("fail", "FAILED"), ("重修", "FAILED"),
    ("已修", "PASSED"), ("修完", "PASSED"), ("通过了", "PASSED"), ("过了", "PASSED"),
    ("在修", "IN_PROGRESS"), ("正在修", "IN_PROGRESS"), ("正在上", "IN_PROGRESS"),
)

#: "以前修的还算吗"这类在问规则，不是声明事实；换专业场景已在 2c 单独处理。
_FACT_QUESTION_HINTS = ("还算", "算不算", "算数", "能不能算", "能不能抵")


def fact_status_of(text: str) -> str | None:
    """这句话是不是在陈述"某门课已修/挂了/在修"。是则返回结论，否则 None。"""
    lowered = text.lower()
    if any(hint in text for hint in _FACT_QUESTION_HINTS):
        return None
    for marker, status in FACT_STATUS_MARKERS:
        if marker in lowered:
            return status
    return None


# ---------------------------------------------------------------- 约束修订


def revise_constraints(text: str, context: TurnContext | None,
                       constraints: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """否定/纠正句改写约束方向。返回 None 表示"这句话不是在改已有状态"。

    两种可判定情形：
    - 点名了生效中的约束（"早八不要了"）→ 该键转 remove；
    - 修订词 + 星期（"不是周五，是周一"）→ 旧值 remove + 新值 add。
    其余情况（"别给我排早八"）保持原方向，当作新增约束处理。
    """
    active = [delta for delta in (context.effective_state if context else [])
              if delta.action == "add"]

    # 情形 1：修订词 + 星期，且"避开早八"确实在生效 → 换参数而不是新增一条
    weekday = weekday_in(text)
    if weekday and has_correction_marker(text) and active:
        if any(delta.key is ConstraintKey.AVOID_EARLY_CLASS for delta in active):
            target = ConstraintKey.AVOID_EARLY_CLASS.value
            return [
                {"key": target, "action": "remove"},
                {"key": target, "action": "add", "params": {"weekday": weekday}},
            ]

    # 情形 2：点名生效约束 + 取消语气
    if has_dismissal_marker(text) or has_correction_marker(text):
        named = named_active_keys(text, context)
        if named:
            constraining = {item["key"]: item for item in constraints}
            revised = []
            for key in named:
                current = constraining.get(key.value)
                entry = {"key": key.value, "action": "remove"}
                if current and current.get("scope"):
                    entry["scope"] = current["scope"]
                revised.append(entry)
            if revised:
                return revised

    # 情形 3：课程指代 + 取消语气 → include/exclude 互换（参数沿用上下文里的课程代码）
    if mentions_course_anaphor(text) and (has_dismissal_marker(text)
                                         or has_correction_marker(text)):
        active_course = [delta for delta in active
                         if delta.key in (ConstraintKey.INCLUDE_COURSE,
                                          ConstraintKey.EXCLUDE_COURSE)]
        if len(active_course) == 1:
            delta = active_course[0]
            if delta.key is ConstraintKey.INCLUDE_COURSE:
                return [{"key": ConstraintKey.EXCLUDE_COURSE.value, "action": "add",
                         "params": dict(delta.params)}]
            return [{"key": ConstraintKey.EXCLUDE_COURSE.value, "action": "remove",
                     "params": dict(delta.params)}]
    return None


# ---------------------------------------------------------------- 消解入口


@dataclass
class ResolutionResult:
    payload: dict[str, Any]
    notes: list[str] = field(default_factory=list)

    @property
    def clarified(self) -> bool:
        return self.payload.get("status") == IntentStatus.NEEDS_CLARIFICATION.value


def _clarify(payload: dict[str, Any], reason: ClarifyReason, question: str,
             missing: list[str]) -> dict[str, Any]:
    data = dict(payload)
    data["operation"] = IntentOperation.CLARIFY.value
    data["status"] = IntentStatus.NEEDS_CLARIFICATION.value
    data["curriculum"] = None  # 待澄清不得锁定方案（schema 硬约束）
    data["clarification"] = {
        "reason": reason.value, "question": question,
        "missing_fields": missing, "conflicts": [],
    }
    # 澄清时要摘掉可执行变更，但保留 fact_claims——它是只读候选，
    # 是"已识别但未落库"的唯一证据，不能跟着一起丢。
    for name in ("plan_version", "plan_id", "goal", "constraints", "memory", "memory_id"):
        data.pop(name, None)
    data["requires_confirmation"] = False  # 待澄清时不得声称"已在等确认"
    return data


def _recover_context_clarification(payload: dict[str, Any], text: str,
                                   context: TurnContext | None) -> tuple[dict[str, Any], list[str]]:
    """模型误澄清时，只用后端已下发的唯一目标恢复操作，不补造任何 ID 或版本。"""
    data = dict(payload)
    if context is None or data.get("operation") != IntentOperation.CLARIFY.value:
        return data, []
    clarification = data.get("clarification") or {}
    reason = clarification.get("reason")
    target_reasons = {
        ClarifyReason.MISSING_FIELD.value,
        ClarifyReason.TARGET_CONFIRMATION_REQUIRED.value,
        ClarifyReason.MISSING_CURRICULUM.value,
        ClarifyReason.AMBIGUOUS_CURRICULUM.value,
        ClarifyReason.AMBIGUOUS_COURSE_REFERENCE.value,
    }
    if reason not in target_reasons:
        return data, []

    candidate = context.pending_memory
    memory_confirmation = "确认" in text and any(word in text for word in ("偏好", "记忆", "这条", "那条"))
    if candidate is not None and candidate.status == "pending" and memory_confirmation:
        data.update(operation=IntentOperation.CONFIRM_MEMORY.value, status=IntentStatus.OK.value,
                    clarification=None, memory_id=candidate.memory_id, requires_confirmation=True,
                    memory={"key": candidate.key, "value": candidate.value,
                            "scope": Scope.LONG_TERM.value, "confirm_required": True,
                            "source_text": text})
        return data, [f"误澄清恢复：pending_memory {candidate.memory_id}"]

    plan = context.current_plan
    plan_confirmation = (("确认" in text and any(word in text for word in ("方案", "规划", "计划")))
                         or ("就按" in text and "方案" in text))
    if plan is not None and plan_confirmation:
        data.update(operation=IntentOperation.CONFIRM_PLAN.value, status=IntentStatus.OK.value,
                    clarification=None, plan_id=plan.plan_id, plan_version=plan.version,
                    curriculum=plan.curriculum.model_dump(mode="json"), requires_confirmation=True)
        return data, [f"误澄清恢复：current_plan {plan.plan_id}@v{plan.version}"]

    semester = any(word in text for word in ("学期", "大一", "大二", "大三", "大四"))
    planning = any(word in text for word in ("哪些课", "怎么选", "如何选", "选课", "课程安排", "排课"))
    if context.curriculum is not None and semester and planning:
        key = context.curriculum
        identity = {name: getattr(key, name) for name in (
            "cohort", "major_code", "program_track", "curriculum_id", "curriculum_version")}
        data.update(operation=IntentOperation.CREATE_PLAN.value, status=IntentStatus.OK.value,
                    clarification=None, identity=identity, identity_candidates=[], curriculum=None,
                    course_references=[], read_only=False, requires_confirmation=False)
        return data, ["误澄清恢复：已绑定方案的整学期规划"]
    return data, []


def apply(payload: dict[str, Any], text: str,
          context: TurnContext | None, *, enforce_legal_ids: bool = True) -> ResolutionResult:
    """解析真实模型时校验服务端记忆 ID，离线脚本保留既有后端授权测试。"""
    data, notes = _recover_context_clarification(payload, text, context)
    operation = IntentOperation(data["operation"])
    constraints = [dict(item) for item in data.get("constraints", [])]

    # 0) 记忆生命周期：先说"忘掉/别记着"，那是删记忆，不是改本轮约束。
    #    删除必须走 DELETE_MEMORY（后端有确认与事务），不能降级成 REMOVE_CONSTRAINT。
    if is_forget_request(text) and operation not in (
            IntentOperation.CONFIRM_MEMORY, IntentOperation.DELETE_MEMORY):
        key = canonical_memory_key(text)
        data["operation"] = IntentOperation.DELETE_MEMORY.value
        data.pop("constraints", None)
        data.pop("goal", None)
        if key is not None:
            data["memory"] = {
                "key": key.value, "value": canonical_value(key) or "true",
                "scope": Scope.LONG_TERM.value, "confirm_required": True,
                "source_text": text,
            }
        notes.append(f"记忆删除：{key.value if key else '目标未识别'}")
        if not data.get("memory_id"):
            return ResolutionResult(_clarify(
                data, ClarifyReason.MISSING_FIELD,
                "要删除哪一条长期偏好？请指认具体那一条。",
                ["memory_id"],
            ), notes + ["缺记忆目标 ID，转澄清"])
        operation = IntentOperation(data["operation"])

    # 0b) 学分上下限是经 `goal.credit_range` 表达，由后端 `credit_limits.py` 负责业务状态。
    #    AI 词表里没有这个键，真实模型会自造 `credit_target` / `credit_bounds`——留着必然
    #    schema 拒绝（整轮 500），而它的语义也不是"删掉某条本轮约束"。
    #    只在句子确实在说学分条件时清掉，免得掩盖别的字段错误。
    if mentions_credit_limit(text) and constraints:
        kept = [item for item in constraints if _is_known_constraint(item.get("key"))]
        if len(kept) != len(constraints):
            notes.append("学分条件：丢弃非词表学分键 "
                         + ", ".join(str(item.get("key")) for item in constraints
                                     if not _is_known_constraint(item.get("key"))))
            constraints = kept
            data["constraints"] = constraints
            if not constraints and operation in (
                    IntentOperation.ADD_CONSTRAINT, IntentOperation.REMOVE_CONSTRAINT):
                # 这一句整个是"改学分上下限"。AI 词表里没有这个键（上下限归后端
                # `credit_limits.py`），硬塞一个自造键只会
                # 让 schema 拒绝整轮。如实交回：说清这是学分条件操作，由后端解析执行，
                # 不再伪装成方案回滚，也不假装已经改好。
                return ResolutionResult(_clarify(
                    data, ClarifyReason.UNSUPPORTED_OPERATION,
                    "学分上下限由后端的学分条件解析处理：我可以识别到你在改学分限制，"
                    "但具体是撤全部还是只撤单边，请再说清楚一点（例如「撤销学分上限」）。",
                    ["credit_bounds"],
                ), notes + ["学分条件：AI 词表无此键，交回后端学分解析"])

    # 0c) 软硬分流兜底：模型会把「目标学分改成 15」也塞进 `credit_range=[15,15]`，
    #     一旦带上区间，下游会当成硬约束（实测整轮被降级成"请说明想做什么"）。
    #     没有硬性说法就撤掉区间，只留软目标。
    #     例外：用户把两端都说了（「12 到 16 学分」）——这就是硬边界，
    #     不能因为没有"必须/上限"这类词就撤掉，否则规划会丢掉用户明确给的区间。
    goal = data.get("goal")
    if isinstance(goal, dict) and goal.get("credit_range") is not None:
        interval = credit_interval(text)
        if interval and not interval[2]:
            low, high, _ = interval
            if 0 <= low <= high <= 40:
                goal["target_credits"] = round((low + high) / 2)
            goal["credit_range"] = None
            notes.append("软区间：以区间中点为目标，撤销 credit_range")
        elif not interval and not any(marker in text for marker in HARD_CREDIT_MARKERS):
            goal["credit_range"] = None
            notes.append("软目标：无硬性措辞且未明确给出两端 -> 撤销 credit_range")
        elif interval:
            notes.append("显式区间：用户给了两端 -> 保留 credit_range")

    # 1) 否定/纠正：先于作用域判断，避免被改写后的约束再推一次 scope
    revised = revise_constraints(text, context, constraints) if constraints else None
    if revised is not None:
        constraints = [dict(item) for item in revised]
        notes.append("修订：" + ", ".join(f"{i['key']}:{i['action']}" for i in constraints))

    # 只有用户的原话能授权把偏好提议为长期记忆。
    user_scope = scope_from_text(text)
    enforce_user_scope = data.get("source") == "qwen"
    downgraded = False
    for item in constraints:
        if "scope" not in item or (enforce_user_scope and item["scope"] == Scope.LONG_TERM.value
                                   and user_scope is Scope.CURRENT_PLAN):
            downgraded |= item.get("scope") == Scope.LONG_TERM.value
            item["scope"] = user_scope.value
            notes.append(f"scope {item['key']} <- {item['scope']}（用户原话）")
    if constraints:
        data["constraints"] = constraints
    if (enforce_user_scope and user_scope is Scope.CURRENT_PLAN
            and operation not in {IntentOperation.CONFIRM_MEMORY, IntentOperation.DELETE_MEMORY}):
        if data.pop("memory", None) is not None or downgraded:
            if operation in {IntentOperation.ADD_CONSTRAINT, IntentOperation.REMOVE_CONSTRAINT}:
                data["requires_confirmation"] = False

    # 2b) 长期偏好只提案：漏掉这个标志，投影出的 PREFERENCE_UPDATE 会被当成
    #     "可直接生效的本轮约束"，与 D5「「以后」触发待确认」的判据相反。
    if any(item.get("scope") == Scope.LONG_TERM.value for item in constraints):
        if not data.get("requires_confirmation"):
            data["requires_confirmation"] = True
            notes.append("长期偏好 -> requires_confirmation=True（只提案）")
        # D5 修复：长期偏好必须同时产出 `memory` 提案。后端建候选、按"规范化偏好键值"
        # 去重都靠它；只给 constraints 的话 value 无处可取（params 常为空），
        # 去重键退化成"只有 key"，同一偏好在两个方案下分不开。
        long_term = [item for item in constraints if item.get("scope") == Scope.LONG_TERM.value]
        if data.get("memory") is None and len(long_term) == 1:
            try:
                proposal_key = ConstraintKey(long_term[0]["key"])
            except (KeyError, ValueError):
                proposal_key = None
            proposal = (memory_proposal_for(proposal_key, long_term[0].get("params"),
                                            source_text=text) if proposal_key else None)
            if proposal is not None:
                data["memory"] = proposal.model_dump(mode="json", exclude_none=True)
                notes.append(f"长期偏好 -> memory 提案 {proposal_content(proposal)}")
            else:
                notes.append("长期偏好无规范值，不产提案（留给澄清或后端判定）")
        elif len(long_term) > 1:
            # 一条提案只能承载一件事：多键同时出现时不做合并，留给澄清
            notes.append(f"长期偏好含 {len(long_term)} 个键，不合并为单条提案")

    # 2c) 换专业：长期偏好归记忆层（后端按 student 保留），**不随本次切换产生删除**；
    #     "以前修的课还算吗"是提问，不是学业事实声明，不得转成 scope=fact 的约束。
    if operation is IntentOperation.SWITCH_CURRICULUM:
        dropped: list[str] = []
        for item in constraints:
            dropped.append(f"{item.get('key')}:{item.get('scope')}")
        if dropped:
            constraints = []
            data["constraints"] = []
            data["requires_confirmation"] = False
            notes.append("换专业：丢弃随行约束 " + ", ".join(dropped))
        if data.get("memory") is not None:
            data.pop("memory")
            notes.append("换专业：不产生记忆删除提案")
        if asks_about_old_facts(text):
            notes.append("旧方案已修课程只作提问，不迁移为认证事实")

    # 3) 课程指代：显式代码优先；否则按上下文唯一性判定
    if mentions_course_anaphor(text) or data.get("course_references"):
        resolved = resolve_course_references(text, context)
        if resolved:
            data["course_references"] = [item.model_dump(exclude_none=True) for item in resolved]
            notes.append(f"指代消解：{[item.resolution for item in resolved]}")

    # 3b) 学业事实自报：只陈述，不落库（组员3 D5 反馈第 3 条）。
    #     "我高数挂了" → 先定位课程 → 产 FAILED / USER_DECLARED 候选；课程不明确就澄清。
    fact_status = fact_status_of(text)
    # CLARIFY 不在此排除：样例表把"我 DS201 挂了"登记成待澄清，正是要在这里被改写。
    if fact_status is not None and operation not in (
            IntentOperation.SWITCH_CURRICULUM,
            IntentOperation.CONFIRM_MEMORY, IntentOperation.DELETE_MEMORY):
        # 模型常把它写成 scope=fact 的约束。事实不是本轮规划条件，先摘掉；
        # 若句子里还带着别的约束（"挂了顺便重排"），保留原操作，只附加事实候选。
        kept = [item for item in constraints if item.get("scope") != Scope.FACT.value]
        if len(kept) != len(constraints):
            constraints = kept
            data["constraints"] = constraints
            notes.append("学业事实：移除 scope=fact 的约束（事实不作规划条件）")

        refs = resolve_course_references(text, context)
        located = [ref for ref in refs if ref.resolution == "resolved"]
        data["fact_claims"] = [
            {"course": ref.model_dump(mode="json", exclude_none=True),
             "status": fact_status, "source_type": "USER_DECLARED",
             "scope": Scope.FACT.value, "source_text": text}
            for ref in located
        ]
        notes.append(f"学业事实：{fact_status}/USER_DECLARED × {len(located)}")

        if not constraints:
            # 纯陈述：既不是改约束，也不是查询。课程没定位就问清；定位到了则如实说明
            # "链路未接"——不能假装已写进档案。
            if not located:
                surface = refs[0].surface if refs else text
                data["course_references"] = [
                    {"surface": surface, "resolution": "unresolved", "candidates": []}
                ]
                return ResolutionResult(_clarify(
                    data, ClarifyReason.AMBIGUOUS_COURSE_REFERENCE,
                    "你指的是哪一门课？给我课程名或课程代码，我再按这门课的实际情况记录。",
                    ["course_code"],
                ), notes + ["学业事实：课程未定位，转澄清"])
            return ResolutionResult(_clarify(
                data, ClarifyReason.FACT_CHANNEL_PENDING,
                f"我记下了 {', '.join(ref.surface for ref in located)} 的状态，"
                "但学业事实暂时还写不进你的档案（这条落库链路尚未接入）；"
                "等成绩以教务记录为准入档后，我再按官方结果处理学分与重修。",
                [],
            ), notes + ["学业事实：已定位，通道未接，如实澄清"])
        notes.append("学业事实与其它约束并存：保留原操作，事实候选并行携带（投影记 loss）")

    # 4) 撤销 / 确认：必须拿到精确版本，拿不到就澄清（C13）
    if operation in (IntentOperation.ROLLBACK_PLAN, IntentOperation.CONFIRM_PLAN):
        if data.get("plan_version") is None:
            plan = None
            version = None
            if context is not None:
                if operation is IntentOperation.ROLLBACK_PLAN:
                    plan = context.previous_plan
                    version = context.effective_previous_version
                else:
                    plan = context.current_plan
                    version = context.effective_current_version
            if version is not None:
                data["plan_version"] = version
                if plan is not None:
                    # C13：RC4 的 BusinessAction 需要精确 target_id 与完整方案键
                    data["plan_id"] = plan.plan_id
                    data["curriculum"] = plan.curriculum.model_dump()
                notes.append(f"{operation.value} 目标版本 <- 上下文 v{version}")
            else:
                return ResolutionResult(_clarify(
                    data, ClarifyReason.MISSING_FIELD,
                    "这条操作需要指定方案版本，当前会话里没有可用的版本号。",
                    ["plan_version"],
                ), notes + ["缺版本号，转澄清"])

    # 5) "改回去"但原操作不是回滚：纠正方向（模型常把撤销判成新建/改约束）
    #    D07：「撤销学分限制」里的"撤销"撤的是**本轮学分条件**，不是把课表退回上一版。
    #    之前无差别命中 `撤销` 会被改写成 ROLLBACK_PLAN，再去要版本号——用户只是想改条件。
    if (has_rollback_marker(text) and not mentions_credit_limit(text)
            and operation not in (
                IntentOperation.ROLLBACK_PLAN, IntentOperation.CONFIRM_PLAN)):
        plan = context.previous_plan if context else None
        version = context.effective_previous_version if context else None
        if version is None:
            return ResolutionResult(_clarify(
                data, ClarifyReason.MISSING_FIELD,
                "要撤回到哪个版本？当前会话没有记录上一版方案。",
                ["plan_version"],
            ), notes + ["撤销缺目标版本"])
        data["operation"] = IntentOperation.ROLLBACK_PLAN.value
        data["plan_version"] = version
        if plan is not None:
            data["plan_id"] = plan.plan_id
            data["curriculum"] = plan.curriculum.model_dump()
        data.pop("constraints", None)
        notes.append(f"撤销纠正：{operation.value} -> ROLLBACK_PLAN v{version}")

    # 6) 记忆确认/删除：目标必须落在**后端本轮下发的合法集合**里，AI 不造 ID、不挑候选。
    #    D07：先前"模型给了 ID 就信任"是漏洞——模型拿不到 ID 时会自己拼一个
    #    （`preferred_course_groups_long_term_2025_080910T`），放行后后端查不到 → 403。
    #    现在的口径：确认只认 pending，删除只认 confirmed（与 `action_targets(status=)` 一致）；
    #    多个合法目标而用户没点名 → 澄清，不擅自选取。
    if operation in (IntentOperation.CONFIRM_MEMORY, IntentOperation.DELETE_MEMORY):
        action = "confirm" if operation is IntentOperation.CONFIRM_MEMORY else "delete"
        legal = context.memory_candidates(action) if context is not None else []
        legal_ids = {item.memory_id for item in legal}
        pool = context.memory_pool() if context is not None else []
        target = data.get("memory") or {}
        claimed = data.get("memory_id")

        # 6a) 自报 ID 必须属于合法目标集合，否则当作"没指认"——不能交给后端兜底。
        if enforce_legal_ids and claimed is not None and claimed not in legal_ids:
            data.pop("memory_id", None)
            known = next((item for item in pool if item.memory_id == claimed), None)
            note = (f"拒绝非合法目标 ID：{claimed}"
                    + (f"（该条 status={known.status}，不能用于{action}）" if known else "（后端未下发）"))
            return ResolutionResult(_clarify(
                data, ClarifyReason.TARGET_CONFIRMATION_REQUIRED,
                _memory_question(action, legal, pool, text),
                ["memory_id"],
            ), notes + [note])

        # 6a-2) 合法目标不止一条时，只认**用户原句**的点名。
        #       实测：提示词里列出两条候选后，模型会自己挑第一条填进 memory_id——
        #       那不是用户指认，接受它等于让模型替用户选（组员3 明确禁止）。
        if len(legal) > 1:
            named = _pick_memory_target(text, None, legal)
            if named is None or (claimed is not None and named.memory_id != claimed):
                return ResolutionResult(_clarify(
                    data, ClarifyReason.TARGET_CONFIRMATION_REQUIRED,
                    _memory_question(action, legal, pool, text),
                    ["memory_id"],
                ), notes + [f"多条合法目标且用户未点名（claimed={claimed}）"])

        if claimed is None:
            chosen = _pick_memory_target(
                text, None if len(legal) > 1 else target.get("key"), legal)
            if chosen is None:
                # 候选不止一条而用户没点名 → 必须澄清；一条都没有才是"没得选"。
                reason = (ClarifyReason.TARGET_CONFIRMATION_REQUIRED if legal or pool
                          else ClarifyReason.MISSING_FIELD)
                pending = context.pending_clarification if context else None
                question = _memory_question(action, legal, pool, text)
                if (pending is not None and pending.field in ("memory_id", "memory")
                        and not legal):
                    question = pending.question
                return ResolutionResult(_clarify(
                    data, reason, question, ["memory_id"],
                ), notes + [f"记忆目标未指认：{action} 合法候选 {len(legal)} 条 / 下发 {len(pool)} 条"])
            data["memory_id"] = chosen.memory_id
            notes.append(f"记忆目标 <- 上下文候选 {chosen.memory_id}"
                         f"（key={chosen.key}, source={chosen.source}, status={chosen.status}）")
            claimed = chosen.memory_id

        # 6b) 条目内容以候选为准：模型常只给 ID，或把 key 写错。指认成立后按候选补齐，
        #     不猜——"删掉那条周五偏好"不能删掉待确认的早八。
        exact = next((item for item in legal if item.memory_id == claimed), None)
        if exact is not None:
            if target.get("key") and target["key"] != exact.key:
                return ResolutionResult(_clarify(
                    data, ClarifyReason.TARGET_CONFIRMATION_REQUIRED,
                    "你指的这条和目标 ID 对不上，请确认要操作哪一条。",
                    ["memory_id"],
                ), notes + [f"ID 与条目不一致：{claimed} ≠ {target['key']}"])
            data["memory"] = {
                "key": exact.key, "value": exact.value,
                "scope": exact.scope.value, "confirm_required": True,
                "source_text": text,
            }
            notes.append("记忆条目 <- 上下文候选（key/value 以候选为准）")
            if exact.source == "mock":
                notes.append("提醒：该候选 source=mock，按后端约束不可跨会话生效")

    # 7) 课程查询但没有任何课程线索：问清，不猜
    if operation is IntentOperation.COURSE_QUERY and not data.get("course_references"):
        return ResolutionResult(_clarify(
            data, ClarifyReason.AMBIGUOUS_COURSE_REFERENCE,
            "要查哪一门课的先修或学分？请给出课程名或课程代码。",
            ["course_references"],
        ), notes + ["课程查询缺指代"])

    return ResolutionResult(data, notes)


__all__ = [
    "COURSE_ANAPHORS",
    "LONG_TERM_MARKERS",
    "PLAN_ANAPHORS",
    "ROLLBACK_MARKERS",
    "ResolutionResult",
    "TURN_MARKERS",
    "apply",
    "context_course_codes",
    "has_correction_marker",
    "has_dismissal_marker",
    "has_rollback_marker",
    "memory_label",
    "mentions_course_anaphor",
    "mentions_credit_limit",
    "mentions_plan_anaphor",
    "named_active_keys",
    "resolve_course_references",
    "revise_constraints",
    "scope_from_text",
    "weekday_in",
]

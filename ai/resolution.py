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
from .turn_context import TurnContext

# ---------------------------------------------------------------- 词表（单一来源）

DISMISSAL_MARKERS = ("不要了", "不想要了", "取消", "撤掉", "去掉", "删掉", "别再")
CORRECTION_MARKERS = ("不是", "改成", "换成", "不对", "改为", "应该是")
LONG_TERM_MARKERS = ("以后", "今后", "一直", "每次", "默认", "长期", "从现在起", "往后")
TURN_MARKERS = ("这次", "本次", "暂时", "这学期", "这轮", "先", "当前")
COURSE_ANAPHORS = ("这门课", "那门课", "刚才那门", "刚说的课", "这门", "那门", "它")
PLAN_ANAPHORS = ("刚才的方案", "刚才那个方案", "上一个方案", "之前的方案", "原方案", "原来的方案")
ROLLBACK_MARKERS = ("改回去", "回退", "撤回", "撤销", "还原", "还是按原来的")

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
    """长期标记优先于本轮标记；都没有则用默认值（本轮）。"""
    if any(marker in text for marker in LONG_TERM_MARKERS):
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


# ---------------------------------------------------------------- 指代消解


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
    for name in ("plan_version", "plan_id", "goal", "constraints", "memory", "memory_id"):
        data.pop(name, None)
    return data


def apply(payload: dict[str, Any], text: str,
          context: TurnContext | None) -> ResolutionResult:
    """在已解析出的结构上做上下文相关消解，返回可校验的 payload。"""
    notes: list[str] = []
    data = dict(payload)
    operation = IntentOperation(data["operation"])
    constraints = [dict(item) for item in data.get("constraints", [])]

    # 1) 否定/纠正：先于作用域判断，避免被改写后的约束再推一次 scope
    revised = revise_constraints(text, context, constraints) if constraints else None
    if revised is not None:
        constraints = [dict(item) for item in revised]
        notes.append("修订：" + ", ".join(f"{i['key']}:{i['action']}" for i in constraints))

    # 2) 作用域：只在调用方没显式给 scope 时按措辞判定
    for item in constraints:
        if "scope" in item:
            continue
        item["scope"] = scope_from_text(text).value
        notes.append(f"scope {item['key']} <- {item['scope']}（措辞推断）")
    if constraints:
        data["constraints"] = constraints

    # 3) 课程指代：显式代码优先；否则按上下文唯一性判定
    if mentions_course_anaphor(text) or data.get("course_references"):
        resolved = resolve_course_references(text, context)
        if resolved:
            data["course_references"] = [item.model_dump(exclude_none=True) for item in resolved]
            notes.append(f"指代消解：{[item.resolution for item in resolved]}")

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
    if has_rollback_marker(text) and operation not in (
            IntentOperation.ROLLBACK_PLAN, IntentOperation.CONFIRM_PLAN):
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

    # 6) 记忆确认/删除：必须指定目标记忆
    if operation in (IntentOperation.CONFIRM_MEMORY, IntentOperation.DELETE_MEMORY) \
            and data.get("memory") is None:
        pending = context.pending_clarification if context else None
        question = ("要确认哪一条长期偏好？" if operation is IntentOperation.CONFIRM_MEMORY
                    else "要删除哪一条长期偏好？")
        if pending is not None and pending.field in ("memory_id", "memory"):
            question = pending.question
        return ResolutionResult(_clarify(
            data, ClarifyReason.MISSING_FIELD, question, ["memory"],
        ), notes + ["缺目标记忆，转澄清"])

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
    "mentions_course_anaphor",
    "mentions_plan_anaphor",
    "named_active_keys",
    "resolve_course_references",
    "revise_constraints",
    "scope_from_text",
    "weekday_in",
]

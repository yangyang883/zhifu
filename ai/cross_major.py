"""跨专业 / 跨届课程代码禁令（组员1 · D2）。

单一规则来源：本模块的 `CROSS_MAJOR_POLICY` 同时被意图 Prompt 与校验器引用，
避免出现「提示词写一套、代码查另一套」——那正是项目书第十三节要防的幻觉来源。

规则的可执行部分只有一句：**AI 输出的任何课程代码，都必须能被当前培养方案的白名单解释；
白名单为空时，一个代码都不许出现。**

为什么白名单为空也要拦：D2 阶段组员2 的真实培养方案尚未入库，此时任何 `course_code`
都只可能来自模型记忆，属于幻觉。宁可标 `unresolved` 交给下游检索，也不能先写一个看起来
像真的代码（如 `ECON101`）让 RuleEngine 去核。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from ai.intent_schema import ConstraintKey, IntentResult

#: 提示词与校验器共用的唯一规则文本。修改此处即同时改变 Prompt 指纹与校验依据。
CROSS_MAJOR_POLICY = (
    "用户的培养方案由（年级 cohort、专业 major_code、培养方向 program_track）唯一确定。"
    "你只能引用该方案内的课程代码。"
    "不得输出、补全、猜测或记忆任何属于其他专业、其他年级、其他培养方向方案的课程代码，"
    "包括被称作「等价课程」「替代课程」「同名课程」的代码。"
    "课程能否计入学分、能否替代本方案课程，一律由教务认定，你不得判定。"
    "遇到跨专业或跨届课程时，只能保留用户原话中的课程名并标记 unresolved，"
    "不得给出代码、不得给出学分、不得给出是否可替代的结论。"
)

#: 承载课程代码的两类位置：结构化课程引用、约束参数。
COURSE_PARAM_KEYS = frozenset({"course_code", "course_codes"})

_VIOLATION_TEXT = {
    "code_without_resolution": "给出了课程代码但未标记 resolved（未解析却给码等同幻觉）",
    "no_allowlist": "当前方案白名单为空，任何课程代码都不可接受（D2 未接入真实培养方案）",
    "code_not_in_allowed": "课程代码不在当前培养方案白名单内（跨专业/跨届代码）",
    "code_wrong_type": "课程代码必须是字符串",
}


@dataclass(frozen=True)
class ForeignCode:
    """一处违规的课程代码，含定位信息，便于直接回给调用方与测试断言。"""

    where: str
    surface: str
    course_code: object
    reason: str

    def __str__(self) -> str:  # pragma: no cover
        return f"{self.where} -> {self.course_code!r}（{_VIOLATION_TEXT[self.reason]}）"


def _check_code(
    where: str,
    surface: str,
    code: object,
    resolution: str | None,
    allowed: frozenset[str],
    out: list[ForeignCode],
) -> None:
    if code is None:
        return
    if not isinstance(code, str) or not code.strip():
        out.append(ForeignCode(where, surface, code, "code_wrong_type"))
        return
    if resolution is not None and resolution != "resolved":
        out.append(ForeignCode(where, surface, code, "code_without_resolution"))
        return
    if not allowed:
        out.append(ForeignCode(where, surface, code, "no_allowlist"))
        return
    if code not in allowed:
        out.append(ForeignCode(where, surface, code, "code_not_in_allowed"))


def foreign_course_codes(
    result: IntentResult,
    allowed_course_codes: Iterable[str] | None = None,
) -> list[ForeignCode]:
    """列出结果中所有无法被当前方案解释的课程代码；空列表表示通过。"""

    allowed = frozenset(code.strip() for code in (allowed_course_codes or ()) if code.strip())
    violations: list[ForeignCode] = []

    for index, ref in enumerate(result.course_references):
        _check_code(
            f"course_references[{index}]",
            ref.surface,
            ref.course_code,
            ref.resolution,
            allowed,
            violations,
        )

    for index, delta in enumerate(result.constraints):
        if delta.key not in (ConstraintKey.INCLUDE_COURSE, ConstraintKey.EXCLUDE_COURSE):
            continue
        for key in COURSE_PARAM_KEYS:
            value = delta.params.get(key)
            if value is None:
                continue
            # intent-v1 的 ConstraintValue 目前只允许标量，多门课须写成多条约束；
            # 保留列表分支是因为契约 C2 一旦放宽为 JsonValue，这里不必再改。
            codes = value if isinstance(value, (list, tuple)) else [value]
            for offset, code in enumerate(codes):
                where = f"constraints[{index}].params.{key}"
                if isinstance(value, (list, tuple)):
                    where += f"[{offset}]"
                _check_code(where, delta.key.value, code, None, allowed, violations)

    return violations


def assert_no_foreign_course_codes(
    result: IntentResult,
    allowed_course_codes: Iterable[str] | None = None,
) -> None:
    """校验失败即抛 ValueError；message 直接给出违规位置与规则原文，便于定位幻觉。"""

    violations = foreign_course_codes(result, allowed_course_codes)
    if not violations:
        return
    detail = "；".join(str(item) for item in violations)
    raise ValueError(f"跨专业课程代码禁令被违反：{detail}。规则：{CROSS_MAJOR_POLICY}")


__all__ = [
    "COURSE_PARAM_KEYS",
    "CROSS_MAJOR_POLICY",
    "ForeignCode",
    "assert_no_foreign_course_codes",
    "foreign_course_codes",
]

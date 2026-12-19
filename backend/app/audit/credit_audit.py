"""学分审核（CreditAudit）。

输入一份结构化培养方案（ImportBundle 中的单个 curriculum，见
data/curriculum-structured/schema.json）与学生已完成课程，按培养方案中的
学分要求规则逐条判定，输出 RC4 契约 backend.app.contracts.v3.CreditAuditResult。

判定口径：
  - 规则来自培养方案「课程学分要求」表，数值直接取自规则描述，不做推算；
  - 缺少数值、缺少实践学分或存在无法归类的已完成课程时，判定 UNKNOWN，不臆测；
  - 培养方案自身覆盖状态为 PARTIAL/PENDING 时，审核结论不得升为 VERIFIED；
  - 先修规则只在学生已选目标课程时生效，证据不足时判定 UNKNOWN。
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Iterable, Optional

from backend.app.contracts.v3 import CreditAuditResult, CurriculumKey, RuleIssue

RX_CREDIT = re.compile(r"：\s*(\d+(?:\.\d+)?)\s*学分")

CATEGORIES = ("通识课程", "通修课程", "专业课程")


def _key(curriculum: dict) -> CurriculumKey:
    return CurriculumKey(**curriculum["key"])


def _rule_credits(rule: dict) -> Optional[float]:
    m = RX_CREDIT.search(rule.get("description", ""))
    return float(m.group(1)) if m else None


def _rule_kind(rule: dict) -> str:
    d = rule.get("description", "")
    if d.startswith("课程学分要求"):
        return "course"
    if d.startswith("毕业最低总学分"):
        return "total"
    if d.startswith("实践教学学分要求"):
        return "practice"
    for cat in CATEGORIES:
        if d.startswith(cat + "学分要求"):
            return "category:" + cat
    return "other"


def _issue(key, rule_id, status, message, *, code=None, courses=None,
           level=None, source_ref=None, unknown_reason=None) -> RuleIssue:
    return RuleIssue(
        rule_id=rule_id,
        status=status,
        message=message,
        code=code,
        course_codes=courses or [],
        evidence_level=level,
        source_ref=source_ref,
        curriculum=key if level is not None else None,
        unknown_reason=unknown_reason,
    )


def audit_credit(
    curriculum: dict,
    completed_courses: Iterable[str],
    *,
    practice_credits: Optional[float] = None,
    external_credits: float = 0.0,
    category_credits: Optional[dict] = None,
    audited_at: Optional[datetime] = None,
    simulated: bool = False,
) -> CreditAuditResult:
    """审核一名学生是否满足某培养方案的学分要求。

    参数：
      curriculum: curriculum_target.json 中单个 curriculum 对象
      completed_courses: 已完成课程代码列表（仅培养方案课程目录内的代码）
      practice_credits: 已完成的实践教学学分；缺省则实践与总学分规则判 UNKNOWN
      external_credits: 培养方案课程目录之外、已核验的学分（如通识通修课程）
      category_credits: 外部核验的分类学分，如 {"通识课程": 14}；缺省则按课程目录统计
      audited_at: 审核时间；缺省取当前 UTC 时间
      simulated: 是否为模拟/演练数据；为 True 时结论不升为 VERIFIED
    """
    key = _key(curriculum)
    courses = {c["code"]: c for c in curriculum.get("courses", [])}
    completed = list(dict.fromkeys(completed_courses))
    known = [c for c in completed if c in courses]
    unknown = [c for c in completed if c not in courses]

    issues: list[RuleIssue] = []
    evidence_refs: set[str] = set()

    if unknown:
        issues.append(_issue(
            key, "audit-completed-courses", "UNKNOWN",
            f"以下已完成课程不在该培养方案课程目录中，未计入学分：{'、'.join(unknown[:10])}",
            code="UNKNOWN_COURSE", courses=unknown, level="UNKNOWN",
            unknown_reason="存在未映射课程，学分合计不可信",
        ))

    base_credits = sum(float(courses[c].get("credits") or 0) for c in known)
    total_credits = base_credits + float(external_credits or 0)

    def cat_sum(cat: str) -> float:
        return sum(float(courses[c].get("credits") or 0)
                   for c in known if courses[c].get("category") == cat)

    for rule in curriculum.get("rules", []):
        kind = _rule_kind(rule)
        target = _rule_credits(rule)
        rid = rule.get("rule_id", f"rule-{kind}")
        ref = (rule.get("evidence") or {}).get("file")
        if ref:
            evidence_refs.add(ref)

        if target is None:
            issues.append(_issue(
                key, rid, "UNKNOWN", f"规则缺少可解析的学分数值：{rule.get('description', '')}",
                level="UNKNOWN", unknown_reason="规则数值缺失",
            ))
            continue

        if kind == "course":
            ok = total_credits + 1e-9 >= target
            issues.append(_issue(
                key, rid, "PASS" if ok else "FAIL",
                f"已获课程学分 {total_credits:g}，要求 {target:g}"
                + ("" if ok else f"，尚差 {target - total_credits:g}"),
                courses=known, level="SOURCE_BACKED", source_ref=ref,
            ))
        elif kind == "practice":
            if practice_credits is None:
                issues.append(_issue(
                    key, rid, "UNKNOWN", "未提供实践教学学分，无法核对实践学分要求",
                    level="UNKNOWN", unknown_reason="缺少实践教学学分",
                ))
            else:
                ok = float(practice_credits) + 1e-9 >= target
                issues.append(_issue(
                    key, rid, "PASS" if ok else "FAIL",
                    f"已获实践教学学分 {float(practice_credits):g}，要求 {target:g}"
                    + ("" if ok else f"，尚差 {target - float(practice_credits):g}"),
                    level="SOURCE_BACKED", source_ref=ref,
                ))
        elif kind == "total":
            if practice_credits is None or unknown:
                issues.append(_issue(
                    key, rid, "UNKNOWN",
                    "毕业最低总学分需要课程学分、实践教学学分且无未映射课程才能核对",
                    level="UNKNOWN",
                    unknown_reason="实践学分缺失或存在未映射课程",
                ))
            else:
                total = total_credits + float(practice_credits)
                ok = total + 1e-9 >= target
                issues.append(_issue(
                    key, rid, "PASS" if ok else "FAIL",
                    f"课程学分+实践学分合计 {total:g}，毕业最低要求 {target:g}"
                    + ("" if ok else f"，尚差 {target - total:g}"),
                    level="SOURCE_BACKED", source_ref=ref,
                ))
        elif kind.startswith("category:"):
            cat = kind.split(":", 1)[1]
            if category_credits and cat in category_credits:
                got = float(category_credits[cat])
                ok = got + 1e-9 >= target
                issues.append(_issue(
                    key, rid, "PASS" if ok else "FAIL",
                    f"{cat}已获 {got:g} 学分（外部核验），要求 {target:g}"
                    + ("" if ok else f"，尚差 {target - got:g}"),
                    level="SOURCE_BACKED", source_ref=ref,
                ))
            elif (
                sum(float(x.get("credits") or 0) for x in courses.values()
                    if x.get("category") == cat) + 1e-9 >= target
            ):
                # 目录中该类课程学分已足够：学生未修也应按实判 FAIL，
                # 不能因「没修过任何一门」就误报目录不完整（UNKNOWN）。
                got = cat_sum(cat)
                ok = got + 1e-9 >= target
                cat_courses = [c for c in known if courses[c].get("category") == cat]
                issues.append(_issue(
                    key, rid, "PASS" if ok else "FAIL",
                    f"{cat}已获 {got:g} 学分，要求 {target:g}"
                    + ("" if ok else f"，尚差 {target - got:g}"),
                    courses=cat_courses, level="SOURCE_BACKED", source_ref=ref,
                ))
            else:
                issues.append(_issue(
                    key, rid, "UNKNOWN",
                    f"培养方案课程目录中「{cat}」课程学分合计不足 {target:g}，课程目录可能未完整列出该类别，需提供外部核验的分类学分",
                    level="UNKNOWN", unknown_reason=f"{cat}课程目录不完整",
                ))
        else:
            issues.append(_issue(
                key, rid, "UNKNOWN", f"未识别的规则类型：{rule.get('description', '')}",
                level="UNKNOWN", unknown_reason="规则类型未识别",
            ))

    issues.extend(_audit_prereq(curriculum, key, completed, evidence_refs))

    if not issues:
        coverage = "PENDING"
        unknown_reason = "该培养方案没有可审核的规则"
    elif any(i.status == "UNKNOWN" for i in issues):
        coverage = "PARTIAL"
        unknown_reason = next(i.unknown_reason or i.message for i in issues if i.status == "UNKNOWN")
    elif curriculum.get("coverage") != "VERIFIED":
        coverage = "PARTIAL"
        unknown_reason = f"培养方案覆盖状态为 {curriculum.get('coverage', 'PENDING')}，审核结论不升为 VERIFIED"
    elif simulated:
        coverage = "PARTIAL"
        unknown_reason = "模拟数据"
    else:
        coverage = "VERIFIED"
        unknown_reason = None

    return CreditAuditResult(
        curriculum=key,
        rule_issues=issues,
        coverage=coverage,
        unknown_reason=unknown_reason,
        evidence_refs=sorted(evidence_refs),
        audited_at=audited_at or datetime.now(timezone.utc),
        simulated=simulated,
    )


def _audit_prereq(curriculum: dict, key: CurriculumKey, completed: list[str],
                  evidence_refs: set[str]) -> list[RuleIssue]:
    issues = []
    done = set(completed)
    for p in curriculum.get("prerequisites", []):
        rid = p.get("rule_id") or "prereq-unknown"
        # ImportBundle.Prerequisite 用 course_code + required_courses[str]；
        # 兼容早期 {target_course:{code}, required_courses:[{code}]} 形态。
        target = p.get("course_code") or (p.get("target_course") or {}).get("code")
        required = [
            c if isinstance(c, str) else (c or {}).get("code")
            for c in p.get("required_courses") or []
        ]
        required = [c for c in required if c]
        state = p.get("evidence_state") or p.get("verification_status") or "PENDING"
        ref = (p.get("evidence") or {}).get("file")
        if ref:
            evidence_refs.add(ref)
        if p.get("curriculum") is not None and CurriculumKey.model_validate(p["curriculum"]) != key:
            raise ValueError("Prerequisite belongs to a different curriculum")
        if not target:
            # 结构不完整时显式报 UNKNOWN，禁止静默跳过（否则先修语义被绕过）
            issues.append(_issue(
                key, rid, "UNKNOWN", "先修规则缺少目标课程代码，无法判定",
                level="UNKNOWN", unknown_reason="先修规则结构不完整",
            ))
            continue
        if target not in done:
            continue
        missing = [c for c in required if c not in done]
        if not required:
            # 空数组 + VERIFIED = 明确无先修（EXPLICIT_NONE），应判 PASS；
            # 证据未核验的「空」才按 UNKNOWN 处理，不冒充无先修。
            if state == "VERIFIED":
                issues.append(_issue(
                    key, rid, "PASS", f"{target} 已核实无先修要求",
                    level="SOURCE_BACKED", source_ref=ref,
                ))
            else:
                issues.append(_issue(
                    key, rid, "UNKNOWN", f"{target} 的先修规则没有可核验的课程列表",
                    level="UNKNOWN", unknown_reason="先修课程为空",
                ))
        elif state != "VERIFIED":
            issues.append(_issue(
                key, rid, "UNKNOWN",
                f"{target} 的先修证据状态为 {state}，无法确认",
                level="UNKNOWN", unknown_reason="先修证据未核验",
            ))
        elif missing:
            issues.append(_issue(
                key, rid, "FAIL",
                f"已选 {target} 但缺少先修课程：{'、'.join(missing)}",
                code="PREREQ_MISSING", courses=[target] + missing,
                level="SOURCE_BACKED", source_ref=ref,
            ))
        else:
            issues.append(_issue(
                key, rid, "PASS", f"{target} 的先修课程均已修读",
                level="SOURCE_BACKED", source_ref=ref,
            ))
    return issues

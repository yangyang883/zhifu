"""PathPilot 可解释规划（组员1 · D6）。

任务清单 D6 组员1 原话：

    根据 RuleIssue、EvidenceRef 和真实 PlanCandidate 生成文字解释；禁止杜撰课程代码/学分；
    V3 补充：解释文本绑定 curriculum_id、版本、实际 RuleIssue，禁止跨学年推断通用规定。
    验收：模型解释字段与工具结果一致；未知显示待核实；引用均匹配当前 cohort 与方案。

职责边界
========
本模块只做**呈现**：把规划模块已经算完的结果（`PlanningResultPayload`）翻译成可读文字。
不求解、不重新判定 PASS/FAIL、不补算学分、不改任何公共契约。因此它不 import
`planning` 的任何模块；`explain_plan()` 需要 `PlanResult` 时在函数内延迟导入
`planning.adapter` 做一次契约转换，保证模块级依赖仍只有 `backend.app.contracts.v3`。

三条硬约束（正是验收判据）
==========================
1. **接地（grounding）**：解释里出现的课程代码、学分、规则编号、候选编号、证据引用，
   必须全部来自输入的工具结果。生成端只做受控模板填空；`verify_grounding()` 做独立
   复核，发现集外项即判违规——不是"提示模型别写"，而是"写错就报错"。
2. **未知不冒充已知**：任何 `status="UNKNOWN"` 的 RuleIssue 都要进 `unknown_items`，
   文本必须写"待核实"，不得出现"全部通过/完全满足"一类断言。
3. **归属唯一**：解释绑定当前 `curriculum_id`、cohort、专业方向与 `plan_version`；
   引用另一套培养方案的 RuleIssue 一律拒绝（`E-CROSS-CURRICULUM`），
   "各年级/历年/通用规定"这类跨学年外推措辞同样拒绝（`E-EXPLAIN-CROSS-COHORT`）。

为什么不直接让模型自由生成
==========================
D6 的失败模式不是"文字不好看"，而是"编了不存在的课程代码和学分"。受控模板能保证
100% 接地；模型只在有明确收益时才介入，且必须过同一套闸门（`verify_grounding`）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.app.contracts.v3 import (
    CreditAuditResult,
    CurriculumKey,
    PlanCandidatePayload,
    PlanVersion,
    PlanningResultPayload,
    RuleIssue,
)

from . import errors

__all__ = [
    "ExplanationSection",
    "GroundedExplanation",
    "explain_plan",
    "explain_planning",
    "render_text",
    "verify_grounding",
    "assert_grounded",
]

# --------------------------------------------------------------------------
# 常量：状态文案、禁用措辞、代码/学分提取
# --------------------------------------------------------------------------

_STATUS_TEXT: dict[str, str] = {
    "OK": "已生成可比较的候选方案",
    "INSUFFICIENT_CANDIDATES": "候选不足，只能给出有限方案",
    "UNSAT": "在现有硬性条件下无解",
    "UNKNOWN": "数据不足，暂无法判定",
    "INVALID": "规划输入未通过校验",
}

#: 跨学年/跨届外推措辞。计划里禁止把某一届的规则说成普遍适用的规定。
CROSS_COHORT_PHRASES: tuple[str, ...] = (
    "所有年级",
    "各年级",
    "任何年级",
    "不分年级",
    "历年",
    "往年",
    "每年都",
    "每届都",
    "各届",
    "通用规定",
    "普遍适用",
    "一律适用",
)

#: 存在 UNKNOWN 时不允许出现的断言式结论。
UNKNOWN_FORBIDDEN_CLAIMS: tuple[str, ...] = (
    "全部通过",
    "完全满足",
    "无任何风险",
    "已全部核实",
    "通过全部检查",
)

#: 只能出现在"待核实"语境里的状态词，用于校验未知项是否被正确表述。
UNKNOWN_MARKER = "待核实"
SIMULATION_MARKER = "模拟"

#: 课程代码：2-6 位字母 + 可选方向后缀 + 3-4 位数字（如 SIM-CS101、ECON201）。
_COURSE_CODE_RE = re.compile(r"(?<![A-Za-z0-9-])([A-Z]{2,6}(?:-[A-Z]{2,6})?\d{3,4}[A-Z]?)")
#: 学分数量表述：`18 学分`、`18.5 学分`。
_CREDIT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*学分")


def _credit_text(value: float) -> str:
    return f"{value:g}"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExplanationSection(_Strict):
    """解释的一段。`kind` 决定前端放在哪张卡片，引用字段是接地校验的抓手。"""

    kind: Literal["SUMMARY", "CANDIDATE", "RULE", "UNKNOWN", "INFEASIBILITY", "RELAXATION", "AUDIT", "SCENARIO"]
    title: str
    text: str
    rule_ids: list[str] = Field(default_factory=list)
    candidate_ids: list[str] = Field(default_factory=list)
    course_codes: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)


class GroundedExplanation(_Strict):
    """结构化解释结果。

    任何一个 `cited_*` 字段都必须是输入工具结果的子集；`text` 是给前端直接展示的整段文字。
    """

    # ---- 归属（绑定当前 cohort 与方案，禁止跨方案复用） ----
    curriculum_id: str
    cohort: int
    major_code: str
    program_track: str
    curriculum_version: str
    plan_version: int | None = None
    plan_version_status: Literal["draft", "confirmed", "superseded", "simulation"] | None = None

    # ---- 与工具结果同源的状态 ----
    planning_status: Literal["OK", "INSUFFICIENT_CANDIDATES", "UNSAT", "UNKNOWN", "INVALID"]
    is_simulated: bool
    headline: str
    sections: list[ExplanationSection] = Field(default_factory=list)
    unknown_items: list[str] = Field(default_factory=list)

    # ---- 引用清单（接地校验的可机读部分） ----
    cited_rule_ids: list[str] = Field(default_factory=list)
    cited_candidate_ids: list[str] = Field(default_factory=list)
    cited_course_codes: list[str] = Field(default_factory=list)
    cited_credits: list[float] = Field(default_factory=list)
    cited_evidence_refs: list[str] = Field(default_factory=list)

    text: str = ""


# --------------------------------------------------------------------------
# 输入归一：只保留解释需要的字段，避免把整个求解器搬进 AI 层
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class _Scope:
    curriculum: CurriculumKey
    plan_version: int | None
    plan_version_status: str | None


def _scope_of(payload: PlanningResultPayload) -> _Scope:
    version = payload.plan_version
    return _Scope(
        curriculum=payload.curriculum,
        plan_version=version.version if version is not None else None,
        plan_version_status=version.status if version is not None else None,
    )


def _all_issues(payload: PlanningResultPayload) -> list[RuleIssue]:
    issues = list(payload.errors)
    for candidate in payload.plan_candidates:
        issues.extend(candidate.hard_issues)
    return issues


def _issue_curriculum_ids(issue: RuleIssue) -> list[str]:
    return [issue.curriculum.curriculum_id] if issue.curriculum is not None else []


# --------------------------------------------------------------------------
# 归属与前置校验
# --------------------------------------------------------------------------


def _check_scope(payload: PlanningResultPayload, audit: CreditAuditResult | None) -> None:
    """解释只能引用本方案的工具结果；跨方案、跨学生一律拒绝。"""
    target = payload.curriculum

    if payload.plan_version is not None:
        version = payload.plan_version
        if version.curriculum != target:
            raise errors.AIError(
                errors.CROSS_CURRICULUM,
                "方案版本与规划结果的培养方案不一致，不能生成解释。",
                {
                    "plan_version_curriculum": version.curriculum.curriculum_id,
                    "result_curriculum": target.curriculum_id,
                },
            )
        if version.student_id != payload.student_id:
            raise errors.AIError(
                errors.SCOPE_VIOLATION,
                "方案版本不属于当前学生，不能生成解释。",
                {"plan_version_student": version.student_id, "result_student": payload.student_id},
            )

    foreign: list[dict[str, str]] = []
    for issue in _all_issues(payload):
        for cid in _issue_curriculum_ids(issue):
            if cid != target.curriculum_id:
                foreign.append({"rule_id": issue.rule_id, "curriculum_id": cid})
    if foreign:
        raise errors.AIError(
            errors.CROSS_CURRICULUM,
            "规划结果里混入了其他培养方案的规则问题，拒绝据此生成解释。",
            {"target_curriculum": target.curriculum_id, "foreign_issues": foreign},
        )

    if audit is not None:
        if audit.curriculum != target:
            raise errors.AIError(
                errors.CROSS_CURRICULUM,
                "学分审计结果属于另一套培养方案，不能并入本次解释。",
                {
                    "audit_curriculum": audit.curriculum.curriculum_id,
                    "result_curriculum": target.curriculum_id,
                },
            )
        if any(issue.curriculum is not None and issue.curriculum != target
               for issue in audit.rule_issues):
            raise errors.AIError(
                errors.CROSS_CURRICULUM,
                "学分审计中存在其他培养方案的规则结果，拒绝生成解释。",
                {"target_curriculum": target.curriculum_id},
            )


# --------------------------------------------------------------------------
# 生成
# --------------------------------------------------------------------------


def _summary_section(payload: PlanningResultPayload, scope: _Scope) -> ExplanationSection:
    curriculum = scope.curriculum
    status_text = _STATUS_TEXT[payload.planning_status]
    scope_text = (
        f"{curriculum.cohort} 级 {curriculum.major_code} / {curriculum.program_track}，"
        f"方案 {curriculum.curriculum_id}（版本 {curriculum.curriculum_version}）"
    )
    parts = [f"{status_text}。当前范围：{scope_text}。"]

    if scope.plan_version is not None:
        parts.append(f"方案版本 v{scope.plan_version}（{scope.plan_version_status}）。")
    else:
        parts.append("尚未生成方案版本。")

    if payload.is_simulated:
        parts.append("本次为模拟结果，未确认，不写入生效方案。")

    if payload.planning_status in ("OK", "INSUFFICIENT_CANDIDATES"):
        parts.append(f"共列出 {len(payload.plan_candidates)} 个候选。")
        if payload.truncated:
            parts.append(f"枚举已截断（已枚举 {payload.enumerated_count} 组），结论不代表全部组合。")
    if payload.infeasibility is not None:
        parts.append("详细原因见无解说明。")
    elif payload.planning_status == "UNKNOWN":
        parts.append(f"缺少判定依据，结论{UNKNOWN_MARKER}。")

    return ExplanationSection(
        kind="SUMMARY",
        title="整体结论",
        text=" ".join(parts),
        candidate_ids=[c.candidate_id for c in payload.plan_candidates],
    )


def _candidate_sections(payload: PlanningResultPayload) -> list[ExplanationSection]:
    sections: list[ExplanationSection] = []
    for candidate in payload.plan_candidates:
        fail_issues = [i for i in candidate.hard_issues if i.status == "FAIL"]
        unknown_issues = [i for i in candidate.hard_issues if i.status == "UNKNOWN"]

        lines = [
            f"候选 {candidate.label}（{candidate.candidate_id}）："
            + ("、".join(candidate.course_codes) if candidate.course_codes else "无课程")
            + f"，合计 {_credit_text(candidate.total_credits)} 学分。"
        ]
        if candidate.valid:
            lines.append("硬性条件未发现违反项。")
        else:
            lines.append(f"存在 {len(fail_issues)} 项不满足的硬性条件。")
        if candidate.has_unknown:
            lines.append(
                f"另有 {candidate.unknown_count} 项{UNKNOWN_MARKER}，"
                "不能视为已经满足要求。"
            )
        if candidate.diff_summary:
            lines.append(f"与基准方案的差异：{candidate.diff_summary}")
        if candidate.unmet_preferences:
            lines.append("未满足的偏好：" + "；".join(candidate.unmet_preferences) + "。")
        if candidate.is_simulated:
            lines.append("该候选来自模拟数据。")

        sections.append(
            ExplanationSection(
                kind="CANDIDATE",
                title=f"候选 {candidate.label}",
                text=" ".join(lines),
                rule_ids=[i.rule_id for i in fail_issues + unknown_issues],
                candidate_ids=[candidate.candidate_id],
                course_codes=list(candidate.course_codes),
                evidence_refs=list(candidate.evidence_refs),
            )
        )
    return sections


def _dedupe(values) -> list[str]:
    """按出现顺序去重。同一 rule_id 可能在多个候选里各出现一次，解释里只写一遍。"""
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            ordered.append(value)
    return ordered


def _rule_section(payload: PlanningResultPayload) -> ExplanationSection | None:
    """实际出现的问题才写，PASS 项不占篇幅；同一规则在多个候选重复时合并。"""
    issues: list[RuleIssue] = []
    seen: set[str] = set()
    for issue in _all_issues(payload):
        if issue.status in ("FAIL", "UNKNOWN") and issue.rule_id not in seen:
            seen.add(issue.rule_id)
            issues.append(issue)
    if not issues:
        return None

    lines: list[str] = []
    for issue in issues:
        label = "不满足" if issue.status == "FAIL" else UNKNOWN_MARKER
        detail = issue.message
        if issue.code:
            detail = f"{detail}（{issue.code}）"
        evidence = issue.source_ref or issue.evidence_level or "未标注来源"
        lines.append(f"{issue.rule_id}：{label}，{detail}；依据 {evidence}。")

    return ExplanationSection(
        kind="RULE",
        title="规则检查明细",
        text=" ".join(lines),
        rule_ids=[i.rule_id for i in issues],
        course_codes=[c for i in issues for c in i.course_codes],
        evidence_refs=[i.source_ref for i in issues if i.source_ref],
    )


def _unknown_section(payload: PlanningResultPayload) -> ExplanationSection | None:
    ids = _dedupe(i.rule_id for i in _all_issues(payload) if i.status == "UNKNOWN")
    if not ids:
        return None
    names = "、".join(ids)
    return ExplanationSection(
        kind="UNKNOWN",
        title="待核实项",
        text=(
            f"以下 {len(ids)} 项尚未核实：{names}。"
            f"这些结论{UNKNOWN_MARKER}，本解释不把它们当作已满足，也不作为确认方案的依据。"
        ),
        rule_ids=ids,
    )


def _infeasibility_section(payload: PlanningResultPayload) -> ExplanationSection | None:
    detail = payload.infeasibility
    if detail is None:
        return None
    lines = [detail.summary]
    if detail.failed_check_counts:
        pairs = "、".join(f"{code} {count} 次" for code, count in detail.failed_check_counts.items())
        lines.append(f"冲突分布：{pairs}。")
    if detail.top_conflict_pairs:
        lines.append("主要冲突组合：" + "；".join(detail.top_conflict_pairs) + "。")
    if detail.most_involved_courses:
        lines.append("涉及课程：" + "、".join(detail.most_involved_courses) + "。")
    if detail.truncated:
        lines.append(f"枚举在 {detail.enumerated_count} 组处截断，无解结论以 UNKNOWN 处理。")
    if detail.is_simulated:
        lines.append("该判定基于模拟数据。")
    return ExplanationSection(
        kind="INFEASIBILITY",
        title="无解原因",
        text=" ".join(lines),
        course_codes=list(detail.most_involved_courses),
    )


def _relaxation_section(payload: PlanningResultPayload) -> ExplanationSection | None:
    items = payload.relaxations
    if not items:
        return None
    lines: list[str] = []
    for item in items:
        target = f"（涉及 {'、'.join(item.target_courses)}）" if item.target_courses else ""
        lines.append(
            f"{item.suggestion_id}{target}：{item.description}；"
            f"已重新求解验证，可产生 {item.verified_valid_candidate_count} 个有效候选。"
        )
    return ExplanationSection(
        kind="RELAXATION",
        title="可以选择放宽的条件",
        text=" ".join(lines),
        course_codes=[c for item in items for c in item.target_courses],
    )


def _scenario_section(payload: PlanningResultPayload) -> ExplanationSection | None:
    diff = payload.scenario_diff
    if diff is None:
        return None
    lines = [diff.summary]
    if diff.added_courses:
        lines.append("新增课程：" + "、".join(diff.added_courses) + "。")
    if diff.removed_courses:
        lines.append("移除课程：" + "、".join(diff.removed_courses) + "。")
    lines.append(f"学分变化 {_credit_text(diff.credit_delta)}。")
    if diff.hard_constraint_changes:
        lines.append("硬性条件变化：" + "；".join(diff.hard_constraint_changes) + "。")
    lines.append("情景差异只读，不改变当前生效方案。")
    return ExplanationSection(
        kind="SCENARIO",
        title="情景差异",
        text=" ".join(lines),
        course_codes=list(diff.added_courses) + list(diff.removed_courses),
    )


def _audit_section(audit: CreditAuditResult | None) -> ExplanationSection | None:
    if audit is None:
        return None
    coverage_text = {
        "VERIFIED": "学分审计已核实",
        "PARTIAL": "学分审计部分核实",
        "PENDING": "学分审计待核实",
    }[audit.coverage]
    lines = [f"{coverage_text}，覆盖状态 {audit.coverage}。"]
    if audit.coverage != "VERIFIED":
        reason = audit.unknown_reason or "仍有未核实的规则或数据"
        lines.append(f"原因：{reason}。这些结论{UNKNOWN_MARKER}。")
    if audit.simulated:
        lines.append("审计基于模拟数据。")
    issues = [i for i in audit.rule_issues if i.status in ("FAIL", "UNKNOWN")]
    if issues:
        lines.append(
            "相关规则："
            + "；".join(f"{i.rule_id} {('不满足' if i.status == 'FAIL' else UNKNOWN_MARKER)}"
                        for i in issues)
            + "。"
        )
    return ExplanationSection(
        kind="AUDIT",
        title="学分审计",
        text=" ".join(lines),
        rule_ids=[i.rule_id for i in issues] if issues else [],
        evidence_refs=list(audit.evidence_refs),
    )


def _collect_citations(sections: list[ExplanationSection]) -> tuple[list[str], list[str], list[str], list[str]]:
    rule_ids: list[str] = []
    candidate_ids: list[str] = []
    course_codes: list[str] = []
    evidence_refs: list[str] = []
    for section in sections:
        for item, bucket in (
            (section.rule_ids, rule_ids),
            (section.candidate_ids, candidate_ids),
            (section.course_codes, course_codes),
            (section.evidence_refs, evidence_refs),
        ):
            for value in item:
                if value not in bucket:
                    bucket.append(value)
    return rule_ids, candidate_ids, course_codes, evidence_refs


def _collect_credits(payload: PlanningResultPayload) -> list[float]:
    """允许出现的学分数量集合。

    除了候选总分与放宽建议的新上下限，工具结果自带的**说明性文本**（未满足偏好、
    差异说明、无解摘要、放宽描述）里也可能出现学分差；这些原文属于工具输出，
    照抄不算杜撰，所以一并纳入允许集合。集合之外的数字仍然会被拦下。
    """
    values: list[float] = [c.total_credits for c in payload.plan_candidates]
    for item in payload.relaxations:
        for value in (item.new_min_credits, item.new_max_credits):
            if value is not None:
                values.append(float(value))
    if payload.scenario_diff is not None:
        values.append(float(payload.scenario_diff.credit_delta))

    texts: list[str] = []
    for candidate in payload.plan_candidates:
        texts.extend(candidate.unmet_preferences)
        if candidate.diff_summary:
            texts.append(candidate.diff_summary)
    if payload.infeasibility is not None:
        texts.append(payload.infeasibility.summary)
    texts.extend(item.description for item in payload.relaxations)
    for text in texts:
        values.extend(float(raw) for raw in _CREDIT_RE.findall(text))
    return values


def render_text(explanation: GroundedExplanation) -> str:
    """把结构与段文本拼成一段可直接展示的文字（不含 Markdown 强调，前端自行排版）。"""
    blocks = [explanation.headline]
    for section in explanation.sections:
        blocks.append(f"{section.title}：{section.text}")
    return "\n".join(blocks)


def explain_planning(
    payload: PlanningResultPayload,
    *,
    audit: CreditAuditResult | None = None,
) -> GroundedExplanation:
    """主入口：把规划结果转成接地解释。

    `payload` 必须是本次请求的工具结果（`PlanningResultPayload`），不接受"重新描述一遍"的
    自然语言输入——D6 的失败模式就是从自由文本里长出假课程号。
    """
    _check_scope(payload, audit)
    scope = _scope_of(payload)

    sections: list[ExplanationSection] = [_summary_section(payload, scope)]
    sections.extend(_candidate_sections(payload))

    for builder in (
        _rule_section,
        _unknown_section,
        _infeasibility_section,
        _relaxation_section,
        _scenario_section,
    ):
        section = builder(payload)
        if section is not None:
            sections.append(section)

    audit_section = _audit_section(audit)
    if audit_section is not None:
        sections.append(audit_section)

    rule_ids, candidate_ids, course_codes, evidence_refs = _collect_citations(sections)
    headline = (
        f"{_STATUS_TEXT[payload.planning_status]}"
        f"（{scope.curriculum.cohort} 级 {scope.curriculum.major_code} / "
        f"{scope.curriculum.program_track}，方案 {scope.curriculum.curriculum_id}"
        + (f"，版本 v{scope.plan_version}" if scope.plan_version is not None else "")
        + "）"
        + ("，模拟结果未确认" if payload.is_simulated else "")
    )

    explanation = GroundedExplanation(
        curriculum_id=scope.curriculum.curriculum_id,
        cohort=scope.curriculum.cohort,
        major_code=scope.curriculum.major_code,
        program_track=scope.curriculum.program_track,
        curriculum_version=scope.curriculum.curriculum_version,
        plan_version=scope.plan_version,
        plan_version_status=scope.plan_version_status,  # type: ignore[arg-type]
        planning_status=payload.planning_status,
        is_simulated=payload.is_simulated,
        headline=headline,
        sections=sections,
        unknown_items=_dedupe(i.rule_id for i in _all_issues(payload) if i.status == "UNKNOWN"),

        cited_rule_ids=rule_ids,
        cited_candidate_ids=candidate_ids,
        cited_course_codes=course_codes,
        cited_credits=_collect_credits(payload),
        cited_evidence_refs=evidence_refs,
    )
    explanation.text = render_text(explanation)

    # 生成即自检：模板本身也不放过，防止以后改文案时漏掉接地约束。
    problems = verify_grounding(explanation, payload, audit=audit)
    if problems:
        raise errors.AIError(
            errors.EXPLANATION_UNGROUNDED,
            "解释未通过接地校验，已阻止输出。",
            {"problems": problems},
        )
    return explanation


def explain_plan(
    result,
    request,
    *,
    version: PlanVersion | None = None,
    relaxations=(),
    scenario=None,
    audit: CreditAuditResult | None = None,
) -> GroundedExplanation:
    """便利入口：直接接受 `planning.contracts.PlanResult` + `PlanRequest`。

    延迟导入 `planning.adapter`，保持模块级依赖不跨到规划包（边界见模块 docstring）。
    契约转换本身已经带归属校验（学生会话、方案键、请求号），所以这里不再重复实现一遍。
    """
    from planning.adapter import planning_payload

    payload = planning_payload(
        result,
        request,
        version=version,
        relaxations=relaxations,
        scenario=scenario,
    )
    return explain_planning(payload, audit=audit)


# --------------------------------------------------------------------------
# 接地校验（独立复核，不信任生成端）
# --------------------------------------------------------------------------


def _allowed_codes(payload: PlanningResultPayload, audit: CreditAuditResult | None) -> set[str]:
    allowed: set[str] = set()
    curriculum = payload.curriculum
    allowed.update(
        {
            curriculum.curriculum_id,
            curriculum.major_code,
            curriculum.program_track,
            curriculum.curriculum_version,
        }
    )
    for candidate in payload.plan_candidates:
        allowed.update(candidate.course_codes)
        for issue in candidate.hard_issues:
            allowed.update(issue.course_codes)
    for issue in payload.errors:
        allowed.update(issue.course_codes)
    if payload.infeasibility is not None:
        allowed.update(payload.infeasibility.most_involved_courses)
    for item in payload.relaxations:
        allowed.update(item.target_courses)
    if payload.scenario_diff is not None:
        allowed.update(payload.scenario_diff.added_courses)
        allowed.update(payload.scenario_diff.removed_courses)
    if audit is not None:
        for issue in audit.rule_issues:
            allowed.update(issue.course_codes)
    return allowed


def _allowed_rule_ids(payload: PlanningResultPayload, audit: CreditAuditResult | None) -> set[str]:
    ids = {issue.rule_id for issue in _all_issues(payload)}
    if audit is not None:
        ids.update(issue.rule_id for issue in audit.rule_issues)
    return ids


def _allowed_evidence(payload: PlanningResultPayload, audit: CreditAuditResult | None) -> set[str]:
    refs: set[str] = set()
    for candidate in payload.plan_candidates:
        refs.update(candidate.evidence_refs)
        for issue in candidate.hard_issues:
            if issue.source_ref:
                refs.add(issue.source_ref)
    for issue in payload.errors:
        if issue.source_ref:
            refs.add(issue.source_ref)
    if audit is not None:
        refs.update(audit.evidence_refs)
        for issue in audit.rule_issues:
            if issue.source_ref:
                refs.add(issue.source_ref)
    return refs


def _section_texts(explanation: GroundedExplanation) -> list[str]:
    """待检查的文本：各段文本 + 渲染后的整段。

    `text` 是用户真正看到的那段，外部模型润色时通常只改它，所以必须单独扫一遍；
    若它与段文本完全相同则跳过，避免同一问题报两次。
    """
    texts = [explanation.headline, *(section.text for section in explanation.sections)]
    if explanation.text and explanation.text not in texts:
        texts.append(explanation.text)
    return texts


def verify_grounding(
    explanation: GroundedExplanation,
    payload: PlanningResultPayload,
    *,
    audit: CreditAuditResult | None = None,
) -> list[str]:
    """复核解释与工具结果是否完全一致，返回问题清单（空列表=通过）。

    覆盖三类：结构引用是否越界、文本里是否出现集外课程/学分、表述是否违反未知与归属口径。
    """
    problems: list[str] = []
    curriculum = payload.curriculum

    # ---- 1. 归属一致 ----
    for field, expected in (
        ("curriculum_id", curriculum.curriculum_id),
        ("cohort", curriculum.cohort),
        ("major_code", curriculum.major_code),
        ("program_track", curriculum.program_track),
        ("curriculum_version", curriculum.curriculum_version),
        ("planning_status", payload.planning_status),
        ("is_simulated", payload.is_simulated),
    ):
        actual = getattr(explanation, field)
        if actual != expected:
            problems.append(f"{field} 与工具结果不一致：{actual!r} != {expected!r}")

    expected_version = payload.plan_version.version if payload.plan_version else None
    if explanation.plan_version != expected_version:
        problems.append(f"plan_version 绑定错误：{explanation.plan_version!r} != {expected_version!r}")

    # ---- 2. 引用集合 ----
    allowed_rules = _allowed_rule_ids(payload, audit)
    allowed_codes = _allowed_codes(payload, audit)
    allowed_evidence = _allowed_evidence(payload, audit)
    candidate_ids = {c.candidate_id for c in payload.plan_candidates}

    if not set(explanation.cited_rule_ids) <= allowed_rules:
        problems.append(
            f"引用了集外规则：{sorted(set(explanation.cited_rule_ids) - allowed_rules)}"
        )
    if not set(explanation.cited_candidate_ids) <= candidate_ids:
        problems.append(
            f"引用了集外候选：{sorted(set(explanation.cited_candidate_ids) - candidate_ids)}"
        )
    if not set(explanation.cited_course_codes) <= allowed_codes:
        problems.append(
            f"引用了集外课程：{sorted(set(explanation.cited_course_codes) - allowed_codes)}"
        )
    if not set(explanation.cited_evidence_refs) <= allowed_evidence:
        problems.append(
            f"引用了集外证据：{sorted(set(explanation.cited_evidence_refs) - allowed_evidence)}"
        )

    for section in explanation.sections:
        if not set(section.rule_ids) <= allowed_rules:
            problems.append(f"段「{section.title}」引用集外规则：{section.rule_ids}")
        if not set(section.candidate_ids) <= candidate_ids:
            problems.append(f"段「{section.title}」引用集外候选：{section.candidate_ids}")
        if not set(section.course_codes) <= allowed_codes:
            problems.append(f"段「{section.title}」引用集外课程：{section.course_codes}")
        if not set(section.evidence_refs) <= allowed_evidence:
            problems.append(f"段「{section.title}」引用集外证据：{section.evidence_refs}")

    # ---- 3. 文本级接地 ----
    allowed_credits = {round(value, 2) for value in _collect_credits(payload)}
    for text in _section_texts(explanation):
        for code in _COURSE_CODE_RE.findall(text):
            if code not in allowed_codes:
                problems.append(f"文本出现集外课程代码：{code}")
        for raw in _CREDIT_RE.findall(text):
            value = round(float(raw), 2)
            if value not in allowed_credits:
                problems.append(f"文本出现集外学分数量：{raw}")

    # ---- 4. 口径：未知、模拟、跨学年 ----
    unknown_rule_ids = {i.rule_id for i in _all_issues(payload) if i.status == "UNKNOWN"}
    if set(explanation.unknown_items) != unknown_rule_ids:
        problems.append(
            "待核实项与工具结果不一致："
            f"{sorted(set(explanation.unknown_items) ^ unknown_rule_ids)}"
        )

    full_text = "\n".join(_section_texts(explanation))
    if unknown_rule_ids and UNKNOWN_MARKER not in full_text:
        problems.append("存在 UNKNOWN 结果，但解释没有写出「待核实」")
    if payload.planning_status == "UNKNOWN" and UNKNOWN_MARKER not in full_text:
        problems.append("规划状态为 UNKNOWN，但解释没有写出「待核实」")
    if payload.is_simulated and SIMULATION_MARKER not in full_text:
        problems.append("模拟结果没有标注「模拟」")

    for phrase in CROSS_COHORT_PHRASES:
        if phrase in full_text:
            problems.append(f"出现跨学年外推措辞：{phrase}")

    has_unknown_candidate = any(c.has_unknown for c in payload.plan_candidates)
    if has_unknown_candidate:
        for phrase in UNKNOWN_FORBIDDEN_CLAIMS:
            if phrase in full_text:
                problems.append(f"存在待核实项却给出断言式结论：{phrase}")

    if (audit is not None and audit.coverage != "VERIFIED"
            and re.search(r"(?:学分审计|毕业审核)(?:结果|结论)?(?:\s*[：:]\s*)?(?:全部|均)?已核实", full_text)):
        problems.append("审计未达到 VERIFIED，但解释表述了「已核实」")

    # 同一个问题可能同时出现在段文本与整段文本里，按首次出现去重。
    return list(dict.fromkeys(problems))


def assert_grounded(
    explanation: GroundedExplanation,
    payload: PlanningResultPayload,
    *,
    audit: CreditAuditResult | None = None,
) -> None:
    """外部模型润色后的闸门：不通过就抛错，绝不静默放行。

    只有跨学年外推一种毛病时给 `E-EXPLAIN-CROSS-COHORT`（便于前端直接提示"该说法不适用于本年级"），
    其余情况统一 `E-EXPLAIN-UNGROUNDED`。
    """
    problems = verify_grounding(explanation, payload, audit=audit)
    if not problems:
        return
    if all("跨学年" in item for item in problems):
        raise errors.AIError(
            errors.EXPLANATION_CROSS_COHORT,
            "解释包含跨学年外推的说法，已阻止输出。",
            {"problems": problems},
        )
    raise errors.AIError(
        errors.EXPLANATION_UNGROUNDED,
        "解释未通过接地校验。",
        {"problems": problems},
    )

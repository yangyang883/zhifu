"""智辅（PathPilot）规划模块适配层（第一阶段，不依赖未发布的新版公共契约）。

职责：
1. 归属校验（verify_result_ownership）：导出前校验学生标识与五字段培养方案键与可信外层上下文完全一致；
2. 无损导出与还原（export_plan_result / restore_plan_result / export_scenario_result / restore_scenario_result）：
   将规划模块全部输出转为可 JSON 序列化的普通字典和列表，不丢失任何字段且可无损还原；
3. 字段映射规则：
   - map_completed_source：来源与教务核验证据到 CompletedSourceType 的严格映射（未规定组合直接报错）；
   - convert_completed_course：已修课程记录转换（严格要求显式提供 completion_status，不补默认值）；
   - convert_rule_issue：将规划模块 RuleIssue 转为公共契约风格字典（保留 code/course_codes/evidence_level，
     附带可信外层完整 CurriculumKey、verified_at 与 unknown_reason）。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from planning.contracts import (
    CompletedCourse,
    CompletedSourceType,
    CurriculumKey,
    PlanResult,
    RelaxationSuggestion,
    RuleIssue,
    ScenarioResult,
)

# 允许的已修课程修读状态集合（不允许省略或使用默认值兜底）
VALID_COMPLETION_STATUSES: frozenset[str] = frozenset({"PASSED", "FAILED", "IN_PROGRESS"})

# 培养方案五字段键名称，用于逐字段归属比对
CURRICULUM_KEY_FIELDS: tuple[str, ...] = (
    "cohort",
    "major_code",
    "program_track",
    "curriculum_id",
    "curriculum_version",
)


class AdapterError(ValueError):
    """适配层统一异常基类。"""


class OwnershipMismatchError(AdapterError):
    """规划结果的学生标识或五字段培养方案键与可信外层上下文不一致或缺失。"""


class UnsupportedSourceMappingError(AdapterError):
    """遇到组长尚未规定或非法的来源与核验证据组合，禁止自行推测。"""


class InvalidCompletedCourseError(AdapterError):
    """已修课程记录缺少必填字段（如修读状态）或取值非法。"""


def _validate_curriculum_key_complete(key: CurriculumKey | None, label: str) -> CurriculumKey:
    """校验五字段培养方案键非空且每个字符串字段均不含纯空白。"""
    if key is None or not isinstance(key, CurriculumKey):
        raise OwnershipMismatchError(f"{label}缺少完整的培养方案键，已拒绝导出。")
    for field_name in CURRICULUM_KEY_FIELDS:
        val = getattr(key, field_name, None)
        if val is None or (isinstance(val, str) and not val.strip()):
            raise OwnershipMismatchError(f"{label}的培养方案键缺少字段 {field_name}，已拒绝导出。")
    return key


def verify_result_ownership(
    result: PlanResult,
    expected_student_id: str,
    expected_curriculum: CurriculumKey,
) -> None:
    """导出前校验规划结果的学生标识和五字段培养方案键是否与可信外层上下文完全一致。

    任一字段缺失或不一致时抛出 OwnershipMismatchError，不采用结果内部的 curriculum_id 自行补全。
    """
    if not isinstance(expected_student_id, str) or not expected_student_id.strip():
        raise OwnershipMismatchError("外层上下文缺少当前学生标识（student_id），已拒绝导出。")
    valid_expected_key = _validate_curriculum_key_complete(expected_curriculum, "外层上下文")

    actual_student_id = getattr(result, "student_id", None)
    if not isinstance(actual_student_id, str) or not actual_student_id.strip():
        raise OwnershipMismatchError("规划结果缺少学生标识（student_id），已拒绝导出。")
    if actual_student_id != expected_student_id:
        raise OwnershipMismatchError(
            f"规划结果学生标识（{actual_student_id}）与外层上下文学生标识（{expected_student_id}）不一致，已拒绝导出。"
        )

    actual_key = _validate_curriculum_key_complete(getattr(result, "curriculum", None), "规划结果")

    mismatched_fields: list[str] = []
    for field_name in CURRICULUM_KEY_FIELDS:
        actual_val = getattr(actual_key, field_name)
        expected_val = getattr(valid_expected_key, field_name)
        if actual_val != expected_val:
            mismatched_fields.append(f"{field_name}（结果={actual_val!r}，外层={expected_val!r}）")

    if mismatched_fields:
        raise OwnershipMismatchError(
            f"规划结果与外层上下文的培养方案键不一致：{'；'.join(mismatched_fields)}，已拒绝导出。"
        )


def map_completed_source(
    source: str,
    has_official_evidence: bool,
) -> CompletedSourceType:
    """将来源与是否存在教务核验证据映射为规划模块使用的 CompletedSourceType。

    严格遵循组长确认口径：
    - user（无论有无核验证据）-> USER_DECLARED
    - mock（无论有无核验证据）-> SIMULATED
    - system 且有教务核验证据 -> VERIFIED
    - qwen 或 system 且无教务核验证据 -> 暂不规定，直接报错并说明需组长确认
    - 其他未列出组合 -> 不自行推测，直接报错
    """
    if not isinstance(has_official_evidence, bool):
        raise UnsupportedSourceMappingError("has_official_evidence 必须为布尔值。")
    if not isinstance(source, str) or not source.strip():
        raise UnsupportedSourceMappingError("来源（source）不能为空。")

    if source == "user":
        return "USER_DECLARED"
    if source == "mock":
        return "SIMULATED"
    if source == "system" and has_official_evidence:
        return "VERIFIED"
    if source in ("qwen", "system") and not has_official_evidence:
        raise UnsupportedSourceMappingError(
            f"来源为 {source!r} 且不存在教务核验证据时的映射规则暂未规定，需组长确认，禁止自行推测。"
        )
    raise UnsupportedSourceMappingError(
        f"未规定的来源映射组合（source={source!r}, has_official_evidence={has_official_evidence}），禁止自行推测。"
    )


def convert_completed_course(record: Mapping[str, Any]) -> CompletedCourse:
    """将单条已修课程记录转换为规划模块使用的 CompletedCourse。

    严格要求显式提供 completion_status（PASSED / FAILED / IN_PROGRESS），
    缺少或取值不认识时直接报错，绝不使用模型默认值 PASSED 兜底。
    """
    if not isinstance(record, Mapping):
        raise InvalidCompletedCourseError("已修课程记录必须为映射（字典）类型。")

    course_code = record.get("course_code")
    if not isinstance(course_code, str) or not course_code.strip():
        raise InvalidCompletedCourseError("已修课程记录缺少有效的 course_code。")

    if "completion_status" not in record or record["completion_status"] is None:
        raise InvalidCompletedCourseError(
            f"已修课程 {course_code} 缺少必填的修读状态（completion_status），不得默认视为通过。"
        )
    completion_status = record["completion_status"]
    if not isinstance(completion_status, str) or completion_status not in VALID_COMPLETION_STATUSES:
        raise InvalidCompletedCourseError(
            f"已修课程 {course_code} 的修读状态 {completion_status!r} 非法，"
            f"仅支持 {sorted(VALID_COMPLETION_STATUSES)}。"
        )

    if "source" not in record:
        raise InvalidCompletedCourseError(f"已修课程 {course_code} 缺少来源字段 source。")
    if "has_official_evidence" not in record:
        raise InvalidCompletedCourseError(
            f"已修课程 {course_code} 缺少教务核验证据标记 has_official_evidence。"
        )

    source_type = map_completed_source(record["source"], record["has_official_evidence"])
    confirmed = True if source_type == "VERIFIED" else bool(record.get("confirmed", False))
    curriculum_id = record.get("curriculum_id")

    return CompletedCourse(
        course_code=course_code,
        source_type=source_type,
        confirmed=confirmed,
        completion_status=completion_status,  # type: ignore[arg-type]
        curriculum_id=curriculum_id,
    )


def convert_rule_issue(
    issue: RuleIssue,
    outer_curriculum: CurriculumKey,
    verified_at: datetime | str | None = None,
) -> dict[str, Any]:
    """将规划模块的 RuleIssue 转换为公共契约风格的普通字典。

    - rule_id、status、message、code、course_codes、evidence_level 直接取自规划模块，不丢弃；
    - source_ref 无值或空白时为 None；
    - curriculum 严格取自可信外层上下文的完整五字段键，不取 issue.curriculum_id 自行补全；
    - verified_at 仅当 source_ref 存在且 status != "UNKNOWN" 时保留，否则为 None；
    - unknown_reason 仅当 status == "UNKNOWN" 时取说明文字 message，其他状态为 None。
    """
    valid_key = _validate_curriculum_key_complete(outer_curriculum, "外层上下文")
    source_ref = issue.source_ref.strip() if isinstance(issue.source_ref, str) and issue.source_ref.strip() else None

    if source_ref is not None and issue.status != "UNKNOWN" and verified_at is not None:
        formatted_verified_at: str | None = (
            verified_at.isoformat() if isinstance(verified_at, datetime) else str(verified_at)
        )
    else:
        formatted_verified_at = None

    unknown_reason = issue.message if issue.status == "UNKNOWN" else None

    return {
        "rule_id": issue.rule_id,
        "status": issue.status,
        "message": issue.message,
        "code": issue.code,
        "course_codes": list(issue.course_codes),
        "evidence_level": issue.evidence_level,
        "source_ref": source_ref,
        "curriculum": valid_key.model_dump(mode="json"),
        "verified_at": formatted_verified_at,
        "unknown_reason": unknown_reason,
    }


def _restore_rule_issue(issue_dict: Mapping[str, Any]) -> RuleIssue:
    """将 convert_rule_issue 导出的普通字典无损还原为规划模块的 RuleIssue。"""
    curriculum_obj = issue_dict.get("curriculum")
    curriculum_id = (
        curriculum_obj["curriculum_id"]
        if isinstance(curriculum_obj, Mapping) and "curriculum_id" in curriculum_obj
        else issue_dict["curriculum_id"]
    )
    return RuleIssue(
        rule_id=issue_dict["rule_id"],
        code=issue_dict["code"],
        status=issue_dict["status"],
        message=issue_dict["message"],
        course_codes=list(issue_dict.get("course_codes", [])),
        evidence_level=issue_dict["evidence_level"],
        source_ref=issue_dict.get("source_ref"),
        curriculum_id=curriculum_id,
    )


def export_relaxation_suggestions(
    suggestions: list[RelaxationSuggestion],
) -> list[dict[str, Any]]:
    """将放宽建议列表无损导出为普通字典列表（保留原字段名）。"""
    return [item.model_dump(mode="json") for item in suggestions]


def export_plan_result(
    result: PlanResult,
    expected_student_id: str,
    expected_curriculum: CurriculumKey,
    relaxations: list[RelaxationSuggestion] | None = None,
    verified_at: datetime | str | None = None,
) -> dict[str, Any]:
    """校验归属并将 PlanResult 无损导出为可 JSON 序列化的普通字典。

    - 导出前执行 verify_result_ownership，任何归属不一致或缺失直接报错拒绝导出；
    - 保留 PlanResult、PlanCandidate、SoftScoreResult、InfeasibilityExplanation 的全部字段；
    - 每一条 RuleIssue 均经 convert_rule_issue 附带可信外层的完整五字段培养方案键；
    - 可选附带放宽建议列表 relaxations（每条含步数、验证候选数等全部字段）。
    """
    verify_result_ownership(result, expected_student_id, expected_curriculum)

    exported = result.model_dump(mode="json")
    # 用外层可信方案键显式写入顶层与每条规则问题
    exported["curriculum"] = expected_curriculum.model_dump(mode="json")
    exported["errors"] = [
        convert_rule_issue(issue, expected_curriculum, verified_at=verified_at)
        for issue in result.errors
    ]

    for idx, cand in enumerate(result.candidates):
        exported["candidates"][idx]["hard_issues"] = [
            convert_rule_issue(issue, expected_curriculum, verified_at=verified_at)
            for issue in cand.hard_issues
        ]

    if relaxations is not None:
        exported["relaxations"] = export_relaxation_suggestions(relaxations)

    return exported


def restore_plan_result(exported: Mapping[str, Any]) -> PlanResult:
    """将 export_plan_result 导出的普通字典无损还原为 PlanResult。"""
    payload = dict(exported)
    payload.pop("relaxations", None)

    # JSON 序列化会将 dict[int, bool] 的键转为字符串，此处还原为 int
    if "size_completion" in payload and isinstance(payload["size_completion"], Mapping):
        payload["size_completion"] = {
            int(k): bool(v) for k, v in payload["size_completion"].items()
        }

    payload["errors"] = [
        _restore_rule_issue(item).model_dump() for item in payload.get("errors", [])
    ]

    restored_candidates: list[dict[str, Any]] = []
    for cand in payload.get("candidates", []):
        cand_copy = dict(cand)
        cand_copy["hard_issues"] = [
            _restore_rule_issue(item).model_dump() for item in cand_copy.get("hard_issues", [])
        ]
        restored_candidates.append(cand_copy)
    payload["candidates"] = restored_candidates

    return PlanResult.model_validate(payload)


def export_scenario_result(
    scenario: ScenarioResult,
    expected_student_id: str,
    expected_curriculum: CurriculumKey,
    verified_at: datetime | str | None = None,
) -> dict[str, Any]:
    """校验归属并将 ScenarioResult 无损导出为可 JSON 序列化的普通字典。"""
    exported = scenario.model_dump(mode="json")
    exported["baseline_result"] = export_plan_result(
        scenario.baseline_result,
        expected_student_id=expected_student_id,
        expected_curriculum=expected_curriculum,
        verified_at=verified_at,
    )
    exported["simulated_result"] = export_plan_result(
        scenario.simulated_result,
        expected_student_id=expected_student_id,
        expected_curriculum=expected_curriculum,
        verified_at=verified_at,
    )
    return exported


def restore_scenario_result(exported: Mapping[str, Any]) -> ScenarioResult:
    """将 export_scenario_result 导出的普通字典无损还原为 ScenarioResult。"""
    payload = dict(exported)
    payload["baseline_result"] = restore_plan_result(payload["baseline_result"]).model_dump()
    payload["simulated_result"] = restore_plan_result(payload["simulated_result"]).model_dump()
    return ScenarioResult.model_validate(payload)

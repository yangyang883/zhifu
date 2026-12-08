"""智辅（PathPilot）规划模块适配层（第一阶段无损导出 + 第二阶段 contracts-v3.0-rc3 对接）。

职责：
1. 归属校验（verify_result_ownership）：导出前校验学生标识与五字段培养方案键与可信外层上下文完全一致；
2. 无损导出与还原（export_plan_result / restore_plan_result / export_scenario_result / restore_scenario_result）：
   将规划模块全部输出转为可 JSON 序列化的普通字典和列表，不丢失任何字段且可无损还原；
3. 字段映射规则：
   - map_completed_source：来源与教务核验证据到 CompletedSourceType 的严格映射（未规定组合直接报错）；
   - convert_completed_course：已修课程记录转换（严格要求显式提供 completion_status，不补默认值）；
   - convert_rule_issue：将规划模块 RuleIssue 转为公共契约风格字典（保留 code/course_codes/evidence_level，
     附带可信外层完整 CurriculumKey、verified_at 与 unknown_reason）；
4. 第二阶段新版契约对接（contracts-v3.0-rc3）：
   - build_v3_rule_issue / build_v3_completed_course_record / build_v3_planning_payload /
     build_v3_scenario_planning_payload / planning_payload_to_plain_dict / build_v3_chat_turn_response：
     在通过归属校验后，将第一阶段导出的普通字典和列表装入 backend.app.contracts.v3 契约模型。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any, Literal

from backend.app.contracts.v3 import (
    ChatTurnResponse,
    CompletedCourseRecord,
    CoverageStatus,
    InfeasibilityPayload,
    PlanCandidatePayload,
    PlanningResultPayload,
    PlanVersion,
    RelaxationSuggestionPayload,
    ScenarioDiffPayload,
    SoftScoreSummary,
)
from backend.app.contracts.v3 import (
    RuleIssue as V3RuleIssue,
)
from backend.app.db.connection import ScopeError
from planning.contracts import (
    CompletedCourse,
    CompletedSourceType,
    CurriculumContext,
    CurriculumKey,
    PlanRequest,
    PlanResult,
    PrerequisiteRule,
    RelaxationSuggestion,
    RuleIssue,
    ScenarioDiff,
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
    - curriculum 严格取自可信外层上下文的完整五字段键；若其 curriculum_id 与规则自身不一致则拒绝转换；
    - verified_at 仅当 source_ref 存在且 status != "UNKNOWN" 时保留，否则为 None；
    - unknown_reason 仅当 status == "UNKNOWN" 时取说明文字 message，其他状态为 None。
    """
    valid_key = _validate_curriculum_key_complete(outer_curriculum, "外层上下文")
    if valid_key.curriculum_id != issue.curriculum_id:
        raise ValueError("Planning rule belongs to another curriculum")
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


# =============================================================================
# 第二阶段：对接已发布的新版公共契约（contracts-v3.0-rc3）
# =============================================================================


def _verify_exported_ownership(
    exported: Mapping[str, Any],
    expected_student_id: str,
    expected_curriculum: CurriculumKey,
) -> None:
    """对第一阶段导出的普通字典执行归属校验（与 verify_result_ownership 规则一致）。"""
    if not isinstance(expected_student_id, str) or not expected_student_id.strip():
        raise OwnershipMismatchError("外层上下文缺少当前学生标识（student_id），已拒绝构造契约结构。")
    valid_expected_key = _validate_curriculum_key_complete(expected_curriculum, "外层上下文")

    actual_student_id = exported.get("student_id")
    if not isinstance(actual_student_id, str) or not actual_student_id.strip():
        raise OwnershipMismatchError("导出数据缺少学生标识（student_id），已拒绝构造契约结构。")
    if actual_student_id != expected_student_id:
        raise OwnershipMismatchError(
            f"导出数据学生标识（{actual_student_id}）与外层上下文学生标识（{expected_student_id}）不一致，已拒绝构造契约结构。"
        )

    raw_curr = exported.get("curriculum")
    if not isinstance(raw_curr, Mapping):
        raise OwnershipMismatchError("导出数据缺少完整的培养方案键，已拒绝构造契约结构。")

    mismatched_fields: list[str] = []
    for field_name in CURRICULUM_KEY_FIELDS:
        actual_val = raw_curr.get(field_name)
        if actual_val is None or (isinstance(actual_val, str) and not actual_val.strip()):
            raise OwnershipMismatchError(
                f"导出数据的培养方案键缺少字段 {field_name}，已拒绝构造契约结构。"
            )
        expected_val = getattr(valid_expected_key, field_name)
        if actual_val != expected_val:
            mismatched_fields.append(f"{field_name}（结果={actual_val!r}，外层={expected_val!r}）")

    if mismatched_fields:
        raise OwnershipMismatchError(
            f"导出数据与外层上下文的培养方案键不一致：{'；'.join(mismatched_fields)}，已拒绝构造契约结构。"
        )


def build_v3_rule_issue(issue_dict: Mapping[str, Any]) -> V3RuleIssue:
    """将第一阶段 convert_rule_issue 导出的普通字典装入新版契约 RuleIssue。"""
    return V3RuleIssue.model_validate(dict(issue_dict))


def build_v3_completed_course_record(
    record: Mapping[str, Any],
    student_id: str,
    curriculum: CurriculumKey,
) -> CompletedCourseRecord:
    """先经第一阶段 convert_completed_course 严格校验，再装入新版契约 CompletedCourseRecord。"""
    if not isinstance(student_id, str) or not student_id.strip():
        raise OwnershipMismatchError("外层上下文缺少当前学生标识（student_id），已拒绝构造修读记录。")
    valid_key = _validate_curriculum_key_complete(curriculum, "外层上下文")
    converted = convert_completed_course(record)
    source_ref = record.get("source_ref")
    normalized_ref = source_ref.strip() if isinstance(source_ref, str) and source_ref.strip() else None
    return CompletedCourseRecord(
        student_id=student_id,
        curriculum=valid_key,
        course_code=converted.course_code,
        completion_status=converted.completion_status,
        source_type=converted.source_type,
        confirmed=converted.confirmed,
        source_ref=normalized_ref,
    )


def build_v3_planning_payload(
    exported: Mapping[str, Any],
    expected_student_id: str,
    expected_curriculum: CurriculumKey,
    *,
    plan_version: PlanVersion | None = None,
    scenario_diff: Mapping[str, Any] | None = None,
) -> PlanningResultPayload:
    """将第一阶段 export_plan_result 导出的普通字典装入新版契约 PlanningResultPayload。

    构造之前必须先通过归属校验；校验不通过时抛出 OwnershipMismatchError，不构造任何契约结构。
    """
    _verify_exported_ownership(exported, expected_student_id, expected_curriculum)

    v3_candidates: list[PlanCandidatePayload] = []
    for cand in exported.get("candidates", []):
        soft_detail = cand.get("soft_score_detail")
        v3_candidates.append(
            PlanCandidatePayload(
                candidate_id=cand["candidate_id"],
                course_codes=list(cand["course_codes"]),
                total_credits=cand["total_credits"],
                valid=cand["valid"],
                has_unknown=cand["has_unknown"],
                unknown_count=cand["unknown_count"],
                hard_issues=[build_v3_rule_issue(item) for item in cand.get("hard_issues", [])],
                soft_score=dict(cand["soft_score"]) if cand.get("soft_score") is not None else None,
                soft_score_detail=(
                    SoftScoreSummary.model_validate(soft_detail)
                    if soft_detail is not None
                    else None
                ),
                selected_offerings=dict(cand.get("selected_offerings", {})),
                diff_summary=cand.get("diff_summary"),
                unmet_preferences=list(cand.get("unmet_preferences", [])),
                evidence_refs=list(cand.get("evidence_refs", [])),
                label=cand["label"],
                is_simulated=cand["is_simulated"],
            )
        )

    raw_infeasibility = exported.get("infeasibility_detail")
    v3_infeasibility = (
        InfeasibilityPayload.model_validate(raw_infeasibility)
        if raw_infeasibility is not None
        else None
    )

    v3_relaxations = [
        RelaxationSuggestionPayload.model_validate(item)
        for item in exported.get("relaxations", [])
    ]

    v3_scenario_diff = (
        ScenarioDiffPayload.model_validate(scenario_diff)
        if scenario_diff is not None
        else None
    )

    v3_errors = [build_v3_rule_issue(item) for item in exported.get("errors", [])]

    return PlanningResultPayload(
        request_id=exported["request_id"],
        student_id=expected_student_id,
        curriculum=expected_curriculum,
        plan_version=plan_version,
        is_simulated=exported["is_simulated"],
        plan_candidates=v3_candidates,
        planning_status=exported["status"],
        truncated=exported["truncated"],
        enumerated_count=exported["enumerated_count"],
        infeasibility=v3_infeasibility,
        relaxations=v3_relaxations,
        scenario_diff=v3_scenario_diff,
        errors=v3_errors,
        warnings=list(exported.get("warnings", [])),
    )


def build_v3_scenario_planning_payload(
    exported_scenario: Mapping[str, Any],
    expected_student_id: str,
    expected_curriculum: CurriculumKey,
    *,
    plan_version: PlanVersion | None = None,
) -> PlanningResultPayload:
    """将第一阶段 export_scenario_result 导出的普通字典装入新版契约 PlanningResultPayload。

    同时校验基准结果（baseline_result）与模拟结果（simulated_result）的归属，任一不通过即拒绝构造。
    """
    baseline = exported_scenario.get("baseline_result")
    simulated = exported_scenario.get("simulated_result")
    if not isinstance(baseline, Mapping) or not isinstance(simulated, Mapping):
        raise OwnershipMismatchError("情景模拟导出数据缺少 baseline_result 或 simulated_result，已拒绝构造。")
    _verify_exported_ownership(baseline, expected_student_id, expected_curriculum)
    return build_v3_planning_payload(
        simulated,
        expected_student_id=expected_student_id,
        expected_curriculum=expected_curriculum,
        plan_version=plan_version,
        scenario_diff=exported_scenario.get("diff"),
    )


def planning_payload_to_plain_dict(payload: PlanningResultPayload) -> dict[str, Any]:
    """将新版契约 PlanningResultPayload 转回与第一阶段导出结构同名的普通字典。"""
    dumped = payload.model_dump(mode="json")
    plain: dict[str, Any] = {
        "request_id": dumped["request_id"],
        "student_id": dumped["student_id"],
        "curriculum": dumped["curriculum"],
        "is_simulated": dumped["is_simulated"],
        "candidates": dumped["plan_candidates"],
        "status": dumped["planning_status"],
        "truncated": dumped["truncated"],
        "enumerated_count": dumped["enumerated_count"],
        "infeasibility_detail": dumped["infeasibility"],
        "errors": dumped["errors"],
        "warnings": dumped["warnings"],
    }
    if dumped["relaxations"]:
        plain["relaxations"] = dumped["relaxations"]
    if dumped["scenario_diff"] is not None:
        plain["scenario_diff"] = dumped["scenario_diff"]
    return plain


def build_v3_chat_turn_response(
    payload: PlanningResultPayload,
    *,
    message: str,
    coverage: CoverageStatus = "PENDING",
    status: Literal["mock", "ok"] = "mock",
    source: Literal["mock", "qwen", "system"] = "mock",
    plans: list[str] | None = None,
    session_id: str | None = None,
    issues: list[V3RuleIssue] | None = None,
) -> ChatTurnResponse:
    """将 PlanningResultPayload 装入新版契约 ChatTurnResponse，同时保留原有 plans 文本列表字段。"""
    return ChatTurnResponse(
        request_id=payload.request_id,
        session_id=session_id,
        student_id=payload.student_id,
        status=status,
        curriculum=payload.curriculum,
        coverage=coverage,
        message=message,
        plans=list(plans) if plans is not None else [],
        issues=list(issues) if issues is not None else [],
        plan=payload.plan_version,
        source=source,
        planning=payload,
    )


# =============================================================================
# 兼容入口：对齐 contracts-v3.0-rc3 验收测试（tests/test_contracts_rc3.py）
# 仅负责参数转发给既有适配函数并整理返回形式，不削弱任何已有规则。
# =============================================================================


def completed_input(
    records: Iterable[CompletedCourseRecord],
    request: PlanRequest,
) -> list[CompletedCourse]:
    """兼容入口：校验归属并经 convert_completed_course 将 CompletedCourseRecord 列表转为 CompletedCourse 列表。"""
    valid_req_key = _validate_curriculum_key_complete(request.curriculum, "规划请求")
    converted_list: list[CompletedCourse] = []
    for record in records:
        if record.student_id != request.student_id or record.curriculum != valid_req_key:
            raise ScopeError("Completed course does not belong to the planning request")
        if not request.is_simulated and record.source_type == "SIMULATED":
            continue
        if record.source_type == "USER_DECLARED":
            source, has_official_evidence = "user", False
        elif record.source_type == "SIMULATED":
            source, has_official_evidence = "mock", False
        elif record.source_type == "VERIFIED":
            source = "system"
            has_official_evidence = bool(record.confirmed and record.source_ref)
        else:
            source, has_official_evidence = str(record.source_type), False
        converted_list.append(
            convert_completed_course(
                {
                    "course_code": record.course_code,
                    "completion_status": record.completion_status,
                    "source": source,
                    "has_official_evidence": has_official_evidence,
                    "confirmed": record.confirmed,
                    "curriculum_id": record.curriculum.curriculum_id,
                }
            )
        )
    return converted_list


def prerequisite_input(
    records: Iterable[Any],
    context: CurriculumContext,
) -> list[PrerequisiteRule]:
    """兼容入口：校验归属并将暂存先修记录列表转为 PrerequisiteRule 列表（完整保留空前置课程已核实记录）。"""
    valid_ctx_key = _validate_curriculum_key_complete(context.curriculum, "培养方案上下文")
    catalog = {course.course_code for course in context.courses
               if course.curriculum_id == valid_ctx_key.curriculum_id}
    rules: list[PrerequisiteRule] = []
    for record in records:
        if record.curriculum != valid_ctx_key:
            raise ScopeError("Prerequisite does not belong to the planning context")
        if record.required_courses is None:
            continue
        evidence = getattr(record, "evidence", None)
        source_ref = (
            f"{evidence.file}#page={evidence.page}"
            if evidence is not None and getattr(evidence, "file", None)
            else None
        )
        rules.append(
            PrerequisiteRule(
                rule_id=record.rule_id,
                course_code=record.course_code,
                required_courses=list(record.required_courses),
                curriculum_id=record.curriculum.curriculum_id,
                evidence_state=(record.evidence_state if set(record.required_courses) <= catalog else "PENDING"),
                source_ref=source_ref,
            )
        )
    return rules


def planning_payload(
    result: PlanResult,
    request: PlanRequest,
    *,
    version: PlanVersion | None = None,
    relaxations: Iterable[RelaxationSuggestion] = (),
    scenario: ScenarioDiff | None = None,
) -> PlanningResultPayload:
    """兼容入口：先经归属校验与 export_plan_result，再经 build_v3_planning_payload 构造 PlanningResultPayload。"""
    if result.request_id != request.request_id:
        raise ScopeError("Solver result request_id does not match the planning request")
    if (request.is_simulated or scenario is not None) and not result.is_simulated:
        raise ScopeError("Simulated request requires a simulated result")
    try:
        exported = export_plan_result(
            result,
            expected_student_id=request.student_id,
            expected_curriculum=request.curriculum,
            relaxations=list(relaxations),
        )
    except OwnershipMismatchError as exc:
        raise ScopeError(str(exc)) from exc
    return build_v3_planning_payload(
        exported,
        expected_student_id=request.student_id,
        expected_curriculum=request.curriculum,
        plan_version=version,
        scenario_diff=scenario.model_dump(mode="json") if scenario is not None else None,
    )

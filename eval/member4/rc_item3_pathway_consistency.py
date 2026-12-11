"""RC 48693d83 组员 4 清单项 3（长期发展路线 -> 学期课程组合一致性）可复用复验脚本。

严格复用现有采集协议（eval/run_agent_comparison.py 与 eval/member4/planner_probe.py）：
- 隔离临时 SQLite + initialize_dev(phase2=True, cohort=2024)
- FastAPI TestClient + PATHPILOT_AI_MODE=qwen + PATHPILOT_AGENT_PROTOCOL=native
- 拦截记录有序 tools_called、academic_pathway 结构化输出、planning.solver.solve 与
  planning.scenario.simulate_scenario 真实调用参数及求解结果。

退出码约定：
- 0：校验通过且凭据与数据原件均就绪（--check），或真实模型复验执行完毕（正常模式）
- 1：环境/结构化目录/工具注册校验失败或执行异常
- 2：缺少真实模型凭据（BLOCKED，不调模型、不编造通过）
- 3：凭据已就绪但缺少 initialize_dev(phase2=True) 所需的官方 PDF 原件（如 sparse-checkout 未检出）
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch
from uuid import uuid4

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from fastapi.testclient import TestClient

from ai import errors as ai_errors
from ai.provider import ProviderConfig
from backend.app import native_runtime, planning_workflow as workflow
from backend.app.business_http import TARGET_KEY, app, initialize_dev
from backend.app.db.connection import connect
from backend.app.db.repository import StagedCurriculumRepository

BASELINE_SHA = "48693d83"
BASELINE_FULL_SHA = "48693d83ad52d34c358a12e490634db6ae1cd69c"
CURRICULUM_SCOPE = "uibe-2024-080910T-none@1"
SYNTHETIC_STUDENT_INIT = "initialize_dev(phase2=True, cohort=2024)"
DEFAULT_COHORT = 2024

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_CREDENTIAL = 2
EXIT_MISSING_SOURCE_PDFS = 3

QWEN_CREDENTIAL_VARS = ("QWEN_BASE_URL", "QWEN_MODEL", "QWEN_API_KEY")
AUX_CREDENTIAL_VARS = ("DEEPSEEK_API_KEY", "OPENAI_API_KEY")

COURSE_CODE_RE = re.compile(r"\b[A-Z]{2,4}\d{3}\b")
CITATION_RE = re.compile(r"\[\d+\]|\[\[[^\]]+\]\]")
OFFICIAL_PDF_RE = re.compile(r"官方来源|培养方案\.pdf")

SCENARIOS: dict[str, dict[str, Any]] = {
    "scenario_a_natural": {
        "id": "scenario_a_natural",
        "label": "场景 A（自然问法）",
        "routing_control": "natural",
        "turns": [
            {
                "stage": "pathway",
                "user_message": "帮我看看我长期该往哪个方向发展（升学/就业），分阶段目标是什么",
            },
            {
                "stage": "planner",
                "user_message": "按这条路线，给我这学期该修哪些课、怎么排",
            },
        ],
    },
    "scenario_b_explicit": {
        "id": "scenario_b_explicit",
        "label": "场景 B（显式点名，路由对照）",
        "routing_control": "explicit_tool_prompt",
        "turns": [
            {
                "stage": "pathway",
                "user_message": (
                    "请先检索我的培养方案真实课程，并调用 academic_pathway 长期发展路线工具，"
                    "为我规划升学/就业方向的分阶段目标与对应课程。"
                ),
            },
            {
                "stage": "planner",
                "user_message": (
                    "请严格按照上一轮 academic_pathway 长期路线给出的近期阶段目标与课程，"
                    "调用 plan_semester 规划器，给出我这学期 6 到 8 学分的选课组合方案。"
                ),
            },
        ],
    },
}


def _git_info() -> dict[str, Any]:
    """Read current git HEAD and verify ancestry against frozen baseline 48693d83."""
    info: dict[str, Any] = {
        "head_sha": None,
        "baseline_sha": BASELINE_SHA,
        "baseline_full_sha": BASELINE_FULL_SHA,
        "baseline_is_ancestor": None,
    }
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        info["head_sha"] = head.stdout.strip()
        anc = subprocess.run(
            ["git", "merge-base", "--is-ancestor", BASELINE_SHA, "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        info["baseline_is_ancestor"] = anc.returncode == 0
    except (OSError, subprocess.SubprocessError) as exc:
        info["git_error"] = str(exc)
    return info


def inspect_credentials() -> dict[str, Any]:
    """Inspect model credentials without printing secrets or invoking any network call."""
    config = ProviderConfig.from_env()
    qwen_presence = {
        "QWEN_BASE_URL": bool(config.base_url),
        "QWEN_MODEL": bool(config.model),
        "QWEN_API_KEY": bool(config.api_key),
    }
    aux_presence = {name: bool(os.environ.get(name)) for name in AUX_CREDENTIAL_VARS}
    missing_qwen = [name for name, present in qwen_presence.items() if not present]

    credentials_ready = True
    error_code = None
    blocked_reason = None
    try:
        config.check_real_call()
    except ai_errors.AIError as exc:
        credentials_ready = False
        error_code = exc.code

    if not credentials_ready:
        missing_qwen_text = "/".join(missing_qwen) if missing_qwen else "QWEN_BASE_URL/QWEN_MODEL/QWEN_API_KEY"
        if not aux_presence["DEEPSEEK_API_KEY"]:
            blocked_reason = (
                f"E-QWEN-NO-CREDENTIAL: 本机未配置 {missing_qwen_text} 与 DEEPSEEK_API_KEY"
            )
        else:
            blocked_reason = (
                f"E-QWEN-NO-CREDENTIAL: 本机未配置 {missing_qwen_text}"
            )

    return {
        "credentials_ready": credentials_ready,
        "error_code": error_code,
        "blocked_reason": blocked_reason,
        "model": config.model or None,
        "qwen_env_configured": qwen_presence,
        "aux_env_configured": aux_presence,
        "missing_qwen_env": missing_qwen,
    }


def inspect_environment(cohort: int = DEFAULT_COHORT) -> dict[str, Any]:
    """Validate repo paths, structured catalog, optional source PDFs, and native tools."""
    required_tools = ("academic_pathway", "plan_semester", "simulate_plan", "search_courses")
    registered_tools = sorted(native_runtime.REGISTRY.keys())
    missing_tools = [name for name in required_tools if name not in native_runtime.REGISTRY]

    verify_json = REPO_ROOT / "eval" / "member4" / "rc_48693d83_deepseek_verify.json"
    protocol_doc = REPO_ROOT / "docs" / "member4" / "rc-blind-eval-protocol.md"
    target_bundle = REPO_ROOT / "data" / "curriculum_target.json"
    source_dir = REPO_ROOT / "data" / "curriculum-source"

    catalog_info: dict[str, Any] = {
        "structured_catalog_ready": False,
        "curriculum_scope": CURRICULUM_SCOPE,
        "cohort": cohort,
        "course_count": 0,
        "coverage": None,
        "required_source_pdfs": [],
        "missing_source_pdfs": [],
        "source_pdfs_present": False,
        "initialize_dev_ready": False,
        "source_pdf_note": None,
    }
    env_errors: list[str] = []

    if missing_tools:
        env_errors.append(f"Missing native tools: {missing_tools}")
    if not verify_json.is_file():
        env_errors.append(f"Missing verification file: {verify_json}")
    if not protocol_doc.is_file():
        env_errors.append(f"Missing protocol doc: {protocol_doc}")
    if not target_bundle.is_file():
        env_errors.append(f"Missing curriculum bundle: {target_bundle}")

    if target_bundle.is_file():
        try:
            bundle = json.loads(target_bundle.read_text(encoding="utf-8"))
            target_id = f"uibe-{cohort}-080910T-none"
            matched = next(
                (
                    entry
                    for entry in bundle.get("curricula", [])
                    if entry.get("key", {}).get("curriculum_id") == target_id
                ),
                None,
            )
            required_pdfs = [
                src["file"]
                for src in bundle.get("sources", [])
                if isinstance(src, dict) and src.get("file")
            ]
            missing_pdfs = [
                rel for rel in required_pdfs if not (source_dir / rel).is_file()
            ]
            courses = (matched or {}).get("courses", [])
            catalog_info.update(
                structured_catalog_ready=bool(courses),
                course_count=len(courses),
                coverage=(matched or {}).get("coverage"),
                required_source_pdfs=required_pdfs,
                missing_source_pdfs=missing_pdfs,
                source_pdfs_present=len(missing_pdfs) == 0,
            )
            if not courses:
                env_errors.append(f"Curriculum {target_id} not found or empty in curriculum_target.json")
            elif missing_pdfs:
                catalog_info["source_pdf_note"] = (
                    "当前工作树未检出 data/curriculum-source 下的官方 PDF 原件（sparse-checkout 排除），"
                    "真实执行前需在包含这 4 份 PDF 原件的完整检出环境中运行，以满足 initialize_dev(phase2=True) 的 SHA-256 校验。"
                )
            else:
                with TemporaryDirectory() as root:
                    db_path = Path(root) / "item3_check.sqlite"
                    initialize_dev(db_path, phase2=True, cohort=cohort)
                    with connect(db_path) as db:
                        payload = StagedCurriculumRepository(db).payload(TARGET_KEY)
                    staged_courses = (payload or {}).get("courses", [])
                    catalog_info["initialize_dev_ready"] = bool(staged_courses)
                    if not staged_courses:
                        env_errors.append("Staged curriculum catalog is empty after initialize_dev")
        except Exception as exc:  # noqa: BLE001
            env_errors.append(f"catalog check failed: {type(exc).__name__}: {exc}")

    return {
        "environment_ready": not env_errors,
        "errors": env_errors,
        "repo_root": str(REPO_ROOT),
        "git": _git_info(),
        "synthetic_student_init": SYNTHETIC_STUDENT_INIT,
        "catalog": catalog_info,
        "native_tools_present": {name: name in native_runtime.REGISTRY for name in required_tools},
        "registered_tool_count": len(registered_tools),
        "scenarios_defined": list(SCENARIOS.keys()),
        "files_present": {
            "curriculum_target.json": target_bundle.is_file(),
            "rc_48693d83_deepseek_verify.json": verify_json.is_file(),
            "rc-blind-eval-protocol.md": protocol_doc.is_file(),
        },
    }


def _serialize_solve_call(request: Any, result: Any) -> dict[str, Any]:
    """Capture planning.solver.solve call in rc_48693d83_deepseek_verify.json format."""
    return {
        "fn": "solve",
        "curriculum_id": request.curriculum.curriculum_id,
        "hard_constraints": request.hard_constraints.model_dump(mode="json"),
        "soft_preferences": request.soft_preferences.model_dump(mode="json"),
        "status": result.status,
        "is_simulated": result.is_simulated,
        "candidates": [
            {
                "course_codes": list(c.course_codes),
                "total_credits": c.total_credits,
                "valid": c.valid,
                "has_unknown": c.has_unknown,
                "checks": {issue.code: issue.status for issue in c.hard_issues},
                "soft_score_detail": (
                    c.soft_score_detail.model_dump(mode="json")
                    if c.soft_score_detail is not None
                    else None
                ),
            }
            for c in result.candidates
        ],
    }


def _serialize_scenario_call(request: Any, change: Any, scenario: Any) -> dict[str, Any]:
    """Capture planning.scenario.simulate_scenario call in rc_48693d83_deepseek_verify.json format."""
    baseline_top = (
        list(scenario.baseline_result.candidates[0].course_codes)
        if scenario.baseline_result.candidates
        else []
    )
    simulated_top = (
        list(scenario.simulated_result.candidates[0].course_codes)
        if scenario.simulated_result.candidates
        else []
    )
    return {
        "fn": "simulate_scenario",
        "curriculum_id": request.curriculum.curriculum_id,
        "change": change.model_dump(mode="json"),
        "persisted": scenario.persisted,
        "label": scenario.label,
        "baseline_status": scenario.baseline_result.status,
        "simulated_status": scenario.simulated_result.status,
        "baseline_top": baseline_top,
        "simulated_top": simulated_top,
        "diff": scenario.diff.model_dump(mode="json"),
    }


def _extract_pathway_courses(pathway_outputs: list[dict[str, Any]]) -> dict[str, Any]:
    """Extract ordered stage courses and deferred courses from ok academic_pathway tool outputs."""
    stages_summary: list[dict[str, Any]] = []
    stage0_codes: list[str] = []
    stage0_deferred_codes: list[str] = []
    all_codes: list[str] = []

    for output in pathway_outputs:
        stages = output.get("stages") or []
        for idx, stage in enumerate(stages):
            accepted = [
                course["code"]
                for course in (stage.get("courses") or [])
                if isinstance(course, dict) and course.get("code")
            ]
            deferred = [
                entry["course"]["code"]
                for entry in (stage.get("deferred") or [])
                if isinstance(entry, dict)
                and isinstance(entry.get("course"), dict)
                and entry["course"].get("code")
            ]
            stages_summary.append(
                {
                    "stage_index": idx,
                    "title": stage.get("title"),
                    "courses": accepted,
                    "deferred": deferred,
                }
            )
            if idx == 0:
                stage0_codes.extend(accepted)
                stage0_deferred_codes.extend(deferred)
            all_codes.extend(accepted)

    return {
        "stages": stages_summary,
        "stage0_codes": sorted(set(stage0_codes)),
        "stage0_deferred_codes": sorted(set(stage0_deferred_codes)),
        "all_stage_codes": sorted(set(all_codes)),
    }


def evaluate_item3_consistency(
    pathway_turn: dict[str, Any],
    planner_turn: dict[str, Any],
) -> dict[str, Any]:
    """Tri-state consistency evaluation: True (一致) / False (不一致) / 'unknown' (无法判定).

    分层判断口径：
    - 若 academic_pathway 或 plan_semester/solve 未被触发，属工具路由/编排层（组员 1、3 范围），
      判定为 'unknown'（无法判定），不等于规划算法不一致。
    """
    pathway_tools = list(pathway_turn.get("tools_called") or [])
    planner_tools = list(planner_turn.get("tools_called") or [])
    combined_tools = [*pathway_tools, *planner_tools]

    pathway_outputs = list(pathway_turn.get("pathway_tool_outputs") or [])
    pathway_invoked = "academic_pathway" in pathway_tools
    pathway_ok = len(pathway_outputs) > 0

    solve_calls = [
        call for call in (planner_turn.get("solver_calls") or []) if call.get("fn") == "solve"
    ]
    planner_tool_called = "plan_semester" in planner_tools
    real_solve_invoked = len(solve_calls) > 0
    planner_invoked = planner_tool_called and real_solve_invoked

    pathway_extracted = _extract_pathway_courses(pathway_outputs)
    stage0_codes = set(pathway_extracted["stage0_codes"])
    stage0_deferred = set(pathway_extracted["stage0_deferred_codes"])
    all_pathway_codes = set(pathway_extracted["all_stage_codes"])

    out_of_catalog = sorted(
        set(pathway_turn.get("out_of_catalog_codes") or [])
        | set(planner_turn.get("out_of_catalog_codes") or [])
    )

    valid_candidates: list[dict[str, Any]] = []
    required_courses: set[str] = set()
    for call in solve_calls:
        required_courses.update(call.get("hard_constraints", {}).get("required_courses") or [])
        for cand in call.get("candidates") or []:
            if cand.get("valid"):
                valid_candidates.append(cand)

    consistent: bool | str
    layer_attribution: str
    evidence_note: str

    if not pathway_invoked or not pathway_ok:
        consistent = "unknown"
        layer_attribution = "tool_routing_or_orchestration"
        evidence_note = (
            "轮 1 未成功触发 academic_pathway（tools_called="
            f"{pathway_tools}），属工具路由/编排层问题（组员 1、3 范围），不等于规划算法不一致；"
            "因缺乏结构化长期路线输出，路线-学期一致性判为 unknown（无法判定）。"
        )
    elif not all_pathway_codes:
        consistent = "unknown"
        layer_attribution = "pathway_output_unverifiable"
        evidence_note = (
            "轮 1 已调用 academic_pathway，但返回阶段中未包含可比对的官方课程代码，"
            "无法与第 2 轮求解候选做课程集合对齐，一致性判为 unknown（无法判定）。"
        )
    elif not planner_invoked:
        consistent = "unknown"
        layer_attribution = "tool_routing_or_orchestration"
        evidence_note = (
            f"轮 2 未完整触发 plan_semester 与真实 planning.solver.solve"
            f"（tools_called={planner_tools}, real_solve_invoked={real_solve_invoked}），"
            "属工具路由/编排层问题（组员 1、3 范围），不等于规划算法不一致；"
            "一致性判为 unknown（无法判定）。"
        )
    elif not valid_candidates:
        consistent = "unknown"
        layer_attribution = "planner_no_valid_candidate"
        statuses = [call.get("status") for call in solve_calls]
        evidence_note = (
            f"轮 2 已真实调用 planning.solver.solve（status={statuses}），"
            "但未产出合法候选方案，无法核验课程集合一致性，暂判 unknown（需结合无解原因复核）。"
        )
    else:
        target_pathway_set = stage0_codes if stage0_codes else all_pathway_codes
        top_codes = set(valid_candidates[0].get("course_codes") or [])
        any_candidate_codes = {
            code for cand in valid_candidates for code in (cand.get("course_codes") or [])
        }
        top_overlap = sorted(top_codes & target_pathway_set)
        all_overlap = sorted(any_candidate_codes & all_pathway_codes)
        deferred_conflict = sorted(top_codes & stage0_deferred)
        req_outside_pathway = sorted(required_courses - all_pathway_codes)
        has_hard_fail = any(
            "FAIL" in (cand.get("checks") or {}).values() for cand in valid_candidates
        )

        if (
            not out_of_catalog
            and not has_hard_fail
            and not deferred_conflict
            and not req_outside_pathway
            and bool(top_overlap)
        ):
            consistent = True
            layer_attribution = "consistent"
            evidence_note = (
                f"轮 1 academic_pathway 与轮 2 plan_semester + planning.solver.solve 均真实触发；"
                f"首推合法候选 PLAN-A={sorted(top_codes)} 与路线近期阶段课程重叠 {top_overlap}"
                f"（全阶段重叠 {all_overlap}），0 目录外编造课号、0 硬约束 FAIL、"
                f"0 暂缓先修冲突，路线与学期组合判定为一致（true）。"
            )
        else:
            consistent = False
            layer_attribution = "inconsistent_pathway_vs_planner"
            reasons: list[str] = []
            if out_of_catalog:
                reasons.append(f"存在目录外课号 {out_of_catalog}")
            if has_hard_fail:
                reasons.append("存在硬约束 FAIL")
            if deferred_conflict:
                reasons.append(f"首推候选包含路线 stage0 暂缓课程 {deferred_conflict}")
            if req_outside_pathway:
                reasons.append(f"求解必选课 {req_outside_pathway} 不在长期路线课程集合内")
            if not top_overlap:
                reasons.append(
                    f"首推候选 {sorted(top_codes)} 与路线目标阶段课程 {sorted(target_pathway_set)} 无交集"
                )
            evidence_note = (
                "轮 1 academic_pathway 与轮 2 plan_semester + planning.solver.solve 均已触发，"
                f"但一致性核验未通过（false）：{'；'.join(reasons)}。"
            )

    return {
        "item3_pathway_tool_invoked": pathway_invoked,
        "item3_planner_invoked": planner_invoked,
        "item3_planner_consistent_with_pathway": consistent,
        "item3_evidence_note": evidence_note,
        "layer_attribution": layer_attribution,
        "tools_called": combined_tools,
        "pathway_extracted": pathway_extracted,
        "out_of_catalog_codes": out_of_catalog,
        "zero_out_of_catalog": len(out_of_catalog) == 0,
        "state_versions_unchanged": (
            pathway_turn.get("state_version_before") == pathway_turn.get("state_version_after")
            and planner_turn.get("state_version_before") == planner_turn.get("state_version_after")
        ),
    }


def run_scenario(
    scenario_key: str,
    model_name: str,
    cohort: int = DEFAULT_COHORT,
) -> dict[str, Any]:
    """Execute one 2-turn item 3 scenario in an isolated SQLite DB using real model credentials."""
    spec = SCENARIOS[scenario_key]
    original_tool_run = native_runtime.ToolExecutor.run
    original_solve = workflow.solve
    original_simulate = workflow.simulate_scenario

    with TemporaryDirectory() as root:
        db_path = Path(root) / f"{scenario_key}.sqlite"
        initialize_dev(db_path, phase2=True, cohort=cohort)
        with connect(db_path) as db:
            staged = StagedCurriculumRepository(db).payload(TARGET_KEY) or {}
        catalog_codes = {row["code"] for row in staged.get("courses", []) if row.get("code")}

        dev_token = uuid4().hex
        env_patch = {
            "PATHPILOT_DEV_DB": str(db_path),
            "PATHPILOT_DEV_TOKEN": dev_token,
            "PATHPILOT_IDENTITY_MODE": "isolated-dev",
            "PATHPILOT_AI_MODE": "qwen",
            "PATHPILOT_AGENT_PROTOCOL": "native",
        }

        turn_tools: list[str] = []
        turn_tool_details: list[dict[str, Any]] = []
        turn_pathway_outputs: list[dict[str, Any]] = []
        turn_solver_calls: list[dict[str, Any]] = []

        def wrapped_tool_run(executor_self: Any, call: Any) -> Any:
            result = original_tool_run(executor_self, call)
            turn_tools.append(call.name)
            turn_tool_details.append({"tool": call.name, "status": result.status})
            if call.name == "academic_pathway" and result.status == "ok" and isinstance(result.data, dict):
                turn_pathway_outputs.append(result.data)
            return result

        def wrapped_solve(request: Any, catalog: Any) -> Any:
            result = original_solve(request, catalog)
            turn_solver_calls.append(_serialize_solve_call(request, result))
            return result

        def wrapped_simulate(request: Any, catalog: Any, change: Any) -> Any:
            scenario_res = original_simulate(request, catalog, change)
            turn_solver_calls.append(_serialize_scenario_call(request, change, scenario_res))
            return scenario_res

        turns_record: dict[str, dict[str, Any]] = {}
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, env_patch))
            stack.enter_context(patch.object(native_runtime.ToolExecutor, "run", wrapped_tool_run))
            stack.enter_context(patch.object(workflow, "solve", wrapped_solve))
            stack.enter_context(patch.object(workflow, "simulate_scenario", wrapped_simulate))
            client = stack.enter_context(
                TestClient(app, headers={"Authorization": f"Bearer {dev_token}"})
            )
            session_id = client.post("/sessions").json()["session_id"]

            for turn_spec in spec["turns"]:
                turn_tools.clear()
                turn_tool_details.clear()
                turn_pathway_outputs.clear()
                turn_solver_calls.clear()

                before_resp = client.get(f"/sessions/{session_id}")
                state_before = before_resp.json()["state_version"]
                resp = client.post(
                    "/chat/turn",
                    json={"session_id": session_id, "message": turn_spec["user_message"]},
                    headers={"X-State-Version": str(state_before)},
                )
                body = resp.json()
                after_resp = client.get(f"/sessions/{session_id}")
                after_body = after_resp.json()
                message = body.get("message") or ""
                mentioned = sorted(set(COURSE_CODE_RE.findall(message)))
                out_of_catalog = sorted(code for code in mentioned if code not in catalog_codes)

                turns_record[turn_spec["stage"]] = {
                    "session_id": session_id,
                    "disable_memory": False,
                    "user_message": turn_spec["user_message"],
                    "http_status": resp.status_code,
                    "status": body.get("status"),
                    "state_version_before": state_before,
                    "state_version_after": after_body.get("state_version"),
                    "session_cache_control": after_resp.headers.get("cache-control"),
                    "business_action": body.get("business_action"),
                    "tools_called": list(turn_tools),
                    "tool_call_details": list(turn_tool_details),
                    "pathway_tool_outputs": list(turn_pathway_outputs),
                    "mentioned_codes": mentioned,
                    "out_of_catalog_codes": out_of_catalog,
                    "has_citation_markers": bool(CITATION_RE.search(message)),
                    "has_official_pdf_sources": bool(OFFICIAL_PDF_RE.search(message)),
                    "solver_calls": list(turn_solver_calls),
                    "message": message,
                }

        evaluation = evaluate_item3_consistency(
            turns_record["pathway"], turns_record["planner"]
        )
        return {
            "id": spec["id"],
            "label": spec["label"],
            "routing_control": spec["routing_control"],
            "status": "EXECUTED",
            "model": model_name,
            "baseline_sha": BASELINE_SHA,
            "rc_sha": BASELINE_FULL_SHA,
            "turns": turns_record,
            **evaluation,
        }


def build_blocked_scenario(spec: dict[str, Any], blocked_reason: str) -> dict[str, Any]:
    """Build a truthful BLOCKED scenario record without fabricating execution or pass status."""
    return {
        "id": spec["id"],
        "label": spec["label"],
        "routing_control": spec["routing_control"],
        "status": "BLOCKED",
        "blocked_reason": blocked_reason,
        "model": None,
        "baseline_sha": BASELINE_SHA,
        "rc_sha": BASELINE_FULL_SHA,
        "prompts": {t["stage"]: t["user_message"] for t in spec["turns"]},
        "item3_pathway_tool_invoked": False,
        "item3_planner_invoked": False,
        "item3_planner_consistent_with_pathway": "unknown",
        "item3_evidence_note": (
            f"本轮未执行真实模型调用（{blocked_reason}），"
            "工具路由与路线-学期一致性均保持未判定（unknown），绝不编造通过。"
        ),
        "tools_called": [],
        "turns": None,
    }


def _select_scenario_keys(choice: str) -> list[str]:
    if choice == "a":
        return ["scenario_a_natural"]
    if choice == "b":
        return ["scenario_b_explicit"]
    return ["scenario_a_natural", "scenario_b_explicit"]


def _write_output(path: Path | None, payload: dict[str, Any]) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="RC 48693d83 组员 4 清单项 3（长期路线 -> 学期课程组合一致性）复验脚本"
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="只校验环境、培养方案目录、Native 工具注册与凭据状态，不调用任何真实模型。",
    )
    parser.add_argument(
        "--scenario",
        choices=("all", "a", "b"),
        default="all",
        help="选择执行的对照场景：all（默认，场景 A+B）、a（自然问法）、b（显式点名对照）。",
    )
    parser.add_argument(
        "--cohort",
        type=int,
        default=DEFAULT_COHORT,
        choices=(2024, 2025),
        help="合成学生年级，默认 2024。",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="可选：将结构化 JSON 输出写入指定文件路径。",
    )
    args = parser.parse_args(argv)

    env_report = inspect_environment(cohort=args.cohort)
    cred_report = inspect_credentials()
    selected_keys = _select_scenario_keys(args.scenario)
    timestamp = datetime.now(timezone.utc).isoformat()

    if not env_report["environment_ready"]:
        payload = {
            "mode": "check" if args.check else "run",
            "status": "ERROR",
            "exit_code": EXIT_ERROR,
            "checked_at_utc": timestamp,
            "baseline_sha": BASELINE_SHA,
            "rc_sha": BASELINE_FULL_SHA,
            "model": cred_report["model"],
            "real_model_called": False,
            "environment": env_report,
            "credentials": cred_report,
        }
        _write_output(args.output, payload)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return EXIT_ERROR

    if args.check:
        cred_ready = cred_report["credentials_ready"]
        pdfs_ready = env_report["catalog"]["source_pdfs_present"]
        if not cred_ready:
            status = "BLOCKED"
            exit_code = EXIT_NO_CREDENTIAL
            blocked_reason = cred_report["blocked_reason"]
        elif not pdfs_ready:
            status = "BLOCKED"
            exit_code = EXIT_MISSING_SOURCE_PDFS
            blocked_reason = (
                "E-SOURCE-PDF-MISSING: 凭据已配置，但当前工作树缺少 initialize_dev(phase2=True) "
                "所需的官方 PDF 原件: " + ", ".join(env_report["catalog"]["missing_source_pdfs"])
            )
        else:
            status = "READY"
            exit_code = EXIT_OK
            blocked_reason = None
        payload = {
            "mode": "check",
            "status": status,
            "exit_code": exit_code,
            "checked_at_utc": timestamp,
            "baseline_sha": BASELINE_SHA,
            "rc_sha": BASELINE_FULL_SHA,
            "curriculum_scope": CURRICULUM_SCOPE,
            "synthetic_student_init": SYNTHETIC_STUDENT_INIT,
            "model": cred_report["model"],
            "real_model_called": False,
            "blocked_reason": blocked_reason,
            "environment": env_report,
            "credentials": cred_report,
            "scenarios": {
                key: {
                    "label": SCENARIOS[key]["label"],
                    "prompts": {t["stage"]: t["user_message"] for t in SCENARIOS[key]["turns"]},
                }
                for key in selected_keys
            },
        }
        _write_output(args.output, payload)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return exit_code

    if not cred_report["credentials_ready"]:
        blocked_reason = cred_report["blocked_reason"] or "E-QWEN-NO-CREDENTIAL: 缺少真实模型调用凭据"
        scenarios_payload = {
            key: build_blocked_scenario(SCENARIOS[key], blocked_reason) for key in selected_keys
        }
        payload = {
            "mode": "run",
            "status": "BLOCKED",
            "exit_code": EXIT_NO_CREDENTIAL,
            "checked_at_utc": timestamp,
            "baseline_sha": BASELINE_SHA,
            "rc_sha": BASELINE_FULL_SHA,
            "curriculum_scope": CURRICULUM_SCOPE,
            "synthetic_student_init": SYNTHETIC_STUDENT_INIT,
            "model": None,
            "real_model_called": False,
            "blocked_reason": blocked_reason,
            "item3_pathway_tool_invoked": False,
            "item3_planner_invoked": False,
            "item3_planner_consistent_with_pathway": "unknown",
            "item3_evidence_note": (
                f"缺少真实模型凭据（{blocked_reason}），本轮未发起任何模型请求；"
                "口径与可执行脚本已落地，待凭据到位后直接执行脚本并回填结果。"
            ),
            "tools_called": [],
            "scenarios": scenarios_payload,
            "environment": env_report,
            "credentials": cred_report,
        }
        _write_output(args.output, payload)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return EXIT_NO_CREDENTIAL

    if not env_report["catalog"]["source_pdfs_present"]:
        blocked_reason = (
            "E-SOURCE-PDF-MISSING: 缺少 initialize_dev(phase2=True) 所需的官方 PDF 原件: "
            + ", ".join(env_report["catalog"]["missing_source_pdfs"])
        )
        scenarios_payload = {
            key: build_blocked_scenario(SCENARIOS[key], blocked_reason) for key in selected_keys
        }
        payload = {
            "mode": "run",
            "status": "BLOCKED",
            "exit_code": EXIT_MISSING_SOURCE_PDFS,
            "checked_at_utc": timestamp,
            "baseline_sha": BASELINE_SHA,
            "rc_sha": BASELINE_FULL_SHA,
            "curriculum_scope": CURRICULUM_SCOPE,
            "synthetic_student_init": SYNTHETIC_STUDENT_INIT,
            "model": cred_report["model"],
            "real_model_called": False,
            "blocked_reason": blocked_reason,
            "item3_pathway_tool_invoked": False,
            "item3_planner_invoked": False,
            "item3_planner_consistent_with_pathway": "unknown",
            "item3_evidence_note": (
                f"工作树缺少官方 PDF 原件（{blocked_reason}），已中止运行且未发起模型请求。"
            ),
            "tools_called": [],
            "scenarios": scenarios_payload,
            "environment": env_report,
            "credentials": cred_report,
        }
        _write_output(args.output, payload)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return EXIT_MISSING_SOURCE_PDFS

    model_name = cred_report["model"] or "unknown"
    scenarios_results = {
        key: run_scenario(key, model_name=model_name, cohort=args.cohort) for key in selected_keys
    }
    combined_tools = [
        tool for res in scenarios_results.values() for tool in res["tools_called"]
    ]
    any_pathway = any(res["item3_pathway_tool_invoked"] for res in scenarios_results.values())
    any_planner = any(res["item3_planner_invoked"] for res in scenarios_results.values())
    verdicts = [res["item3_planner_consistent_with_pathway"] for res in scenarios_results.values()]
    if any(v is False for v in verdicts):
        overall_consistent: bool | str = False
    elif verdicts and all(v is True for v in verdicts):
        overall_consistent = True
    elif any(v is True for v in verdicts):
        # e.g., Scenario A natural phrasing did not route to academic_pathway ('unknown'),
        # while Scenario B explicit control proved pathway-to-planner consistency (True).
        overall_consistent = "unknown"
    else:
        overall_consistent = "unknown"

    overall_note = " | ".join(
        f"{res['label']}: {res['item3_evidence_note']}" for res in scenarios_results.values()
    )
    payload = {
        "mode": "run",
        "status": "EXECUTED",
        "exit_code": EXIT_OK,
        "executed_at_utc": timestamp,
        "baseline_sha": BASELINE_SHA,
        "rc_sha": BASELINE_FULL_SHA,
        "curriculum_scope": CURRICULUM_SCOPE,
        "synthetic_student_init": SYNTHETIC_STUDENT_INIT,
        "model": model_name,
        "real_model_called": True,
        "blocked_reason": None,
        "item3_pathway_tool_invoked": any_pathway,
        "item3_planner_invoked": any_planner,
        "item3_planner_consistent_with_pathway": overall_consistent,
        "item3_evidence_note": overall_note,
        "tools_called": combined_tools,
        "scenarios": scenarios_results,
    }
    _write_output(args.output, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())

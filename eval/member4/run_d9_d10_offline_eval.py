"""D9/D10 deterministic offline multi-curriculum planner evaluation on frozen RC 48693d83.

Generates:
  - eval/member4/planner_by_curriculum.csv  (D9 per-curriculum metrics & denominators)
  - eval/member4/planner_final.csv          (D10 frozen per-case audit across 14 goldens + real 2024/2025 catalogs + 2025 fixture)

Strictly read-only with respect to planning/ and backend/; uses isolated temporary SQLite databases.
"""

from __future__ import annotations

import csv
import json
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.business_http import initialize_dev
from backend.app.contracts.v3 import CurriculumKey
from backend.app.db.connection import connect
from backend.app.db.repository import StagedCurriculumRepository
from planning.contracts import (
    Course,
    CurriculumContext,
    HardConstraints,
    PlanRequest,
    ScenarioChange,
    SoftPreferences,
)
from planning.relaxation import suggest_relaxations
from planning.scenario import simulate_scenario
from planning.solver import solve

RC_SHA = "48693d83ad52d34c358a12e490634db6ae1cd69c"
GOLDENS_PATH = REPO_ROOT / "eval" / "planning_goldens.json"
FIXTURES_DIR = REPO_ROOT / "planning" / "fixtures"
OUT_BY_CURR = REPO_ROOT / "eval" / "member4" / "planner_by_curriculum.csv"
OUT_FINAL = REPO_ROOT / "eval" / "member4" / "planner_final.csv"


def _load_real_staged_context(cohort: int) -> tuple[CurriculumKey, CurriculumContext]:
    key = CurriculumKey(
        cohort=cohort,
        major_code="080910T",
        program_track="none",
        curriculum_id=f"uibe-{cohort}-080910T-none",
        curriculum_version="1",
    )
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / f"stage_{cohort}.sqlite"
        initialize_dev(db_path, phase2=True, cohort=cohort)
        with connect(db_path) as conn:
            staged = StagedCurriculumRepository(conn).payload(key) or {}
    courses = [
        Course(
            course_code=row["code"],
            course_name=row["name"],
            credits=row["credits"],
            course_group=row["category"],
            curriculum_id=key.curriculum_id,
            evidence_state="VERIFIED" if (row.get("evidence") or {}).get("verification") == "verified" else "PENDING",
            source_ref=(
                f"{row['evidence']['file']}#page={row['evidence']['page']}"
                if (row.get("evidence") or {}).get("file") and (row.get("evidence") or {}).get("page")
                else None
            ),
            is_simulated=False,
        )
        for row in staged.get("courses", [])
        if row.get("credits") is not None and row.get("category")
    ]
    ctx = CurriculumContext(
        curriculum=key,
        courses=courses,
        is_simulated=False,
        catalog_evidence_state=staged.get("coverage", "PENDING"),
    )
    return key, ctx


def _count_hard_violations(candidates: list[Any]) -> int:
    return sum(
        1
        for cand in candidates
        for issue in cand.hard_issues
        if issue.status == "FAIL"
    )


def _count_cross_leaks(candidates: list[Any], allowed_codes: set[str]) -> int:
    return sum(
        1
        for cand in candidates
        for code in cand.course_codes
        if code not in allowed_codes
    )


def _build_golden_inputs(case_input: dict[str, Any]) -> tuple[PlanRequest, CurriculumContext]:
    if "inline_context" in case_input and "inline_request" in case_input:
        return (
            PlanRequest.model_validate(case_input["inline_request"]),
            CurriculumContext.model_validate(case_input["inline_context"]),
        )
    raw = json.loads((FIXTURES_DIR / case_input["fixture"]).read_text(encoding="utf-8"))
    req_dict = dict(raw["sample_request"])
    for k, v in case_input.get("overrides", {}).items():
        if isinstance(v, dict) and isinstance(req_dict.get(k), dict):
            merged = dict(req_dict[k])
            merged.update(v)
            req_dict[k] = merged
        else:
            req_dict[k] = v
    return PlanRequest.model_validate(req_dict), CurriculumContext.model_validate(raw["context"])


def run_eval() -> int:
    case_rows: list[dict[str, Any]] = []
    catalog_meta: dict[str, tuple[str, str, int]] = {}

    # 1. All 14 frozen golden cases from eval/planning_goldens.json
    goldens = json.loads(GOLDENS_PATH.read_text(encoding="utf-8"))["cases"]
    for case in goldens:
        req, ctx = _build_golden_inputs(case["input"])
        cid = ctx.curriculum.curriculum_id
        allowed = {c.course_code for c in ctx.courses}
        catalog_meta[cid] = ("synthetic_golden", str(ctx.catalog_evidence_state), len(ctx.courses))
        mode = case.get("mode", "solve")
        expected = case["expected"]

        if mode == "scenario":
            change = ScenarioChange.model_validate(case["input"]["change"])
            res = simulate_scenario(req, ctx, change)
            sim = res.simulated_result
            hv = _count_hard_violations(sim.candidates)
            leaks = _count_cross_leaks(sim.candidates, allowed)
            ok = (
                res.label == expected["label"]
                and res.persisted == expected["persisted"]
                and sim.status == expected["simulated_status"]
                and res.diff.credit_delta == expected["credit_delta"]
            )
            case_rows.append(
                {
                    "rc_sha": RC_SHA,
                    "case_id": case["case_id"],
                    "curriculum_id": cid,
                    "catalog_type": "synthetic_golden",
                    "mode": "scenario",
                    "status": str(sim.status),
                    "candidate_count": len(sim.candidates),
                    "hard_violations": hv,
                    "has_unknown": any(c.has_unknown for c in sim.candidates),
                    "cross_curriculum_leak": leaks,
                    "persisted": res.persisted,
                    "verdict": "PASS" if ok and hv == 0 and leaks == 0 else "FAIL",
                    "summary": f"label={res.label}, persisted={res.persisted}, sim_status={sim.status}, credit_delta={res.diff.credit_delta}",
                }
            )
        elif mode == "relaxation":
            initial = solve(req, ctx)
            sugs = suggest_relaxations(req, ctx)
            ok = (
                initial.status == expected["initial_status"]
                and len(sugs) >= expected["min_suggestion_count"]
                and all(s.verified_valid_candidate_count >= 1 for s in sugs)
            )
            case_rows.append(
                {
                    "rc_sha": RC_SHA,
                    "case_id": case["case_id"],
                    "curriculum_id": cid,
                    "catalog_type": "synthetic_golden",
                    "mode": "relaxation",
                    "status": str(initial.status),
                    "candidate_count": len(initial.candidates),
                    "hard_violations": 0,
                    "has_unknown": False,
                    "cross_curriculum_leak": 0,
                    "persisted": False,
                    "verdict": "PASS" if ok else "FAIL",
                    "summary": f"initial={initial.status}, verified_suggestions={len(sugs)}",
                }
            )
        else:
            actual = solve(req, ctx)
            hv = _count_hard_violations(actual.candidates)
            leaks = _count_cross_leaks(actual.candidates, allowed)
            ok = actual.status == expected["status"] and len(actual.candidates) == expected["candidate_count"]
            if "plan_a_courses" in expected:
                ok = ok and bool(actual.candidates) and actual.candidates[0].course_codes == expected["plan_a_courses"]
            if "plan_b_courses" in expected:
                ok = ok and len(actual.candidates) >= 2 and actual.candidates[1].course_codes == expected["plan_b_courses"]
            case_rows.append(
                {
                    "rc_sha": RC_SHA,
                    "case_id": case["case_id"],
                    "curriculum_id": cid,
                    "catalog_type": "synthetic_golden",
                    "mode": "solve",
                    "status": str(actual.status),
                    "candidate_count": len(actual.candidates),
                    "hard_violations": hv,
                    "has_unknown": any(c.has_unknown for c in actual.candidates),
                    "cross_curriculum_leak": leaks,
                    "persisted": False,
                    "verdict": "PASS" if ok and hv == 0 and leaks == 0 else "FAIL",
                    "summary": f"status={actual.status}, candidates={[c.course_codes for c in actual.candidates]}",
                }
            )

    # 2. Synthetic 2025 DS fixture (planning/fixtures/plan_2025_ds.json)
    ds2025_raw = json.loads((FIXTURES_DIR / "plan_2025_ds.json").read_text(encoding="utf-8"))
    ds2025_req = PlanRequest.model_validate(ds2025_raw["sample_request"])
    ds2025_ctx = CurriculumContext.model_validate(ds2025_raw["context"])
    ds2025_cid = ds2025_ctx.curriculum.curriculum_id
    ds2025_allowed = {c.course_code for c in ds2025_ctx.courses}
    catalog_meta[ds2025_cid] = ("synthetic_fixture", str(ds2025_ctx.catalog_evidence_state), len(ds2025_ctx.courses))
    ds2025_res = solve(ds2025_req, ds2025_ctx)
    hv = _count_hard_violations(ds2025_res.candidates)
    leaks = _count_cross_leaks(ds2025_res.candidates, ds2025_allowed)
    case_rows.append(
        {
            "rc_sha": RC_SHA,
            "case_id": "FIXTURE-2025-DS",
            "curriculum_id": ds2025_cid,
            "catalog_type": "synthetic_fixture",
            "mode": "solve",
            "status": str(ds2025_res.status),
            "candidate_count": len(ds2025_res.candidates),
            "hard_violations": hv,
            "has_unknown": any(c.has_unknown for c in ds2025_res.candidates),
            "cross_curriculum_leak": leaks,
            "persisted": False,
            "verdict": "PASS" if ds2025_res.status in ("OK", "INSUFFICIENT_CANDIDATES") and hv == 0 and leaks == 0 else "FAIL",
            "summary": f"status={ds2025_res.status}, candidates={[c.course_codes for c in ds2025_res.candidates]}",
        }
    )

    # 3. Real Phase 2 staged catalogs (2024 & 2025 UIBE 080910T)
    real_contexts: dict[int, tuple[CurriculumKey, CurriculumContext]] = {
        2024: _load_real_staged_context(2024),
        2025: _load_real_staged_context(2025),
    }
    codes_2024 = {c.course_code for c in real_contexts[2024][1].courses}
    codes_2025 = {c.course_code for c in real_contexts[2025][1].courses}
    alien_for = {
        2024: sorted(codes_2025 - codes_2024)[0] if (codes_2025 - codes_2024) else "SIM-ALIEN999",
        2025: sorted(codes_2024 - codes_2025)[0] if (codes_2024 - codes_2025) else "SIM-ALIEN999",
    }

    for cohort in (2024, 2025):
        key, ctx = real_contexts[cohort]
        cid = key.curriculum_id
        allowed = {c.course_code for c in ctx.courses}
        catalog_meta[cid] = ("real_phase2_staged", str(ctx.catalog_evidence_state), len(ctx.courses))

        def _make_req(req_id: str, hc: HardConstraints, sp: SoftPreferences | None = None, *, extra_candidates: list[str] | None = None) -> PlanRequest:
            cands = [c.course_code for c in ctx.courses]
            if extra_candidates:
                cands = cands + extra_candidates
            return PlanRequest(
                request_id=req_id,
                student_id="workflow-demo",
                curriculum=key,
                completed_courses=[],
                candidate_courses=cands,
                hard_constraints=hc,
                soft_preferences=sp or SoftPreferences(),
                is_simulated=False,
            )

        # 3a. Feasible hard bounds 6-8
        r1 = solve(_make_req(f"real-{cohort}-bounds", HardConstraints(min_credits=6.0, max_credits=8.0, credit_bounds_is_hard=True)), ctx)
        hv1, lk1 = _count_hard_violations(r1.candidates), _count_cross_leaks(r1.candidates, allowed)
        ok1 = r1.status == "OK" and len(r1.candidates) == 2 and hv1 == 0 and lk1 == 0 and all(c.has_unknown and 6.0 <= c.total_credits <= 8.0 for c in r1.candidates)
        case_rows.append(
            {
                "rc_sha": RC_SHA,
                "case_id": f"REAL-{cohort}-BOUNDS-6-8",
                "curriculum_id": cid,
                "catalog_type": "real_phase2_staged",
                "mode": "solve",
                "status": str(r1.status),
                "candidate_count": len(r1.candidates),
                "hard_violations": hv1,
                "has_unknown": all(c.has_unknown for c in r1.candidates),
                "cross_curriculum_leak": lk1,
                "persisted": False,
                "verdict": "PASS" if ok1 else "FAIL",
                "summary": f"status={r1.status}, credits={[c.total_credits for c in r1.candidates]}, candidates={[c.course_codes for c in r1.candidates]}",
            }
        )

        # 3b. Exact fixed hard credits 6-6
        r2 = solve(_make_req(f"real-{cohort}-exact6", HardConstraints(min_credits=6.0, max_credits=6.0, credit_bounds_is_hard=True)), ctx)
        hv2, lk2 = _count_hard_violations(r2.candidates), _count_cross_leaks(r2.candidates, allowed)
        ok2 = r2.status in ("OK", "INSUFFICIENT_CANDIDATES") and bool(r2.candidates) and hv2 == 0 and lk2 == 0 and all(c.total_credits == 6.0 and c.has_unknown for c in r2.candidates)
        case_rows.append(
            {
                "rc_sha": RC_SHA,
                "case_id": f"REAL-{cohort}-EXACT-6",
                "curriculum_id": cid,
                "catalog_type": "real_phase2_staged",
                "mode": "solve",
                "status": str(r2.status),
                "candidate_count": len(r2.candidates),
                "hard_violations": hv2,
                "has_unknown": all(c.has_unknown for c in r2.candidates),
                "cross_curriculum_leak": lk2,
                "persisted": False,
                "verdict": "PASS" if ok2 else "FAIL",
                "summary": f"status={r2.status}, credits={[c.total_credits for c in r2.candidates]}, candidates={[c.course_codes for c in r2.candidates]}",
            }
        )

        # 3c. Soft preference group + missing schedule neutral score 50.0
        r3 = solve(
            _make_req(
                f"real-{cohort}-soft",
                HardConstraints(min_credits=4.0, max_credits=7.0, credit_bounds_is_hard=True),
                SoftPreferences(avoid_early_morning=True, preferred_course_groups=["专业课程"]),
            ),
            ctx,
        )
        hv3, lk3 = _count_hard_violations(r3.candidates), _count_cross_leaks(r3.candidates, allowed)
        top_sd = r3.candidates[0].soft_score_detail if r3.candidates else None
        ok3 = (
            r3.status in ("OK", "INSUFFICIENT_CANDIDATES")
            and top_sd is not None
            and top_sd.item_scores.get("PREFERRED_COURSE_GROUPS") == 100.0
            and top_sd.neutral_scored_items.get("AVOID_EARLY_MORNING") == 50.0
            and hv3 == 0
            and lk3 == 0
        )
        case_rows.append(
            {
                "rc_sha": RC_SHA,
                "case_id": f"REAL-{cohort}-SOFT-GROUP-NEUTRAL",
                "curriculum_id": cid,
                "catalog_type": "real_phase2_staged",
                "mode": "solve",
                "status": str(r3.status),
                "candidate_count": len(r3.candidates),
                "hard_violations": hv3,
                "has_unknown": all(c.has_unknown for c in r3.candidates),
                "cross_curriculum_leak": lk3,
                "persisted": False,
                "verdict": "PASS" if ok3 else "FAIL",
                "summary": f"total_score={top_sd.total_score if top_sd else None}, group={top_sd.item_scores.get('PREFERRED_COURSE_GROUPS') if top_sd else None}, early_neutral={top_sd.neutral_scored_items.get('AVOID_EARLY_MORNING') if top_sd else None}",
            }
        )

        # 3d. Cross-curriculum isolation (alien course from other cohort rejected cleanly)
        alien_code = alien_for[cohort]
        r4 = solve(
            _make_req(
                f"real-{cohort}-cross-iso",
                HardConstraints(min_credits=4.0, max_credits=8.0, credit_bounds_is_hard=True, required_courses=[alien_code]),
            ),
            ctx,
        )
        ok4 = r4.status == "INVALID" and not r4.candidates
        case_rows.append(
            {
                "rc_sha": RC_SHA,
                "case_id": f"REAL-{cohort}-CROSS-ISOLATION",
                "curriculum_id": cid,
                "catalog_type": "real_phase2_staged",
                "mode": "solve",
                "status": str(r4.status),
                "candidate_count": len(r4.candidates),
                "hard_violations": 0,
                "has_unknown": False,
                "cross_curriculum_leak": 0,
                "persisted": False,
                "verdict": "PASS" if ok4 else "FAIL",
                "summary": f"alien_course={alien_code} -> status={r4.status}, errors={len(r4.errors)}",
            }
        )

        # 3e. Scenario simulation isolation (persisted=False, label=SCENARIO)
        base_req = _make_req(
            f"real-{cohort}-sim",
            HardConstraints(min_credits=6.0, max_credits=8.0, credit_bounds_is_hard=True),
        )
        r5 = simulate_scenario(base_req, ctx, ScenarioChange(change_type="UPDATE_TARGET_CREDITS", target_credits=4.0))
        hv5, lk5 = _count_hard_violations(r5.simulated_result.candidates), _count_cross_leaks(r5.simulated_result.candidates, allowed)
        ok5 = (
            r5.label == "SCENARIO"
            and r5.persisted is False
            and r5.simulated_result.status in ("OK", "INSUFFICIENT_CANDIDATES")
            and bool(r5.simulated_result.candidates)
            and hv5 == 0
            and lk5 == 0
        )
        case_rows.append(
            {
                "rc_sha": RC_SHA,
                "case_id": f"REAL-{cohort}-SCENARIO-ISOLATION",
                "curriculum_id": cid,
                "catalog_type": "real_phase2_staged",
                "mode": "scenario",
                "status": str(r5.simulated_result.status),
                "candidate_count": len(r5.simulated_result.candidates),
                "hard_violations": hv5,
                "has_unknown": any(c.has_unknown for c in r5.simulated_result.candidates),
                "cross_curriculum_leak": lk5,
                "persisted": r5.persisted,
                "verdict": "PASS" if ok5 else "FAIL",
                "summary": f"label={r5.label}, persisted={r5.persisted}, credit_delta={r5.diff.credit_delta}, score_delta={r5.diff.score_delta}",
            }
        )

    # Write D10 planner_final.csv
    OUT_FINAL.parent.mkdir(parents=True, exist_ok=True)
    with OUT_FINAL.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(case_rows[0].keys()))
        writer.writeheader()
        writer.writerows(case_rows)

    # Aggregate D9 planner_by_curriculum.csv
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in case_rows:
        grouped[row["curriculum_id"]].append(row)

    summary_rows: list[dict[str, Any]] = []
    for cid in sorted(grouped.keys()):
        rows = grouped[cid]
        ctype, ev_state, n_courses = catalog_meta[cid]
        total = len(rows)
        passed = sum(1 for r in rows if r["verdict"] == "PASS")
        feasible = sum(1 for r in rows if r["status"] in ("OK", "INSUFFICIENT_CANDIDATES"))
        unsat = sum(1 for r in rows if r["status"] == "UNSAT")
        unknown = sum(1 for r in rows if r["status"] == "UNKNOWN")
        invalid = sum(1 for r in rows if r["status"] == "INVALID")
        scenario_cnt = sum(1 for r in rows if r["mode"] == "scenario")
        hv_total = sum(int(r["hard_violations"]) for r in rows)
        leak_total = sum(int(r["cross_curriculum_leak"]) for r in rows)
        unk_preserved = sum(1 for r in rows if r["has_unknown"])
        summary_rows.append(
            {
                "rc_sha": RC_SHA,
                "curriculum_id": cid,
                "catalog_type": ctype,
                "evidence_state": ev_state,
                "catalog_courses": n_courses,
                "total_cases": total,
                "passed_cases": passed,
                "feasible_cases": feasible,
                "unsat_cases": unsat,
                "unknown_cases": unknown,
                "invalid_cases": invalid,
                "scenario_cases": scenario_cnt,
                "hard_constraint_violations": hv_total,
                "cross_curriculum_leaks": leak_total,
                "unknown_preserved_cases": unk_preserved,
                "pass_rate": f"{passed / total * 100:.1f}%",
            }
        )

    with OUT_BY_CURR.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(summary_rows[0].keys()))
        writer.writeheader()
        writer.writerows(summary_rows)

    total_all = len(case_rows)
    passed_all = sum(1 for r in case_rows if r["verdict"] == "PASS")
    print(f"D9/D10 OFFLINE EVAL: {passed_all}/{total_all} PASS across {len(summary_rows)} curricula")
    for s in summary_rows:
        print(
            f"  - {s['curriculum_id']} ({s['catalog_type']}, {s['evidence_state']}, {s['catalog_courses']} courses): "
            f"{s['passed_cases']}/{s['total_cases']} PASS, hard_violations={s['hard_constraint_violations']}, leaks={s['cross_curriculum_leaks']}"
        )
    return 0 if passed_all == total_all else 1


if __name__ == "__main__":
    raise SystemExit(run_eval())

"""Paired ablation of the goal signal on the project solver, using synthetic trials.

Run from the repository root with python -m eval.replay_personalization.
Inputs contain public curriculum keys and ranked course codes only.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from backend.app.business_http import DATA, TARGET_KEY, initialize_dev
from backend.app.db.connection import connect
from backend.app.planning_workflow import planning_workflow

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/integration/decision-evidence"


def replay(stimuli):
    catalog = next(c for c in json.loads((DATA/"curriculum_target.json").read_bytes())["curricula"]
                   if c["key"] == TARGET_KEY.model_dump(mode="json"))
    credits = {c["code"]: c["credits"] for c in catalog["courses"]}
    assert stimuli and len({r["trial"] for r in stimuli}) == len(stimuli)
    rows = []
    with TemporaryDirectory() as tmp:
        db_path = Path(tmp)/"synthetic.sqlite"
        initialize_dev(db_path, phase2=True)
        with connect(db_path) as db:
            for case in stimuli:
                order = case["codes"]
                assert case["key"] == catalog["key"] and order and len(set(order)) == len(order)
                assert all(code in credits for code in order)
                for variant, signal in (("no_goal", []), ("ranked", order), ("reversed", order[::-1])):
                    ctx = SimpleNamespace(curriculum=TARGET_KEY, student_id="workflow-demo",
                                          request_id="paired", effective_state=[])
                    intent = SimpleNamespace(source="qwen", intent_type="PLAN_CREATE")
                    state = {"goal.target_credits":15, "constraints.credit_bounds":{"max_credits":12},
                             "advice.goal_courses":signal}
                    plan = planning_workflow(db,ctx,intent,state)
                    assert plan.plan_candidates and not plan.is_simulated
                    for rank, candidate in enumerate(plan.plan_candidates,1):
                        codes = list(candidate.course_codes)
                        assert len(set(codes)) == len(codes)
                        assert sum(credits[c] for c in codes) == candidate.total_credits <= 12
                        rows.append(dict(trial=case["trial"], variant=variant, rank=rank,
                            credits=candidate.total_credits, courses=codes, truncated=plan.truncated,
                            unknown=candidate.has_unknown, hits=len(set(codes).intersection(order)),
                            first_included=order[0] in codes))
    return rows


if __name__ == "__main__":
    inputs = json.loads((EVIDENCE/"stimuli.json").read_bytes())
    print(json.dumps(replay(inputs), ensure_ascii=False, indent=2))

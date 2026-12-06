"""Run from an isolated member1 D3 checkout with the RC4 adapter and contract overlaid."""

import json
from pathlib import Path

from ai.adapters.to_v3 import project_to_v3
from ai.intent_parser import IntentParser
from ai.turn_context import TurnContext
from backend.app.chat_context import ChatContextBuilder
from backend.app.contracts.v3 import CurriculumKey, IntentResult, PlanVersion, StudentProfile
from backend.app.db.connection import connect
from backend.app.db.migration_runner import migrate
from backend.app.db.repository import CurriculumRepository, PlanRepository, SessionRepository, StudentRepository
from backend.app.db.transactions import transaction

SCOPE = dict(cohort=2024, major_code="DEMO-FIN", program_track="none",
             curriculum_id="fin-2024", curriculum_version="mock-v1")
MAPPED = dict(CREATE_PLAN="PLAN_CREATE", ADD_CONSTRAINT="PREFERENCE_UPDATE",
              REMOVE_CONSTRAINT="PREFERENCE_UPDATE", UPDATE_GOAL="PLAN_UPDATE",
              QUERY_CREDITS="CREDIT_AUDIT", SIMULATE_CHANGE="SCENARIO_SIMULATION")


def persisted_context():
    key = CurriculumKey.model_validate(SCOPE)
    with connect(":memory:") as db:
        migrate(db, demo=True)
        with transaction(db):
            curricula = CurriculumRepository(db)
            curricula.register_demo_track(key.major_code, key.program_track)
            curricula.add(key)
            StudentRepository(db).add(StudentProfile(
                student_id="s", cohort=key.cohort, major_code=key.major_code,
                program_track=key.program_track, curriculum=key,
            ))
            SessionRepository(db).add("s", "x")
            for version, status in ((1, "superseded"), (2, "draft")):
                PlanRepository(db).add("s", "x", PlanVersion(
                    student_id="s", curriculum=key, plan_id="synthetic-plan", version=version,
                    status=status, created_at="2026-01-01T00:00:00Z",
                ), simulated=False)
        return ChatContextBuilder(db).build(trusted_student_id="s", session_id="x", request_id="compat")


def verify():
    context = TurnContext.model_validate(dict(request_id="compat", student_id="s", session_id="x",
                                              curriculum=SCOPE, turn_index=3, state_version=1,
                                              current_plan_version=2, previous_plan_version=1))
    parser = IntentParser(mode="mock")
    server = persisted_context()
    count = 0
    for path in sorted(Path("ai/fixtures").glob("*.json")):
        fixture = json.loads(path.read_text(encoding="utf-8"))
        texts = [entry["text"] for entry in fixture.get("entries", ())]
        texts += [turn["user"] for script in fixture.get("scripts", ()) for turn in script["turns"]]
        for text in texts:
            try:
                result = parser.parse(text, context)
            except Exception as exc:
                if "Mock 样例里没有这句话" in str(exc):
                    continue
                raise
            native = result.model_dump(mode="json", exclude_none=True)
            projection = project_to_v3(result, context=server)
            public = IntentResult.model_validate(projection.payload)
            kind = MAPPED.get(native["operation"], native["operation"])
            assert public.intent_type == kind, text
            entities = dict(native.get("identity", {}))
            for name in ("identity_candidates", "goal", "course_references", "plan_version", "curriculum", "memory"):
                if name in native:
                    entities[name] = native[name]
            assert public.entities == entities, text
            for name in ("request_id", "source", "prompt_version", "error_code", "read_only", "requires_confirmation"):
                assert getattr(public, name) == getattr(result, name), (text, name)
            constraints = native["constraints"]
            if kind == "SCENARIO_SIMULATION":
                constraints = [{**item, "original_scope": item["scope"], "scope": "simulation"}
                               for item in constraints]
            assert [item.model_dump(exclude_none=True) for item in public.constraints] == constraints, text
            assert not public.state_delta, text
            plan_action = native["status"] == "ok" and kind in ("CONFIRM_PLAN", "ROLLBACK_PLAN")
            if plan_action:
                action = public.business_action
                assert action is not None and action.requires_confirmation, text
                assert (action.action, action.target_id, action.target_version) == (
                    kind, "synthetic-plan", native["plan_version"],
                ), text
                assert action.curriculum.model_dump() == SCOPE, text
            else:
                assert public.business_action is None, text
            assert projection.losses == [], (text, projection.losses)
            if result.clarification:
                assert public.clarification_info.model_dump() == native["clarification"], text
            elif native["status"] == "ok" and not plan_action and result.operation.is_lifecycle:
                assert public.clarification_info.reason == "TARGET_CONFIRMATION_REQUIRED", text
            else:
                assert not public.needs_clarification, text
            count += 1
            print(f"{count:02} {path.name} {kind} {text}")
    assert count == 44, count


if __name__ == "__main__":
    verify()

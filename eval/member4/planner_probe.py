"""Member 4 engineering evidence, executed from the member 3 runtime checkout."""
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import os

from fastapi.testclient import TestClient

from ai.agent_protocol import AgentModelResponse, ToolCall
from ai.provider import ModelResponse, ProviderConfig, QwenProvider
from backend.app import planning_workflow as workflow
from backend.app.business_http import TARGET_KEY, app, initialize_dev
from backend.app.chat_context import ChatContextBuilder
from backend.app.contracts.v3 import BusinessAction, IntentResult, Memory
from backend.app.db.connection import connect
from backend.app.db.repository import CurriculumRepository, MemoryRepository, SessionRepository
from backend.app.db.transactions import transaction
from backend.app.memory.lifecycle import MemoryLifecycle
from eval.run_agent_comparison import no_memory
from planning.contracts import Course, CurriculumContext, Offering, PrerequisiteRule
from planning.hard_rules import check_hard_constraints

STUDENT = "workflow-demo"
PREFERENCES = {"target_credits": 2, "avoid_early_class": True, "avoid_friday": True,
               "preferred_course_groups": ["通识课程"]}
SOLVE = workflow.solve


def capture(rows, request, catalog):
    result = SOLVE(request, catalog)
    rows.append(dict(
        status=result.status, simulated=result.is_simulated, truncated=result.truncated,
        curriculum=request.curriculum.model_dump(), curriculum_coverage=catalog.catalog_evidence_state,
        course_count=len(catalog.courses), offering_count=len(catalog.offerings),
        hard=request.hard_constraints.model_dump(), soft=request.soft_preferences.model_dump(),
        candidates=[dict(
            codes=c.course_codes, credits=c.total_credits,
            groups={course.course_code: {"group": course.course_group, "source": course.source_ref,
                                        "evidence": course.evidence_state, "simulated": course.is_simulated}
                    for course in catalog.courses if course.course_code in c.course_codes},
            checks={issue.code: issue.status for issue in c.hard_issues},
            detail=c.soft_score_detail.model_dump(),
        ) for c in result.candidates],
    ))
    if catalog.is_simulated:
        rows[-1]["excluded_checks"] = {
            code: {issue.code: issue.status for issue in check_hard_constraints([code], request, catalog)}
            for code in ("SYN-C", "SYN-D")
        }
    return result


def fixture():
    cid = TARGET_KEY.curriculum_id
    items = [("SYN-A", 3, "基础", [(1, 1, 2), (5, 5, 6)], []),
             ("SYN-B", 2, "通识课程", [(2, 3, 4)], []),
             ("SYN-C", 3, "通识课程", [(2, 5, 6)], ["SYN-A"]),
             ("SYN-D", 4, "通识课程", [(3, 5, 6)], [])]
    return CurriculumContext(
        curriculum=TARGET_KEY, catalog_evidence_state="VERIFIED", is_simulated=True,
        courses=[Course(course_code=code, course_name=code, credits=credits, course_group=group,
                        curriculum_id=cid, evidence_state="VERIFIED", source_ref="synthetic")
                 for code, credits, group, _, _ in items],
        prerequisites=[PrerequisiteRule(course_code=code, rule_id=code, required_courses=required,
                                        curriculum_id=cid, evidence_state="VERIFIED", source_ref="synthetic")
                       for code, _, _, _, required in items],
        offerings=[Offering(course_code=code, offering_id=code, curriculum_id=cid,
                            time_slots=[dict(day_of_week=d, start_period=s, end_period=e) for d, s, e in slots],
                            evidence_state="VERIFIED", source_ref="synthetic")
                   for code, _, _, slots, _ in items],
    )


def lifecycle(database):
    rows = []
    state = {"constraints.credit_bounds": {"min_credits": 2, "max_credits": 3}}
    catalog = fixture()

    def context(db, session, phase):
        return ChatContextBuilder(db).build(trusted_student_id=STUDENT, session_id=session, request_id=phase)

    def plan(db, session, phase, *, synthetic=True, overrides=None):
        ctx = context(db, session, phase)
        intent = IntentResult(intent_type="PLAN_CREATE", source="qwen", model="injected",
                              prompt_version="member4", request_id=phase)
        workflow.planning_workflow(db, ctx, intent, state | (overrides or {}),
                                   synthetic_catalog=catalog if synthetic else None)
        rows[-1].update(phase=phase, dataset="synthetic" if synthetic else "official", session=session,
                        version=ctx.state_version,
                        memory=[dict(row) for row in db.execute(
                            "SELECT memory_id, status FROM student_memory ORDER BY memory_id")])

    def authorize(db, session, action):
        for key in PREFERENCES:
            ctx = context(db, session, action)
            curriculum_fk = CurriculumRepository(db).find(TARGET_KEY)["id"]
            service = MemoryLifecycle(db)
            proposal = service.propose(BusinessAction(action=action, target_id=key, curriculum=TARGET_KEY),
                                       ctx, curriculum_fk)
            with transaction(db, immediate=True):
                assert service.execute(ctx, curriculum_fk, proposal, proposal["token"])

    with connect(database) as db, patch.object(workflow, "solve", side_effect=lambda r, c: capture(rows, r, c)):
        with transaction(db, immediate=True):
            SessionRepository(db).add(STUDENT, "first")
            for key, value in PREFERENCES.items():
                MemoryRepository(db).add(STUDENT, "first", Memory(
                    memory_id=key, student_id=STUDENT, category="long_term", status="pending", source="user",
                    content=json.dumps({"key": key, "params": {"value": value}}),
                    created_at="2026-01-01T00:00:00Z",
                ), simulated=False)
        plan(db, "first", "pending")
        authorize(db, "first", "CONFIRM_MEMORY")
        plan(db, "first", "confirmed")
        plan(db, "first", "official_confirmed", synthetic=False)
        plan(db, "first", "official_catalog_group", synthetic=False,
             overrides={"preferences.preferred_course_groups": ["专业课程"]})
        with transaction(db, immediate=True):
            SessionRepository(db).add(STUDENT, "restored")
    with connect(database) as db, patch.object(workflow, "solve", side_effect=lambda r, c: capture(rows, r, c)):
        plan(db, "restored", "restored")
        with patch.object(ChatContextBuilder, "build", no_memory(ChatContextBuilder.build)):
            plan(db, "restored", "ablated")
        plan(db, "restored", "temporary_override", overrides={
            "goal.target_credits": 3, "preferences.avoid_early_morning": False,
            "preferences.prefer_free_friday": False, "preferences.preferred_course_groups": [],
        })
        authorize(db, "restored", "DELETE_MEMORY")
        plan(db, "restored", "deleted")

    by_phase = {row["phase"]: row for row in rows}
    pending, confirmed = by_phase["pending"], by_phase["confirmed"]
    assert len(pending["candidates"]) == 2
    assert [c["codes"] for c in pending["candidates"]] == [["SYN-A"], ["SYN-B"]]
    assert [c["codes"] for c in confirmed["candidates"]] == [["SYN-B"], ["SYN-A"]]
    assert [c["detail"]["total_score"] for c in confirmed["candidates"]] == [100, 46.25]
    assert by_phase["restored"]["candidates"] == confirmed["candidates"]
    for phase in ("ablated", "deleted"):
        assert by_phase[phase]["candidates"] == pending["candidates"]
        assert by_phase[phase]["soft"] == pending["soft"]
    override = by_phase["temporary_override"]
    assert override["soft"] == dict(target_credits=3, avoid_early_morning=False,
                                   prefer_free_friday=False, preferred_course_groups=[])
    assert all(c["checks"] and set(c["checks"].values()) == {"PASS"} for c in confirmed["candidates"])
    assert confirmed["excluded_checks"]["SYN-C"]["PREREQUISITE_MET"] == "FAIL"
    assert confirmed["excluded_checks"]["SYN-D"]["CREDIT_BOUNDS"] == "FAIL"
    group = by_phase["official_catalog_group"]
    assert group["candidates"] and all(c["detail"]["item_scores"]["PREFERRED_COURSE_GROUPS"] == 100
                                       for c in group["candidates"])
    official = by_phase["official_confirmed"]
    assert official["offering_count"] == 0 and official["candidates"]
    assert all({"AVOID_EARLY_MORNING", "FREE_FRIDAY_AFTERNOON"} <= c["detail"]["neutral_scored_items"].keys()
               for c in official["candidates"])
    return rows


def native(database):
    rows, calls = [], []

    def provider(self, messages, *, request_id, **kwargs):
        if not any(message["role"] == "tool" for message in messages) and "三学分" in messages[1]["content"]:
            args = {"target_credits": 3, "min_credits": 2, "max_credits": 4}
            calls.append({"tool": "plan_semester", "args": args})
            return AgentModelResponse(None, (ToolCall("member4", "plan_semester", args),),
                                      request_id, "injected", None, None, 1)
        return AgentModelResponse("请核对资料中的未知项。", (), request_id, "injected", None, None, 1)

    def review(self, messages, *, request_id, **kwargs):
        return ModelResponse('{"keep":[0]}', request_id, "injected", "qwen", "")

    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, dict(
            PATHPILOT_DEV_DB=str(database), PATHPILOT_DEV_TOKEN="x" * 32,
            PATHPILOT_IDENTITY_MODE="isolated-dev", PATHPILOT_AI_MODE="qwen", PATHPILOT_AGENT_PROTOCOL="native",
        )))
        stack.enter_context(patch.object(ProviderConfig, "from_env", return_value=ProviderConfig(
            "http://unused", "injected", "fake")))
        stack.enter_context(patch.object(QwenProvider, "chat_tools", provider))
        stack.enter_context(patch.object(QwenProvider, "chat_json", review))
        stack.enter_context(patch.object(workflow, "solve", side_effect=lambda r, c: capture(rows, r, c)))
        client = stack.enter_context(TestClient(app, headers={
            "Authorization": "Bearer " + "x" * 32, "X-State-Version": "0",
        }))
        session = client.post("/sessions").json()["session_id"]
        knowledge = client.post("/chat/turn", json=dict(session_id=session, message="二叉树的高度怎么定义？"))
        assert knowledge.status_code == 200 and knowledge.json()["planning"] is None and not rows and not calls
        draft = client.post("/chat/turn", json=dict(
            session_id=session, message="草拟一份课表，三学分左右，硬性限制两到四学分。"))
        assert draft.status_code == 200, draft.text
        assert len(rows) == len(calls) == 1 and rows[0]["candidates"]
        assert rows[0]["hard"]["credit_bounds_is_hard"] and rows[0]["soft"]["target_credits"] == 3
        assert all(2 <= c["credits"] <= 4 and c["checks"]["TIME_CONFLICT"] == "UNKNOWN"
                   for c in rows[0]["candidates"])
        return dict(model="injected native response", knowledge=dict(http=knowledge.status_code, planner_calls=0),
                    draft=dict(http=draft.status_code, **calls[0], solver=rows[0]))


if __name__ == "__main__":
    with TemporaryDirectory() as root:
        db = Path(root) / "member4.sqlite"
        initialize_dev(db, phase2=True, cohort=2024)
        evidence = dict(native=native(db), lifecycle=lifecycle(db))
        print(json.dumps(evidence, ensure_ascii=False, indent=2))

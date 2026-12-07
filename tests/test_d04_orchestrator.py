import pytest

from backend.app.chat_context import ChatContextBuilder
from backend.app.contracts.v3 import IntentResult
from backend.app.conversation import ConversationRepository
from backend.app.db.connection import ConflictError, ScopeError, connect
from backend.app.db.migration_runner import migrate, migrate_conversation
from backend.app.db.seed_demo import DEMO_KEYS, seed_demo
from backend.app.orchestrator import AgentOrchestrator

KEY = DEMO_KEYS[0]


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "d04.sqlite"
    with connect(path) as db:
        migrate(db, demo=True)
        assert migrate_conversation(db)
        assert not migrate_conversation(db)
        seed_demo(db)
    return path


def parsed(context, **fields):
    return IntentResult(source="mock", prompt_version="test", request_id=context.request_id,
                        **fields)


def test_switch_recovers_from_sqlite_without_changing_student(database):
    def parse(message, context):
        if message == "开始":
            assert not context.recent_turns
            return parsed(context, intent_type="SWITCH_CURRICULUM", needs_clarification=True,
                          clarification_question="哪个年级？", entities={
                              "major_name": "样例专业", "program_track": "none",
                              "curriculum_version": "v2",
                          }, clarification_info={"reason": "CURRICULUM_TARGET_UNRESOLVED",
                                                 "question": "哪个年级？"})
        assert context.pending_clarification.field == "cohort"
        assert [turn.text for turn in context.recent_turns][0] == "开始"
        return parsed(context, intent_type="CLARIFY", needs_clarification=True,
                      clarification_question="继续匹配", entities={"cohort": 2024, "major_code": "wrong"})

    for message in ("开始", "2024级"):
        with connect(database) as db:
            agent = AgentOrchestrator(db, parse, major_aliases={(2024, "样例专业"): "SIM-A"})
            response = agent.turn(trusted_student_id="sim-a", session_id="sim-s1",
                                  message=message, expected_state_version=0)
            if message == "开始":
                assert response.status == "clarify"
            else:
                assert response.intent.business_action.curriculum == DEMO_KEYS[-1]
                _, _, _, pending = ConversationRepository(db).get("sim-a", "sim-s1", 1)
                assert pending is None
            context = ChatContextBuilder(db).build(trusted_student_id="sim-a", session_id="sim-s1",
                                                   request_id="readback")
            assert context.curriculum == KEY and context.state_version == 0
            assert context.current_plan is None and context.previous_plan is None


def test_six_persisted_turns_and_version_guard(database):
    actions = [
        ("ADD", "goal.target_credits", 12), ("ADD", "preferences.prefer_free_friday", True),
        ("UPDATE", "goal.target_credits", 15), ("REMOVE", "preferences.prefer_free_friday", None),
    ]

    def parse(message, context):
        index = int(message)
        assert context.turn_index == index
        assert len(context.recent_turns) == min(index * 2, 8)
        if index >= len(actions):
            return parsed(context, intent_type="SCENARIO_SIMULATION", read_only=True)
        operation, target, value = actions[index]
        return parsed(context, intent_type="PLAN_UPDATE", state_delta=[
            dict(operation=operation, target=target, value=value, expected_version=context.state_version),
        ])

    for index in range(6):
        with connect(database) as db:
            agent = AgentOrchestrator(db, parse)
            response = agent.turn(trusted_student_id="sim-a", session_id="sim-s1",
                                  message=str(index), expected_state_version=min(index, 4))
            assert response.status == "ok"
            revision, state, _, _ = ConversationRepository(db).get("sim-a", "sim-s1", 1)
            assert revision == index + 1
            if index == 2:
                assert state == {"goal.target_credits": 15, "preferences.prefer_free_friday": True}
            if index >= 3:
                assert state == {"goal.target_credits": 15}
            with pytest.raises(ConflictError):
                agent.turn(trusted_student_id="sim-a", session_id="sim-s1",
                           message=str(index), expected_state_version=99)
            with pytest.raises(ScopeError):
                agent.turn(trusted_student_id="sim-b", session_id="sim-s1",
                           message=str(index), expected_state_version=0)


def test_six_turns_with_member1_mock_parser(database):
    from ai.intent_parser import IntentParser, MockTable
    from backend.app.intent_gateway import MockIntentGateway

    entries = [
        {"text": "学分改为12", "intent": {"operation": "UPDATE_GOAL",
                                        "goal": {"target_credits": 12, "partial": True}}},
        {"text": "学分改为15", "intent": {"operation": "UPDATE_GOAL",
                                        "goal": {"target_credits": 15, "partial": True}}},
        {"text": "切换样例专业", "intent": {"operation": "SWITCH_CURRICULUM", "identity": {
            "major_name": "样例专业", "program_track": "none",
        }}},
        {"text": "2024级", "intent": {"operation": "PROFILE_SETUP", "identity": {"cohort": 2024}}},
        {"text": "再次查询学分", "intent": {"operation": "QUERY_CREDITS"}},
        {"text": "查询学分", "intent": {"operation": "QUERY_CREDITS"}},
    ]
    gateway = MockIntentGateway(IntentParser(mode="mock", table=MockTable(entries)))
    versions = [0, 1, 2, 2, 2, 2]
    for index, entry in enumerate(entries):
        with connect(database) as db:
            agent = AgentOrchestrator(db, gateway, major_aliases={(2024, "样例专业"): "SIM-B"})
            response = agent.turn(trusted_student_id="sim-a", session_id="sim-s1",
                                  message=entry["text"], expected_state_version=versions[index])
            revision, state, _, _ = ConversationRepository(db).get("sim-a", "sim-s1", 1)
            assert revision == index + 1
            assert state["goal.target_credits"] == (12 if index == 0 else 15)
            if index == 2:
                assert response.status == "clarify"

            if index == 3:
                assert response.intent.business_action.curriculum == DEMO_KEYS[2]


def test_second_connection_conflict_rolls_back_entire_turn(database):
    def parse(message, context):
        with connect(database) as competing:
            competing.execute("UPDATE students SET state_version=1 WHERE student_id='sim-a'")
            competing.commit()
        return parsed(context, intent_type="PLAN_UPDATE", state_delta=[
            dict(operation="ADD", target="goal.target_credits", value=12, expected_version=0),
        ])

    with connect(database) as db:
        with pytest.raises(ConflictError):
            AgentOrchestrator(db, parse).turn(trusted_student_id="sim-a", session_id="sim-s1",
                                              message="变更", expected_state_version=0)
        assert ConversationRepository(db).get("sim-a", "sim-s1", 1) == (0, {}, [], None)


def test_cancel_switch_uses_server_command(database):
    def parse(message, context):
        assert message == "开始"
        return parsed(context, intent_type="SWITCH_CURRICULUM", needs_clarification=True,
                      clarification_question="哪个年级？", entities={"major_code": "SIM-B"})

    with connect(database) as db:
        agent = AgentOrchestrator(db, parse)
        arguments = dict(trusted_student_id="sim-a", session_id="sim-s1", expected_state_version=0)
        assert agent.turn(**arguments, message="开始").status == "clarify"
        assert agent.turn(**arguments, message="取消切换").source == "system"
        assert ConversationRepository(db).get("sim-a", "sim-s1", 1)[3] is None

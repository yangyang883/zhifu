import json

import pytest

from ai.intent_parser import IntentParser, MockTable
from backend.app.chat_context import ChatContextBuilder
from backend.app.contracts.v3 import Memory
from backend.app.conversation import ConversationRepository
from backend.app.db.connection import ConflictError, ScopeError, connect
from backend.app.db.migration_runner import migrate, migrate_conversation, migrate_memory_lifecycle
from backend.app.db.repository import MemoryRepository, SessionRepository
from backend.app.db.seed_demo import seed_demo
from backend.app.db.transactions import transaction
from backend.app.intent_gateway import MockIntentGateway
from backend.app.orchestrator import AgentOrchestrator


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "d05.sqlite"
    with connect(path) as db:
        migrate(db, demo=True)
        migrate_conversation(db)
        seed_demo(db)
        assert migrate_memory_lifecycle(db)
        assert not migrate_memory_lifecycle(db)
    return path


def add(db, identifier, value, *, simulated=False):
    with transaction(db, immediate=True):
        MemoryRepository(db).add("sim-a", "sim-s1", Memory(
            memory_id=identifier, student_id="sim-a", category="long_term",
            content=json.dumps({"key": "avoid_early_class", "params": {"value": value}}),
            status="pending", source="user", created_at="2026-01-01T00:00:00Z",
        ), simulated=simulated)


def gateway_for(*identifiers):
    rows = [{"text": "查学分", "intent": {"operation": "QUERY_CREDITS"}},
            {"text": "请规划下学期", "intent": {"operation": "CREATE_PLAN"}},
            {"text": "以后都想避开早八", "intent": {"operation": "ADD_CONSTRAINT",
                 "constraints": [{"key": "avoid_early_class", "action": "add",
                                  "scope": "long_term", "params": {}}]}}]
    for identifier in identifiers:
        for word, action in (("确认偏好", "CONFIRM_MEMORY"), ("删除偏好", "DELETE_MEMORY")):
            rows.append({"text": word + identifier,
                         "intent": {"operation": action, "memory_id": identifier, "requires_confirmation": True,
                                    "memory": {"key": "avoid_early_class", "value": "Avoid early class"}}})
    return MockIntentGateway(IntentParser(mode="mock", table=MockTable(rows)))


def scope(session="sim-s1"):
    return dict(trusted_student_id="sim-a", session_id=session)


def turn(db, gateway, text, version, session="sim-s1"):
    return AgentOrchestrator(db, gateway).turn(**scope(session), message=text,
                                              expected_state_version=version)


def token(db, session="sim-s1"):
    return ConversationRepository(db).get("sim-a", session, 1)[3]["token"]


def preferences(db, session="sim-s1"):
    ctx = ChatContextBuilder(db).build(**scope(session), request_id="readback")
    return [(item.key, item.params) for item in ctx.effective_state if item.scope == "long_term"]


def test_mock_candidate_is_deduplicated_and_cannot_be_confirmed(database):
    with connect(database) as db:
        gateway = gateway_for()
        first = turn(db, gateway, "以后都想避开早八", 0)
        candidate, = first.memory_candidates
        assert candidate.status == "pending"
        assert not turn(db, gateway, "以后都想避开早八", 0).memory_candidates
        assert preferences(db) == []
        gateway = gateway_for(candidate.memory_id)
        with pytest.raises(ScopeError):
            turn(db, gateway, "确认偏好" + candidate.memory_id, 0)


def test_six_turns_with_mock_proposals_and_trusted_record(database):
    parser = gateway_for("preference")
    parsed = []

    def gateway(message, context):
        native, public = parser(message, context)
        parsed.append(native.model_dump(mode="json"))
        return native, public

    def record(db, message, response, session="sim-s1"):
        context = ChatContextBuilder(db).build(**scope(session), request_id="evidence")
        print(json.dumps({
            "input": message, "native_ai": parsed.pop() if parsed else None,
            "business_action": (response.intent.business_action.model_dump(mode="json")
                                if response.intent and response.intent.business_action else None),
            "response": "proposal" if response.intent and response.intent.business_action
                        else response.message,
            "session": session, "version": context.state_version,
            "memory_status": MemoryRepository(db).get("sim-a", "preference")["status"],
            "effective_preferences": preferences(db, session),
        }, ensure_ascii=False))
    with connect(database) as db:
        add(db, "preference", True)
        assert preferences(db) == []
        response = turn(db, gateway, "确认偏好preference", 0)
        assert response.intent.business_action.target_id == "preference"
        record(db, "确认偏好preference", response)
        confirmation = token(db)
        assert MemoryRepository(db).get("sim-a", "preference")["status"] == "pending"
        response = turn(db, gateway, "确认 " + confirmation, 0)
        assert response.message == "记忆已确认。"
        record(db, "确认 [redacted]", response)
        assert turn(db, gateway, "确认 " + confirmation, 0).message == "该记忆操作已处理。"
    with connect(database) as db:
        with transaction(db):
            SessionRepository(db).add("sim-a", "new")
        observations = []

        def inspect(message, context):
            observations.extend(context.effective_state)
            return gateway(message, context)

        for text, intent_type in (("查学分", "CREDIT_AUDIT"), ("请规划下学期", "PLAN_CREATE")):
            response = turn(db, inspect, text, 1, "new")
            assert response.intent.intent_type == intent_type
            record(db, text, response, "new")
        assert all(item.scope == "long_term" for item in observations)
        assert len(observations) == 2
        response = turn(db, gateway, "删除偏好preference", 1, "new")
        assert response.intent.business_action.action == "DELETE_MEMORY"
        record(db, "删除偏好preference", response, "new")
        deletion = token(db, "new")
        with pytest.raises(ScopeError):
            turn(db, gateway, "确认 " + deletion, 1)
        response = turn(db, gateway, "确认 " + deletion, 1, "new")
        record(db, "确认 [redacted]", response, "new")
        assert turn(db, gateway, "确认 " + deletion, 1, "new").message == "该记忆操作已处理。"
        assert preferences(db, "new") == []
        assert preferences(db) == []
    with connect(database) as db:
        assert MemoryRepository(db).get("sim-a", "preference")["status"] == "deleted"
        assert preferences(db, "new") == []


def test_conflict_stays_pending_and_failed_history_write_rolls_back(database):
    gateway = gateway_for("old", "new")
    with connect(database) as db:
        add(db, "old", True)
        turn(db, gateway, "确认偏好old", 0)
        turn(db, gateway, "确认 " + token(db), 0)
        add(db, "new", False)
        turn(db, gateway, "确认偏好new", 1)
        authorization = token(db)
        assert preferences(db) == [("avoid_early_class", {"value": True})]
        db.execute("""CREATE TRIGGER fail_history BEFORE UPDATE ON chat_turn_state
                      BEGIN SELECT RAISE(ABORT,'test'); END""")
        with pytest.raises(ConflictError):
            turn(db, gateway, "确认 " + authorization, 1)
        assert preferences(db) == [("avoid_early_class", {"value": True})]
        assert MemoryRepository(db).get("sim-a", "new")["status"] == "pending"
        assert token(db) == authorization
        db.execute("DROP TRIGGER fail_history")
        turn(db, gateway, "确认 " + authorization, 1)
        assert preferences(db) == [("avoid_early_class", {"value": False})]
        assert MemoryRepository(db).get("sim-a", "old")["status"] == "deleted"


def test_stale_object_and_unissued_token_rejected(database):
    gateway = gateway_for("preference")
    with connect(database) as db:
        add(db, "preference", True)
        with pytest.raises(ScopeError):
            turn(db, gateway, "确认 missing", 0)
        turn(db, gateway, "删除偏好preference", 0)
        deletion = token(db)
        with connect(database) as competing:
            with transaction(competing, immediate=True):
                competing.execute("UPDATE student_memory SET revision=revision+1 WHERE memory_id='preference'")
        with pytest.raises(ConflictError):
            turn(db, gateway, "确认 " + deletion, 0)
        assert MemoryRepository(db).get("sim-a", "preference")["status"] == "pending"


@pytest.mark.parametrize("scenario", ["local_state", "memory_simulation", "two_students"])
def test_d04_six_turn_matrix(database, scenario):
    read = {"operation": "QUERY_CREDITS"}
    goal = lambda value: {"operation": "UPDATE_GOAL", "goal": {"target_credits": value, "partial": True}}
    constraint = lambda operation, action, scope: {
        "operation": operation, "constraints": [
            {"key": "avoid_early_class", "action": action, "scope": scope, "params": {}},
        ],
    }
    simulate = {"operation": "SIMULATE_CHANGE", "read_only": True}
    actions = {
        "local_state": [goal(12), constraint("ADD_CONSTRAINT", "add", "current_plan"), goal(15),
                        constraint("REMOVE_CONSTRAINT", "remove", "current_plan"), read, read],
        "memory_simulation": [constraint("ADD_CONSTRAINT", "add", "long_term"), read, simulate,
                              constraint("ADD_CONSTRAINT", "add", "current_plan"), simulate, read],
        "two_students": [read, read, goal(10), read, goal(12), read],
    }[scenario]
    mock = MockIntentGateway(IntentParser(mode="mock", table=MockTable([
        {"text": f"联调第 {index} 轮", "intent": action} for index, action in enumerate(actions)
    ])))
    versions = {
        "local_state": [0, 1, 2, 3, 4, 4],
        "memory_simulation": [0, 0, 0, 0, 1, 1],
        "two_students": [0, 0, 0, 0, 1, 2],
    }[scenario]
    for index in range(6):
        with connect(database) as db:
            identity = (dict(trusted_student_id="sim-b", session_id="sim-s2")
                        if scenario == "two_students" and index in (1, 3) else scope())

            def parse(message, context):
                assert all(turn.student_id == identity["trusted_student_id"] for turn in context.recent_turns)
                return mock(message, context)

            agent = AgentOrchestrator(db, parse)
            text = f"联调第 {index} 轮"
            response = agent.turn(**identity, message=text, expected_state_version=versions[index])
            if identity["trusted_student_id"] == "sim-b":
                assert response.status == "clarify"
                _, state, history, _ = ConversationRepository(db).get("sim-b", "sim-s2", None)
                assert not state
            else:
                _, state, history, _ = ConversationRepository(db).get("sim-a", "sim-s1", 1)
                assert response.status == "ok"
            assert history[-2]["text"] == text
            if scenario == "local_state" and index == 2:
                assert state == {"goal.target_credits": 15, "constraints.avoid_early_class": {}}
            if scenario == "local_state" and index >= 3:
                assert state == {"goal.target_credits": 15}
            if scenario == "memory_simulation":
                assert preferences(db) == []
                assert state == ({} if index < 3 else {"constraints.avoid_early_class": {}})
            if scenario == "two_students" and index == 4:
                with pytest.raises(ConflictError):
                    agent.turn(**identity, message=text, expected_state_version=0)
                assert ConversationRepository(db).get("sim-a", "sim-s1", 1)[1] == state


def test_two_connections_deduplicate_same_preference(database):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    with connect(database) as db:
        with transaction(db):
            SessionRepository(db).add("sim-a", "new")
    barrier = Barrier(2)

    def create(session):
        with connect(database) as db:
            gateway = gateway_for()

            def parse(message, context):
                result = gateway(message, context)
                barrier.wait(timeout=5)
                return result

            return turn(db, parse, "以后都想避开早八", 0, session)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(create, ("sim-s1", "new")))
    assert sum(len(result.memory_candidates) for result in results) == 1


def test_expired_authorization_and_student_scope(database, monkeypatch):
    gateway = gateway_for("preference")
    with connect(database) as db:
        add(db, "preference", True)
        assert preferences(db, "sim-s1") == []
        with pytest.raises(ScopeError):
            AgentOrchestrator(db, gateway).turn(
                trusted_student_id="sim-b", session_id="sim-s1",
                message="删除偏好preference", expected_state_version=0,
            )
        turn(db, gateway, "删除偏好preference", 0)
        deletion = token(db)
        monkeypatch.setattr("backend.app.conversation.time", lambda: float("inf"))
        with pytest.raises(ScopeError):
            turn(db, gateway, "确认 " + deletion, 0)
        assert MemoryRepository(db).get("sim-a", "preference")["status"] == "pending"

"""RC4 business HTTP entry point with an explicitly isolated test identity."""
import os
from functools import partial
from pathlib import Path
from secrets import compare_digest
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from ai.errors import AIError
from ai.intent_parser import IntentParser, MockTable

from .contracts.v3 import ChatTurnRequest, ChatTurnResponse, ErrorDetail, StudentProfile
from .db.connection import ConflictError, ScopeError, connect
from .db.migration_runner import migrate, migrate_conversation, migrate_memory_lifecycle
from .db.repository import CurriculumRepository, SessionRepository, StudentRepository
from .db.transactions import transaction
from .error_mapping import public_failure
from .intent_gateway import MockIntentGateway
from .orchestrator import AgentOrchestrator
from .planning_workflow import demo_catalog, planning_workflow

app = FastAPI(title="PathPilot", version="3.0.0")


def development_identity(request):
    token = os.environ.get("PATHPILOT_DEV_TOKEN", "")
    database = os.environ.get("PATHPILOT_DEV_DB", "")
    if os.environ.get("PATHPILOT_IDENTITY_MODE") != "isolated-dev" or not database or len(token) < 32:
        raise HTTPException(503, "Trusted identity is unavailable")
    if not compare_digest(request.headers.get("authorization", "").encode(), b"Bearer " + token.encode()):
        raise HTTPException(401, "Development bearer token required")
    return Path(database), "workflow-demo"


def initialize_dev(database):
    key = demo_catalog().curriculum
    with connect(database) as db:
        migrate(db, demo=True)
        migrate_conversation(db)
        migrate_memory_lifecycle(db)
        with transaction(db, immediate=True):
            curricula = CurriculumRepository(db)
            if curricula.find(key) is None:
                curricula.register_demo_track(key.major_code, key.program_track)
                curricula.add(key)
            students = StudentRepository(db)
            if students.get("workflow-demo") is None:
                students.add(StudentProfile(student_id="workflow-demo", cohort=key.cohort,
                                            major_code=key.major_code, program_track=key.program_track,
                                            curriculum=key))


@app.get("/health")
def health():
    return {"status": "ok", "contract_version": "v3", "service": "PathPilot"}


@app.get("/curricula")
def curricula(request: Request):
    development_identity(request)
    return [demo_catalog().curriculum]


@app.post("/sessions", status_code=201)
def create_session(request: Request):
    database, student = development_identity(request)
    session_id = uuid4().hex
    with connect(database) as db, transaction(db, immediate=True):
        SessionRepository(db).add(student, session_id)
        version = StudentRepository(db).get(student)["state_version"]
    return {"session_id": session_id, "state_version": version}


@app.get("/sessions/{session_id}")
def read_session(session_id: str, request: Request):
    database, student = development_identity(request)
    with connect(database) as db:
        if SessionRepository(db).get(student, session_id) is None:
            raise HTTPException(403, "Session unavailable")
        version = StudentRepository(db).get(student)["state_version"]
    return {"session_id": session_id, "state_version": version}


@app.post("/chat/turn", response_model=ChatTurnResponse)
def chat_turn(turn: ChatTurnRequest, request: Request):
    database, student = development_identity(request)
    version = request.headers.get("x-state-version", "")
    if not turn.session_id or not version.isascii() or not version.isdecimal() or len(version) > 18:
        raise HTTPException(422, "session_id and X-State-Version are required")
    catalog = demo_catalog()
    if turn.curriculum is not None and any(
        getattr(catalog.curriculum, field) != value
        for field, value in turn.curriculum.model_dump(exclude_none=True).items()
    ):
        raise HTTPException(403, "Requested curriculum does not match this session")
    parser = IntentParser(mode="mock", table=MockTable([
        {"text": "请规划下学期", "intent": {"operation": "CREATE_PLAN"}},
        {"text": "查学分", "intent": {"operation": "QUERY_CREDITS"}},
    ]))
    try:
        with connect(database) as db:
            service = AgentOrchestrator(db, MockIntentGateway(parser),
                                       planning=partial(planning_workflow, synthetic_catalog=catalog))
            return service.turn(trusted_student_id=student, session_id=turn.session_id,
                                message=turn.message, expected_state_version=int(version))
    except (ScopeError, ConflictError) as exc:
        status, code = (403, "FORBIDDEN") if isinstance(exc, ScopeError) else (409, "STATE_VERSION_CONFLICT")
        response = ChatTurnResponse(request_id=uuid4().hex, status="error", curriculum=None,
                                    coverage="PENDING", source="system", message="请求作用域或版本冲突。",
                                    error=ErrorDetail(code=code, message="请确认会话和状态版本。"))
    except AIError as exc:
        status, response = public_failure(exc.code, uuid4().hex)
    return JSONResponse(status_code=status, content=response.model_dump(mode="json"))


if __name__ == "__main__":
    import argparse

    args = argparse.ArgumentParser(description="Initialize a synthetic workflow database")
    args.add_argument("--db", type=Path, required=True)
    initialize_dev(args.parse_args().db)

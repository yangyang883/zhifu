"""RC4 business HTTP entry point with an explicitly isolated test identity."""
import hashlib
import json
import logging
import os
from contextlib import ExitStack
from functools import partial
from pathlib import Path
from secrets import compare_digest
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from ai.errors import AIError
from ai.intent_parser import IntentParser, MockTable
from ai.provider import ProviderConfig, QwenProvider

from .academic_agent import AcademicAgent
from .audit_workflow import DATA, load_supplement
from .catalog_activation import activate_catalog, approved_catalog, migrate_catalog_activation, catalog_binding_status
from .contracts.v3 import ChatTurnRequest, ChatTurnResponse, CurriculumKey, ErrorDetail, StudentProfile
from .db.importer import import_bundle
from .db.connection import ConflictError, ScopeError, connect
from .db.migration_runner import migrate, migrate_conversation, migrate_memory_lifecycle
from .db.repository import CurriculumRepository, SessionRepository, StudentRepository
from .db.transactions import transaction
from .error_mapping import public_failure
from .formal_actions import migrate_formal_actions
from .intent_gateway import IntentGateway
from .native_runtime import NativeAcademicAgent
from .turn_stream import stream_turn
from .official_references import seed_official_references
from .orchestrator import AgentOrchestrator
from .planning_workflow import demo_catalog, planning_workflow
from .session_board import SessionReference, SessionState, migrate_board, read_board, save_result
from .personal_workspace import migrate_personal_workspace, personal_router
from .plan_candidates import PlanIneligible, migrate_candidates

app = FastAPI(title="PathPilot", version="3.0.0")
if os.getenv("PATHPILOT_LOG_AGENT_TRACE") == "1":
    trace_logger = logging.getLogger("backend.app")
    trace_handler = logging.StreamHandler()
    trace_handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(message)s"))
    trace_logger.addHandler(trace_handler)
    trace_logger.setLevel(logging.INFO)


def development_identity(request):
    token = os.environ.get("PATHPILOT_DEV_TOKEN", "")
    database = os.environ.get("PATHPILOT_DEV_DB", "")
    if os.environ.get("PATHPILOT_IDENTITY_MODE") != "isolated-dev" or not database or len(token) < 32:
        raise HTTPException(503, "Trusted identity is unavailable")
    if not compare_digest(request.headers.get("authorization", "").encode(), b"Bearer " + token.encode()):
        raise HTTPException(401, "Development bearer token required")
    workspace = request.headers.get("x-local-workspace", "")
    if not workspace:
        return Path(database), "workflow-demo"
    if os.getenv("PATHPILOT_LOCAL_WORKSPACES") == "1":
        with connect(Path(database)) as db:
            allowed = {hashlib.sha256(encoded.encode()).hexdigest()[:16] for encoded in approved_catalog()}
            if workspace in allowed and StudentRepository(db).get("local-" + workspace):
                return Path(database), "local-" + workspace
    raise HTTPException(403, "本机档案不可用，请重新选择")


def local_options(db, provision=False):
    # Isolated local profiles only. Never accept a student ID from the browser.
    students = StudentRepository(db)
    catalog = CurriculumRepository(db)
    base = students.get("workflow-demo")
    names = {CurriculumKey.model_validate(r["key"]).curriculum_id:r["major_name"]
             for r in json.loads((DATA/"curriculum_target.json").read_bytes())["curricula"]}
    for encoded in approved_catalog():
        key = CurriculumKey.model_validate_json(encoded)
        row = catalog.find(key)
        if provision:
            if row is None:
                catalog.register_demo_track(key.major_code, key.program_track)
                catalog.add(key)
                row = catalog.find(key)
            activate_catalog(db,key)
        if row is None:
            continue
        primary = row["id"] == base["curriculum_fk"]
        slug = "" if primary else hashlib.sha256(encoded.encode()).hexdigest()[:16]
        student = "workflow-demo" if primary else "local-" + slug
        if provision and students.get(student) is None:
            students.add(StudentProfile(student_id=student, cohort=key.cohort, major_code=key.major_code,
                                        program_track=key.program_track, curriculum=key))
        profile = students.get(student)
        if (profile and profile["curriculum_fk"] == row["id"]
                and catalog_binding_status(db, key, row["id"]) is True):
            yield {"workspace":slug, "name":names[key.curriculum_id], "key":key}


def provision_local():
    with connect(Path(os.environ["PATHPILOT_DEV_DB"])) as db, transaction(db, immediate=True):
        list(local_options(db, provision=True))


@app.get("/local-workspaces", include_in_schema=False)
def workspace_options(request:Request):
    database, _ = development_identity(request)
    with connect(database) as db:
        return selectable_workspaces(db)


def selectable_workspaces(db):
    return list(local_options(db)) if os.getenv("PATHPILOT_LOCAL_WORKSPACES") == "1" else []


app.include_router(personal_router(development_identity, selectable_workspaces))


TARGET_KEY = CurriculumKey(cohort=2024, major_code="080910T", program_track="none",
                           curriculum_id="uibe-2024-080910T-none", curriculum_version="1")


def initialize_dev(database, *, phase2=False, cohort=2024):
    key = (TARGET_KEY.model_copy(update={"cohort": cohort, "curriculum_id": f"uibe-{cohort}-080910T-none"})
           if phase2 else demo_catalog().curriculum)
    with connect(database) as db:
        migrate(db, demo=True)
        migrate_conversation(db)
        migrate_memory_lifecycle(db)
        migrate_candidates(db)
        migrate_catalog_activation(db)
        migrate_board(db)
        migrate_formal_actions(db)
        migrate_personal_workspace(db)
        if phase2:
            load_supplement()
            import_bundle(db, DATA / "curriculum_target.json", DATA / "curriculum-source", apply=True)
            seed_official_references(db)
        with transaction(db, immediate=True):
            curricula = CurriculumRepository(db)
            if curricula.find(key) is None:
                curricula.register_demo_track(key.major_code, key.program_track)
                curricula.add(key)
            if phase2:
                for encoded in approved_catalog():
                    target = CurriculumKey.model_validate_json(encoded)
                    if target.cohort == key.cohort:
                        if curricula.find(target) is None:
                            curricula.register_demo_track(target.major_code, target.program_track)
                            curricula.add(target)
                        activate_catalog(db, target)
            students = StudentRepository(db)
            existing = students.get("workflow-demo")
            if existing is not None and existing["cohort"] != key.cohort:
                raise ScopeError("Use a different development database for this cohort")
            if existing is None:
                students.add(StudentProfile(student_id="workflow-demo", cohort=key.cohort,
                                            major_code=key.major_code, program_track=key.program_track,
                                            curriculum=key))


@app.get("/health")
def health():
    return {"status": "ok", "contract_version": "v3", "service": "PathPilot"}


@app.get("/curricula", response_model=list[CurriculumKey])
def curricula(request: Request):
    database, student = development_identity(request)
    with connect(database) as db:
        row = db.execute("""SELECT c.* FROM curricula c JOIN students s
                            ON c.id=s.curriculum_fk WHERE s.student_id=?""", (student,)).fetchone()
    if row is None:
        raise HTTPException(503, "Development database is not initialized")
    return [CurriculumKey.model_validate({field: row[field] for field in CurriculumKey.model_fields})]


@app.post("/sessions", status_code=201, response_model=SessionReference)
def create_session(request: Request):
    database, student = development_identity(request)
    session_id = uuid4().hex
    with connect(database) as db, transaction(db, immediate=True):
        SessionRepository(db).add(student, session_id)
        version = StudentRepository(db).get(student)["state_version"]
    return {"session_id": session_id, "state_version": version}


@app.get("/sessions/{session_id}", response_model=SessionState)
def read_session(session_id: str, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    database, student = development_identity(request)
    with connect(database) as db, transaction(db):
        session = SessionRepository(db).get(student, session_id)
        profile = StudentRepository(db).get(student)
        if session is None or profile["curriculum_fk"] != session["curriculum_fk"]:
            raise HTTPException(403, "Session unavailable")
        row = db.execute("SELECT * FROM curricula WHERE id=?", (session["curriculum_fk"],)).fetchone()
        key = CurriculumKey.model_validate({field: row[field] for field in CurriculumKey.model_fields})
        return read_board(db, student, session_id, session["curriculum_fk"], key, profile["state_version"])


@app.post("/chat/turn", response_model=ChatTurnResponse)
def chat_turn(turn: ChatTurnRequest, request: Request):
    database, student = development_identity(request)
    version = request.headers.get("x-state-version", "")
    if not turn.session_id or not version.isascii() or not version.isdecimal() or len(version) > 18:
        raise HTTPException(422, "session_id and X-State-Version are required")
    key, = curricula(request)
    if request.headers.get("accept") == "application/x-ndjson" and os.environ.get("PATHPILOT_AI_MODE", "qwen") == "qwen":
        try:
            ProviderConfig.from_env().check_real_call()
        except AIError as exc:
            status, error = public_failure(exc.code, uuid4().hex)
            return JSONResponse(status_code=status, content=error.model_dump(mode="json"))
        return stream_turn(partial(execute_turn, turn, database, student, version, key),
                           open_sheet=request.headers.get("x-open-course-sheet") == "1")
    return execute_turn(turn, database, student, version, key)


def execute_turn(turn, database, student, version, key):
    demo = demo_catalog()
    # 仅 SIM-CS 开发目录使用合成数据；Phase 2 培养方案必须读取 staged 真实目录。
    catalog = demo if demo.curriculum == key else None
    if turn.curriculum is not None:
        with connect(database) as db:
            session = SessionRepository(db).get(student, turn.session_id)
            bound = db.execute("SELECT * FROM curricula WHERE id=?", (session["curriculum_fk"],)).fetchone() if session else None
        if bound is None or any(bound[field] != value for field, value in
                                turn.curriculum.model_dump(exclude_none=True).items()):
            raise HTTPException(403, "Requested curriculum does not match this session")
    parser = IntentParser(mode="mock", table=MockTable([
        {"text": "请规划下学期", "intent": {"operation": "CREATE_PLAN"}},
        {"text": "查学分", "intent": {"operation": "QUERY_CREDITS"}},
        {"text": "尽量修18学分", "intent": {"operation": "UPDATE_GOAL", "goal": {"target_credits": 18}}},
        {"text": "改为12学分", "intent": {"operation": "UPDATE_GOAL", "goal": {"target_credits": 12}}},
    ]))
    try:
        with connect(database) as db, ExitStack() as resources:
            planning = partial(planning_workflow, synthetic_catalog=catalog)
            agent = None
            mode = os.environ.get("PATHPILOT_AI_MODE", "qwen")
            if mode == "qwen":
                config = ProviderConfig.from_env()
                config.check_real_call()
                provider = resources.enter_context(QwenProvider(config))
                parser = IntentParser(mode="qwen", provider=provider)
                protocol = os.environ.get("PATHPILOT_AGENT_PROTOCOL", "native")
                runtime = {"native": NativeAcademicAgent, "json": AcademicAgent}.get(protocol)
                if runtime is None:
                    raise HTTPException(503, "Unsupported Agent protocol")
                agent = runtime(db, provider, planning)
            elif mode != "mock":
                raise HTTPException(503, "Unsupported AI mode")
            service = AgentOrchestrator(db, IntentGateway(parser, db=db),
                                       planning=planning, save_board=save_result, agent=agent)
            return service.turn(trusted_student_id=student, session_id=turn.session_id,
                                message=turn.message, expected_state_version=int(version))
    except PlanIneligible as exc:
        status = 403
        response = ChatTurnResponse(request_id=uuid4().hex, status="error", curriculum=None,
                                    coverage="PENDING", source="system", message=str(exc),
                                    error=ErrorDetail(code="FORBIDDEN", message=str(exc)))
    except (ScopeError, ConflictError) as exc:
        status, code = (403, "FORBIDDEN") if isinstance(exc, ScopeError) else (409, "STATE_VERSION_CONFLICT")
        response = ChatTurnResponse(request_id=uuid4().hex, status="error", curriculum=None,
                                    coverage="PENDING", source="system", message="请求作用域或版本冲突。",
                                    error=ErrorDetail(code=code, message="请确认会话和状态版本。"))
    except AIError as exc:
        status, response = public_failure(exc.code, exc.detail.get("request_id") or uuid4().hex)
    return JSONResponse(status_code=status, content=response.model_dump(mode="json"))


if __name__ == "__main__":
    import argparse

    args = argparse.ArgumentParser(description="Initialize a synthetic workflow database")
    args.add_argument("--db", type=Path, required=True)
    args.add_argument("--phase2", action="store_true")
    config = args.parse_args()
    initialize_dev(config.db, phase2=config.phase2)

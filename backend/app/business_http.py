"""RC4 business HTTP entry point with an explicitly isolated test identity."""
import hashlib
import json
import logging
import os
from contextlib import ExitStack, asynccontextmanager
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
from .student_auth import COOKIE, account_identity, migrate_accounts, router as account_router
from .student_records import router as student_records_router, set_identity_resolver

@asynccontextmanager
async def lifespan(app):
    from .student_auth import database_path
    database = database_path()
    if database.is_file():
        with connect(database) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='chat_sessions'").fetchone():
                migrate_conversation(db)
    yield


app = FastAPI(title="PathPilot", version="3.0.0", lifespan=lifespan)
if os.getenv("PATHPILOT_LOG_AGENT_TRACE") == "1":
    trace_logger = logging.getLogger("backend.app")
    trace_handler = logging.StreamHandler()
    trace_handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(message)s"))
    trace_logger.addHandler(trace_handler)
    trace_logger.setLevel(logging.INFO)


def development_identity(request):
    if request.cookies.get(COOKIE) or os.getenv("PATHPILOT_IDENTITY_MODE") == "accounts":
        return account_identity(request)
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


def catalog_meta():
    """正式目录元数据：收录、官方核验、覆盖状态。来源已核验 != 完整覆盖。"""
    bundle = json.loads((DATA / "curriculum_target.json").read_bytes())
    meta = {}
    for row in bundle["curricula"]:
        key = CurriculumKey.model_validate(row["key"])
        evidence = row.get("evidence") or {}
        meta[key.curriculum_id] = {
            "name": row.get("major_name"),
            "track_name": row.get("track_name"),
            "version": key.curriculum_version,
            "coverage": row.get("coverage", "PENDING"),
            "official_verified": evidence.get("verification") == "verified",
            "source_file": evidence.get("file"),
        }
    return meta


def local_options(db, provision=False):
    # Isolated local profiles only. Never accept a student ID from the browser.
    students = StudentRepository(db)
    catalog = CurriculumRepository(db)
    base = students.get("workflow-demo")
    meta = catalog_meta()
    for encoded in approved_catalog():
        key = CurriculumKey.model_validate_json(encoded)
        row = catalog.find(key)
        if provision:
            if row is None:
                catalog.register_demo_track(key.major_code, key.program_track)
                catalog.add(key)
                row = catalog.find(key)
            activate_catalog(db, key)
        if row is None:
            continue
        primary = row["id"] == base["curriculum_fk"]
        slug = "" if primary else hashlib.sha256(encoded.encode()).hexdigest()[:16]
        student = "workflow-demo" if primary else "local-" + slug
        if provision and students.get(student) is None:
            students.add(StudentProfile(student_id=student, cohort=key.cohort, major_code=key.major_code,
                                        program_track=key.program_track, curriculum=key))
        profile = students.get(student)
        info = meta.get(key.curriculum_id, {})
        if (profile and profile["curriculum_fk"] == row["id"]
                and catalog_binding_status(db, key, row["id"]) is True):
            # key/version/coverage 与当前学生绑定完全解耦；切换入口只提供目录，
            # 真正的学生作用域仍由 /curricula + X-Local-Workspace 决定。
            yield {"workspace": slug, "name": info.get("name"), "key": key,
                   "major_name": info.get("name"), "track_name": info.get("track_name"),
                   "version": info.get("version"), "coverage": info.get("coverage"),
                   "official_verified": info.get("official_verified", False)}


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


def catalog_directory(db):
    """只读浏览目录：全部正式方案的收录/暂存/激活/核验/覆盖语义，彼此独立。

    与 /curricula（仅当前学生绑定）和 /local-workspaces（可切换档案）分离：
    这里返回官方目录的完整清单，供界面展示；不包含任何学生档案写入。
    """
    meta = catalog_meta()
    staged = set()
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='curriculum_import_stage'").fetchone():
        for row in db.execute("SELECT curriculum_key FROM curriculum_import_stage WHERE kind='official'"):
            try:
                staged.add(CurriculumKey.model_validate_json(row["curriculum_key"]).curriculum_id)
            except Exception:
                continue
    catalog = CurriculumRepository(db)
    entries = []
    for encoded in approved_catalog():
        key = CurriculumKey.model_validate_json(encoded)
        row = catalog.find(key)
        activated = row is not None and catalog_binding_status(db, key, row["id"]) is True
        info = meta.get(key.curriculum_id, {})
        entries.append({
            "key": key,
            "cohort": key.cohort,
            "name": info.get("name"),
            "track_name": info.get("track_name"),
            "version": info.get("version"),
            "enlisted": key.curriculum_id in meta,
            "staged": key.curriculum_id in staged,
            "activated": activated,
            "official_verified": bool(info.get("official_verified")),
            "coverage": info.get("coverage", "PENDING"),
            "full_coverage": info.get("coverage") == "VERIFIED",
            "source_file": info.get("source_file"),
        })
    entries.sort(key=lambda e: (-e["cohort"], e["key"].major_code, str(e["key"].program_track or "")))
    return entries


@app.get("/catalog/directory", include_in_schema=False)
def catalog_directory_view(request: Request):
    database, _ = development_identity(request)
    with connect(database) as db:
        return catalog_directory(db)


set_identity_resolver(development_identity)
app.include_router(personal_router(development_identity, selectable_workspaces))
app.include_router(account_router)
app.include_router(student_records_router)


@app.middleware("http")
async def protect_account_requests(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and (
            request.cookies.get(COOKIE) or request.url.path.startswith("/student/")):
        if request.headers.get("x-pathpilot-request") != "student-app" or request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse(status_code=403, content={"detail": "请从本站页面发起操作"})
    response = await call_next(request)
    if request.cookies.get(COOKIE) or request.url.path.startswith("/student/"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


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
        migrate_accounts(db)
        if phase2:
            load_supplement()
            import_bundle(db, DATA / "curriculum_target.json", DATA / "curriculum-source", apply=True)
            seed_official_references(db)
        with transaction(db, immediate=True):
            curricula = CurriculumRepository(db)
            if curricula.find(key) is None:
                curricula.register_demo_track(key.major_code, key.program_track)
                curricula.add(key)
            students = StudentRepository(db)
            existing = students.get("workflow-demo")
            if existing is not None and existing["cohort"] != key.cohort:
                raise ScopeError("Use a different development database for this cohort")
            if existing is None:
                students.add(StudentProfile(student_id="workflow-demo", cohort=key.cohort,
                                            major_code=key.major_code, program_track=key.program_track,
                                            curriculum=key))
            if phase2:
                # 全部已核验正式方案（2024/2025 共 15 套）统一注册与激活，不再受单次
                # 初始化的 cohort 限制。重复初始化依靠 curricula.find、staging 内容
                # 校验与 binding 幂等写保证不产生重复数据；正式性由 official_catalog_bindings
                # + official_catalog_evidence 的真实语义判定，不改写 curricula.simulated。
                for encoded in approved_catalog():
                    target = CurriculumKey.model_validate_json(encoded)
                    if curricula.find(target) is None:
                        curricula.register_demo_track(target.major_code, target.program_track)
                        curricula.add(target)
                    activate_catalog(db, target)
                # 为每个已激活方案建立可切换的本机档案，使完整目录可供用户选择。
                # local_options 内部对已存在档案与激活状态均为幂等，重复初始化安全。
                list(local_options(db, provision=True))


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


@app.get("/sessions")
def list_sessions(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    database, student = development_identity(request)
    with connect(database) as db:
        rows = db.execute("""SELECT t.session_id, MAX(t.created_at) AS updated_at,
            COUNT(*) AS message_count, MIN(t.turn_index) AS first_turn
            FROM chat_transcript t JOIN students s
                ON s.student_id=t.student_id AND s.curriculum_fk=t.curriculum_fk
            WHERE t.student_id=? GROUP BY t.session_id
            ORDER BY updated_at DESC, MAX(t.rowid) DESC""", (student,)).fetchall()
        items = []
        for row in rows:
            first = db.execute("""SELECT payload FROM chat_transcript
                WHERE student_id=? AND session_id=? AND turn_index=? AND position=0""",
                (student, row["session_id"], row["first_turn"])).fetchone()
            title = json.loads(first["payload"])["text"] if first else "学业规划"
            items.append(dict(row) | {"title": title[:60]})
        return items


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
            status, error = public_failure(exc.code, uuid4().hex, exc.detail)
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
        status, response = public_failure(exc.code, exc.detail.get("request_id") or uuid4().hex, exc.detail)
    return JSONResponse(status_code=status, content=response.model_dump(mode="json"))


if __name__ == "__main__":
    import argparse

    args = argparse.ArgumentParser(description="Initialize a synthetic workflow database")
    args.add_argument("--db", type=Path, required=True)
    args.add_argument("--phase2", action="store_true")
    args.add_argument("--catalog-directory", action="store_true",
                      help="只读打印正式培养方案目录与激活/核验/覆盖状态")
    config = args.parse_args()
    if config.catalog_directory:
        with connect(config.db) as db:
            rows = catalog_directory(db)
        print(json.dumps([
            {"curriculum_id": r["key"].curriculum_id, "cohort": r["cohort"],
             "enlisted": r["enlisted"], "staged": r["staged"], "activated": r["activated"],
             "official_verified": r["official_verified"], "coverage": r["coverage"],
             "full_coverage": r["full_coverage"]}
            for r in rows
        ], ensure_ascii=False, indent=2))
    else:
        initialize_dev(config.db, phase2=config.phase2)

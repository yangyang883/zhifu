"""Internal, explicitly user-authorized personal workspace for the development identity."""
import json
from . import academic_memory as hints
import re
from types import SimpleNamespace
from typing import Literal, Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .audit_workflow import audit_workflow, record_status, record_signature
from .agent_tools import personal_totals, general_by_cohort, general_courses, verified_pdf
from .catalog_activation import catalog_binding_status
from .contracts.v3 import ChatTurnResponse, CurriculumKey
from .db.connection import connect
from .db.migration_runner import apply_migration
from .db.repository import CourseRecordRepository, MemoryRepository, PlanRepository, StagedCurriculumRepository
from .db.transactions import transaction

Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=240)]


class Versioned(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state_version: int = Field(ge=0, strict=True)


StageText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class Declaration(Versioned):
    curriculum: CurriculumKey
    status: Literal["DECLARED_COMPLETE", "NO_PASSES", "RESET"]


class MemoryEdit(Versioned):
    curriculum: CurriculumKey
    enabled: bool
    revision: int
    kind: hints.Kind | None = None
    value: Short = ""


class PathwayEdit(Versioned):
    goal: StageText
    stages: list[StageText] = Field(min_length=1, max_length=12)


class ProgressEdit(Versioned):
    completed: bool = Field(strict=True)
    version: int = Field(ge=1, strict=True)


class CourseIntake(Versioned):
    curriculum: CurriculumKey
    passed_codes: list[Annotated[str, StringConstraints(max_length=60)]] = Field(max_length=200)


class CourseFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grade: float | None = Field(default=None, ge=0, le=100, strict=True)
    status: Literal["PASSED", "FAILED", "IN_PROGRESS"]


class RecordEdit(CourseFields, Versioned):
    pass


class DeclaredCourse(CourseFields):
    code: str = Field(max_length=60)


class RecordBatch(Versioned):
    curriculum: CurriculumKey
    records: list[DeclaredCourse] = Field(min_length=1, max_length=200)


class ProfileEdit(Versioned):
    goal: Short = ""
    strengths: Short = ""
    difficulties: Short = ""
    study_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=800)] | None = None


class RestoreDraft(Versioned):
    source_version: int = Field(ge=1, strict=True)
    draft_version: int = Field(ge=1, strict=True)


class DraftEdit(Versioned):
    session_id: Short
    candidate_id: Short
    title: Short
    draft_id: Short | None = None
    draft_version: int | None = Field(default=None, ge=1)





def migrate_personal_workspace(db):
    apply_migration(db, 10, "personal_workspace", """
        CREATE TABLE personal_course_records (
            student_id TEXT NOT NULL REFERENCES students(student_id),
            curriculum_fk INTEGER NOT NULL REFERENCES curricula(id),
            course_code TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('PASSED','FAILED','IN_PROGRESS')),
            PRIMARY KEY(student_id,curriculum_fk,course_code)
        );
        CREATE TABLE personal_profiles (
            student_id TEXT NOT NULL REFERENCES students(student_id),
            curriculum_fk INTEGER NOT NULL REFERENCES curricula(id),
            goal TEXT NOT NULL, strengths TEXT NOT NULL, difficulties TEXT NOT NULL,
            PRIMARY KEY(student_id,curriculum_fk)
        );
        CREATE TABLE personal_plan_drafts (
            student_id TEXT NOT NULL REFERENCES students(student_id),
            curriculum_fk INTEGER NOT NULL REFERENCES curricula(id),
            draft_id TEXT NOT NULL, version INTEGER NOT NULL CHECK (version>0),
            title TEXT NOT NULL, candidate TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(student_id,curriculum_fk,draft_id,version)
        );
    """)
    apply_migration(db, 12, "personal_pathways", """
        CREATE TABLE personal_pathways (
            student_id TEXT NOT NULL REFERENCES students(student_id),
            curriculum_fk INTEGER NOT NULL REFERENCES curricula(id),
            version INTEGER NOT NULL, goal TEXT NOT NULL, stages TEXT NOT NULL,
            PRIMARY KEY(student_id,curriculum_fk,version)
        );
    """)

    apply_migration(db, 13, "personal_course_intake", """
        CREATE TABLE personal_course_intake (
            student_id TEXT NOT NULL REFERENCES students(student_id),
            curriculum_fk INTEGER NOT NULL REFERENCES curricula(id),
            PRIMARY KEY(student_id, curriculum_fk)
        );
    """)

    apply_migration(db, 14, "personal_study_note", """
        ALTER TABLE personal_profiles ADD COLUMN study_note TEXT NOT NULL DEFAULT '';
    """)

    apply_migration(db, 15, "personal_grade", """
        ALTER TABLE personal_course_records ADD COLUMN grade REAL;
        CREATE TRIGGER validate_new_personal_grade BEFORE INSERT ON personal_course_records
        WHEN NEW.grade IS NOT NULL AND (NEW.grade NOT BETWEEN 0 AND 100 OR NEW.status='IN_PROGRESS')
        BEGIN SELECT RAISE(ABORT, 'Invalid personal grade'); END;
        CREATE TRIGGER validate_changed_personal_grade BEFORE UPDATE ON personal_course_records
        WHEN NEW.grade IS NOT NULL AND (NEW.grade NOT BETWEEN 0 AND 100 OR NEW.status='IN_PROGRESS')
        BEGIN SELECT RAISE(ABORT, 'Invalid personal grade'); END;
    """)
    hints.migrate(db)
    apply_migration(db, 17, "record_declarations", """
        CREATE TABLE record_declarations(
          student TEXT REFERENCES students(student_id), curriculum_fk INTEGER REFERENCES curricula(id),
          signature TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY(student,curriculum_fk));
    """)


def saved_pathway(db, student, key):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='personal_pathways'").fetchone():
        return None
    row = db.execute("""SELECT p.goal,p.stages,p.version FROM personal_pathways p
        JOIN curricula c ON c.id=p.curriculum_fk
        WHERE p.student_id=? AND c.cohort=? AND c.major_code=? AND c.program_track=?
        AND c.curriculum_id=? AND c.curriculum_version=? ORDER BY p.version DESC LIMIT 1""",
        (student, key.cohort, key.major_code, key.program_track, key.curriculum_id, key.curriculum_version)
    ).fetchone()
    if row:
        return {"goal": row["goal"], "version": row["version"], "stages": json.loads(row["stages"])}
    return None


def personal_profile(db, student, key):
    table = db.execute("SELECT 1 FROM sqlite_master WHERE name='personal_profiles'").fetchone()
    if table is None:
        return {}
    has_note = any(row["name"] == "study_note" for row in db.execute("PRAGMA table_info(personal_profiles)"))
    note_column = ",p.study_note" if has_note else ""
    row = db.execute(f"""SELECT p.goal,p.strengths,p.difficulties{note_column} FROM personal_profiles p
        JOIN curricula c ON c.id=p.curriculum_fk
        WHERE p.student_id=? AND c.cohort=? AND c.major_code=? AND c.program_track=?
        AND c.curriculum_id=? AND c.curriculum_version=?""",
        (student, key.cohort, key.major_code, key.program_track, key.curriculum_id, key.curriculum_version)).fetchone()
    return dict(row) if row else {}


def _scope(db, student):
    row = db.execute("""SELECT c.*,s.state_version FROM students s JOIN curricula c ON c.id=s.curriculum_fk
        WHERE s.student_id=?""", (student,)).fetchone()
    if row is None:
        raise HTTPException(403, "没有可访问的培养方案")
    key = CurriculumKey.model_validate({field: row[field] for field in CurriculumKey.model_fields})
    return row["id"], key, row["state_version"]


def _version(db, student, expected):
    key_id, key, version = _scope(db, student)
    if version != expected:
        raise HTTPException(409, "档案已变化，请刷新后重试")
    return key_id, key


def _increment(db, student):
    db.execute("UPDATE students SET state_version=state_version+1 WHERE student_id=?", (student,))


def _code(raw):
    value = raw.strip().upper()
    if re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,59}", value) is None:
        raise HTTPException(422, "课程代码格式无效")
    return value


def record_catalog(key, staged):
    from .student_catalog import enrich_catalog, program_metadata
    catalog = {course["code"]: course for course in (program_metadata(key).get("courses") or staged.get("courses", []))}
    common = general_by_cohort().get(key.cohort) if staged else None
    if common and verified_pdf(common["source"]["file"], common["source"]["sha256"]):
        for code, course in general_courses(common).items():
            catalog.setdefault(code, course)
    return enrich_catalog(key, catalog)


def _workspace(db, student):
    key_id, key, version = _scope(db, student)
    staged = StagedCurriculumRepository(db).payload(key) or {}
    catalog = record_catalog(key, staged)
    records = CourseRecordRepository(db).review_records(student, key, personal=True)
    grades = CourseRecordRepository(db).declared_grades(student, key)
    applicable = {r.course_code:r for r in records}
    totals = personal_totals(records, catalog)
    mandatory = [row for row in staged.get("courses", []) if "必修" in (row["category"] or "")]
    unknown_credits = [code for code, record in applicable.items() if code not in catalog
                       or catalog[code]["credits"] is None]
    active = catalog_binding_status(db, key, key_id) is True
    audit = audit_workflow(db, SimpleNamespace(student_id=student, curriculum=key),
                           SimpleNamespace(source="system", intent_type="CREDIT_AUDIT"),
                           personal_review=True) if active else None
    progress = None
    if active:
        try:
            from .student_records import progress_report
            raw_progress = progress_report(db, student)
            if isinstance(raw_progress, dict):
                progress = {k: v for k, v in raw_progress.items() if k != "curriculum"}
        except Exception:
            progress = None
    drafts = []
    for row in db.execute("""SELECT draft_id,version,title,candidate,created_at FROM personal_plan_drafts
        WHERE student_id=? AND curriculum_fk=? ORDER BY rowid DESC LIMIT 60""", (student, key_id)):
        item = dict(row)
        item["candidate"] = json.loads(item["candidate"])
        drafts.append(item)
    official = []
    for row in db.execute("""SELECT DISTINCT plan_id FROM plan_versions WHERE student_id=? AND curriculum_fk=?
        AND simulated=0 AND status IN ('confirmed','superseded')""", (student, key_id)):
        official.extend(dict(item) for item in PlanRepository(db).history(student, key, row["plan_id"])
                        if item["status"] in {"confirmed", "superseded"})
    return {
        "identity_mode": "isolated-dev", "curriculum": key, "state_version": version,
        "memory": hints.read(db, student, key_id),
        "major_name": staged.get("major_name"),
        "profile": personal_profile(db, student, key),
        "course_options": [
            {
                "code": code,
                "name": row["name"],
                "credits": row.get("credits"),
                "category": row.get("category") or "",
                "group": row.get("group") or "",
                "attribute": row.get("attribute") or "",
            }
            for code, row in catalog.items()
        ],
        "records": [{"code": code, "name": catalog.get(code, {}).get("name"),
                     "credits": catalog.get(code, {}).get("credits"), "status": record.completion_status,
                     "grade": grades.get(code) if record.source_type == "USER_DECLARED" else None,
                     "source_type": record.source_type} for code, record in sorted(applicable.items())],
        "confirmed_preferences": [dict(row) for row in MemoryRepository(db).confirmed_for_scope(student, key)],
        "catalog": {"activated": active, "coverage": staged.get("coverage", "PENDING"),
                    "file": (staged.get("evidence") or {}).get("file")},
        "diagnosis": {"record_status": record_status(db, student, key, records), "purpose": "PERSONAL_REVIEW", "credits": totals, "audit": audit, "progress": progress,
                      "mandatory_known": bool(mandatory), "unknown_credits": sorted(unknown_credits),
                      "mandatory_missing": [row["code"] for row in mandatory
                                            if not (row["code"] in applicable and
                                                    applicable[row["code"]].completion_status == "PASSED")],
                      "limitations": "已通过和在修学分按专业及同届目录汇总。通识通修的毕业计入以专业规则为准。未录入课程、缺失规则与未知教学数据需另核验。"},
        "drafts": drafts, "official": official,
        "pathways": [dict(row) | {"stages": json.loads(row["stages"])} for row in db.execute(
            "SELECT version,goal,stages FROM personal_pathways WHERE student_id=? AND curriculum_fk=? ORDER BY version DESC",
            (student, key_id))],
    }


def personal_router(identity, options=None):
    router = APIRouter(prefix="/personal-workspace", include_in_schema=False)

    @router.get("")
    def read(request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        path, student = identity(request)
        with connect(path) as db:
            # Existing isolated installations can opt into the additive internal store.
            migrate_personal_workspace(db)
            with transaction(db):
                result = _workspace(db, student)
                if options:
                    result["workspaces"] = options(db)
                return result

    @router.put("/completeness")
    def declare(edit: Declaration, request: Request):
        path, student = identity(request)
        with connect(path) as db:
            migrate_personal_workspace(db)
            with transaction(db):
                fk, key = _version(db, student, edit.state_version)
                if key != edit.curriculum:
                    raise HTTPException(409, "培养方案已变化")
                rows = CourseRecordRepository(db).review_records(student,key,personal=True)
                if record_status(db,student,key,rows) == "VERIFIED_COMPLETE":
                    raise HTTPException(409, "已核验记录不能由个人覆盖")
                if edit.status == "NO_PASSES" and any(r.completion_status == "PASSED" for r in rows):
                    raise HTTPException(422, "已有通过课程")
                if edit.status == "DECLARED_COMPLETE" and not rows:
                    raise HTTPException(422, "请先录入课程或明确声明尚未通过任何课程")
                db.execute("DELETE FROM record_declarations WHERE student=? AND curriculum_fk=?", (student,fk))
                if edit.status != "RESET":
                    db.execute("INSERT INTO record_declarations VALUES(?,?,?,?)",
                               (student,fk,record_signature(rows),edit.status))
                _increment(db,student)
                return _workspace(db,student)

    @router.get("/intake")
    def course_intake(request: Request, response: Response):
        path, student = identity(request)
        response.headers["Cache-Control"] = "no-store"
        with connect(path) as db:
            migrate_personal_workspace(db)
            with transaction(db):
                fk, key, version = _scope(db, student)
                done = db.execute("SELECT 1 FROM personal_course_intake WHERE student_id=? AND curriculum_fk=?",
                                  (student, fk)).fetchone()
                records = CourseRecordRepository(db).completed(student, key)
                needed = not done and not any(r.source_type in {"USER_DECLARED", "VERIFIED"} for r in records)
                staged = StagedCurriculumRepository(db).payload(key) if needed else None
                return {"curriculum": key, "state_version": version, "needed": needed,
                        "courses": [{"code": r["code"], "name": r["name"], "category": r.get("category"),
                                     "group": r.get("group")} for r in record_catalog(key, staged or {}).values()]}

    @router.post("/intake")
    def finish_intake(edit: CourseIntake, request: Request):
        path, student = identity(request)
        with connect(path) as db:
            migrate_personal_workspace(db)
            with transaction(db, immediate=True):
                fk, key = _version(db, student, edit.state_version)
                if key != edit.curriculum:
                    raise HTTPException(409, "培养方案已变化，请重新读取")
                codes = {_code(raw) for raw in edit.passed_codes}
                catalog = StagedCurriculumRepository(db).payload(key) or {}
                if codes - record_catalog(key, catalog).keys():
                    raise HTTPException(422, "所选课程不在当前目录中")
                existing = CourseRecordRepository(db).completed(student, key)
                if any(r.course_code in codes and r.source_type in {"USER_DECLARED", "VERIFIED"} for r in existing):
                    raise HTTPException(409, "已有修读记录，请在学业档案中查看或修改")
                db.executemany("INSERT INTO personal_course_records(student_id,curriculum_fk,course_code,status) VALUES (?,?,?,'PASSED')",
                               ((student, fk, code) for code in sorted(codes)))
                db.execute("INSERT OR IGNORE INTO personal_course_intake VALUES (?,?)", (student, fk))
                if codes:
                    _increment(db, student)
                return {"state_version": edit.state_version + bool(codes), "count": len(codes)}

    @router.post("/pathways")
    def save_pathway(edit: PathwayEdit, request: Request):
        path, student = identity(request)
        with connect(path) as db:
            migrate_personal_workspace(db)
            with transaction(db, immediate=True):
                key_id, _ = _version(db, student, edit.state_version)
                previous = db.execute("SELECT version,goal,stages FROM personal_pathways WHERE student_id=? AND curriculum_fk=? ORDER BY version DESC LIMIT 1",
                                      (student, key_id)).fetchone()
                if len(set(edit.stages)) != len(edit.stages):
                    raise HTTPException(422, "阶段名称重复")
                if previous and previous["goal"] == edit.goal:
                    if [stage["text"] for stage in json.loads(previous["stages"])] == edit.stages:
                        return _workspace(db, student)
                completed = {s["text"] for s in json.loads(previous["stages"]) if s["completed"]} if previous else set()
                stages = [{"text": s, "completed": s in completed} for s in edit.stages]
                db.execute("INSERT INTO personal_pathways VALUES (?,?,?,?,?)",
                           (student, key_id, previous["version"] + 1 if previous else 1, edit.goal, json.dumps(stages)))
                _increment(db, student)
                return _workspace(db, student)

    @router.put("/pathways/progress/{index}")
    def mark_progress(index: int, edit: ProgressEdit, request: Request):
        path, student = identity(request)
        with connect(path) as db:
            migrate_personal_workspace(db)
            with transaction(db, immediate=True):
                key_id, _ = _version(db, student, edit.state_version)
                row = db.execute("SELECT version,stages FROM personal_pathways WHERE student_id=? AND curriculum_fk=? ORDER BY version DESC LIMIT 1",
                                 (student, key_id)).fetchone()
                if not row or row["version"] != edit.version:
                    raise HTTPException(409, "路线版本已变化")
                stages = json.loads(row["stages"])
                if not 0 <= index < len(stages):
                    raise HTTPException(422, "阶段不存在")
                if stages[index]["completed"] != edit.completed:
                    stages[index]["completed"] = edit.completed
                    db.execute("UPDATE personal_pathways SET stages=? WHERE student_id=? AND curriculum_fk=? AND version=?",
                               (json.dumps(stages), student, key_id, edit.version))
                    _increment(db, student)
                return _workspace(db, student)

    @router.put("/records/{course_code}")
    def put_record(course_code: str, edit: RecordEdit, request: Request):
        row = DeclaredCourse(code=_code(course_code), **edit.model_dump(exclude_unset=True, exclude={"state_version"}))
        return save_records(request, edit.state_version, None, [row])

    @router.post("/records")
    def post_records(batch: RecordBatch, request: Request):
        return save_records(request, batch.state_version, batch.curriculum, batch.records)

    def save_records(request, version, curriculum, rows):
        path, student = identity(request)
        with connect(path) as db:
            migrate_personal_workspace(db)
            with transaction(db, immediate=True):
                key_id, key = _version(db, student, version)
                if curriculum is not None and curriculum != key:
                    raise HTTPException(409, "培养方案已变化，请重新核对课程")
                catalog = record_catalog(key, StagedCurriculumRepository(db).payload(key) or {})
                protected = {r.course_code for r in CourseRecordRepository(db).completed(student, key)
                             if r.source_type == "VERIFIED"}
                seen = set()
                modified = False
                for edit in rows:
                    code = _code(edit.code)
                    if code in seen:
                        raise HTTPException(422, "同一门课只能保留一条记录")
                    seen.add(code)
                    if code not in catalog:
                        raise HTTPException(422, "该课程未在当前培养方案目录中收录")
                    if code in protected:
                        raise HTTPException(409, "已核验记录不能通过自报修改")
                    if edit.status == "IN_PROGRESS" and edit.grade is not None:
                        raise HTTPException(422, "在修课程不能录入最终成绩")
                    grade = edit.grade
                    if "grade" not in edit.model_fields_set and edit.status != "IN_PROGRESS":
                        existing = db.execute("""SELECT grade FROM personal_course_records WHERE student_id=?
                            AND curriculum_fk=? AND course_code=? AND status=?""", (student,key_id,code,edit.status)).fetchone()
                        grade = existing["grade"] if existing else None
                    changed = db.execute("""INSERT INTO personal_course_records
                        (student_id,curriculum_fk,course_code,status,grade) VALUES (?,?,?,?,?)
                        ON CONFLICT(student_id,curriculum_fk,course_code) DO UPDATE SET status=excluded.status,grade=excluded.grade
                        WHERE personal_course_records.status<>excluded.status OR personal_course_records.grade IS NOT excluded.grade""",
                        (student, key_id, code, edit.status, grade))
                    modified |= bool(changed.rowcount)
                if modified:
                    _increment(db, student)
                return _workspace(db, student)

    @router.delete("/records/{course_code}")
    def delete_record(course_code: str, edit: Versioned, request: Request):
        path, student = identity(request)
        with connect(path) as db:
            migrate_personal_workspace(db)
            with transaction(db, immediate=True):
                key_id, _ = _version(db, student, edit.state_version)
                changed = db.execute("""DELETE FROM personal_course_records
                    WHERE student_id=? AND curriculum_fk=? AND course_code=?""", (student, key_id, _code(course_code)))
                if not changed.rowcount:
                    raise HTTPException(404, "没有可删除的自报记录")
                _increment(db, student)
                return _workspace(db, student)

    @router.put("/memory")
    def put_memory(edit: MemoryEdit, request: Request):
        path, student = identity(request)
        with connect(path) as db:
            migrate_personal_workspace(db)
            with transaction(db, immediate=True):
                fk, key = _version(db, student, edit.state_version)
                prior = hints.read(db,student,fk) or {"revision":0,"enabled":False}
                if key != edit.curriculum or prior["revision"] != edit.revision:
                    raise HTTPException(409,"记忆或培养方案已变化")
                if edit.kind:
                    value = hints.safe_value(edit.kind,edit.value)
                    if not prior["enabled"] or (edit.value and not value):
                        raise HTTPException(422,"请开启自动记忆并输入普通学业信息")
                    hints.apply(db,student,fk,edit.revision,{edit.kind:(value,1)},"manual")
                else:
                    db.execute("""INSERT INTO hint_settings VALUES (?,?,1) ON CONFLICT(student)
                        DO UPDATE SET enabled=excluded.enabled,revision=revision+1""",(student,edit.enabled))
                _increment(db,student)
                return _workspace(db,student)

    @router.put("/profile")
    def put_profile(edit: ProfileEdit, request: Request):
        path, student = identity(request)
        with connect(path) as db:
            migrate_personal_workspace(db)
            with transaction(db, immediate=True):
                key_id, key = _version(db, student, edit.state_version)
                details = edit.model_dump(exclude={"state_version"})
                current = personal_profile(db, student, key) or dict.fromkeys(details, "")
                for field in details:
                    if field not in edit.model_fields_set or details[field] is None:
                        details[field] = current[field]
                if current != details:
                    db.execute("""INSERT INTO personal_profiles VALUES (?,?,?,?,?,?)
                        ON CONFLICT(student_id,curriculum_fk) DO UPDATE SET
                        goal=excluded.goal,strengths=excluded.strengths,difficulties=excluded.difficulties,
                        study_note=excluded.study_note""",
                        (student, key_id, details["goal"], details["strengths"], details["difficulties"],
                         details["study_note"]))
                    _increment(db, student)
                return _workspace(db, student)

    @router.post("/drafts")
    def save_draft(edit: DraftEdit, request: Request):
        path, student = identity(request)
        with connect(path) as db:
            migrate_personal_workspace(db)
            with transaction(db, immediate=True):
                key_id, key = _version(db, student, edit.state_version)
                board = db.execute("""SELECT payload FROM session_board
                    WHERE student_id=? AND curriculum_fk=? AND session_id=? AND state_version=?""",
                    (student, key_id, edit.session_id, edit.state_version)).fetchone()
                current = ChatTurnResponse.model_validate_json(board["payload"]) if board else None
                plan = current.planning if current and current.curriculum == key and current.source == "qwen" else None
                candidate = next((row for row in plan.plan_candidates
                                  if row.candidate_id == edit.candidate_id and not row.is_simulated), None
                                 ) if plan and not plan.is_simulated else None
                if candidate is None or not edit.title:
                    raise HTTPException(409, "请从当前版本的真实规划结果选择候选并填写草稿名称")
                serialized = candidate.model_dump_json()
                if not edit.draft_id and db.execute("""SELECT 1 FROM personal_plan_drafts
                    WHERE student_id=? AND curriculum_fk=? AND title=? AND candidate=?""",
                    (student, key_id, edit.title, serialized)).fetchone():
                    return _workspace(db, student)
                version = 1
                if edit.draft_id:
                    old = db.execute("""SELECT MAX(version) FROM personal_plan_drafts
                        WHERE student_id=? AND curriculum_fk=? AND draft_id=?""",
                        (student, key_id, edit.draft_id)).fetchone()[0]
                    if old is None or old != edit.draft_version:
                        raise HTTPException(409, "参考草稿版本已经变化或不可访问")
                    version = old + 1
                db.execute("""INSERT INTO personal_plan_drafts
                    (student_id,curriculum_fk,draft_id,version,title,candidate) VALUES (?,?,?,?,?,?)""",
                    (student, key_id, edit.draft_id or uuid4().hex, version, edit.title, serialized))
                return _workspace(db, student)

    @router.post("/drafts/{draft_id}/restore")
    def restore_draft(draft_id: str, edit: RestoreDraft, request: Request):
        path, student = identity(request)
        with connect(path) as db:
            migrate_personal_workspace(db)
            with transaction(db, immediate=True):
                key_id, _ = _version(db, student, edit.state_version)
                owner = (student, key_id, draft_id)
                newest = db.execute("""SELECT MAX(version) FROM personal_plan_drafts
                    WHERE student_id=? AND curriculum_fk=? AND draft_id=?""", owner).fetchone()[0]
                if newest is None or newest != edit.draft_version or edit.source_version >= newest:
                    raise HTTPException(409, "参考草稿版本已经变化或不可恢复")
                old = db.execute("""SELECT title,candidate FROM personal_plan_drafts
                    WHERE student_id=? AND curriculum_fk=? AND draft_id=? AND version=?""",
                    (*owner, edit.source_version)).fetchone()
                if old is None:
                    raise HTTPException(404, "参考草稿版本不存在")
                db.execute("""INSERT INTO personal_plan_drafts
                    (student_id,curriculum_fk,draft_id,version,title,candidate) VALUES (?,?,?,?,?,?)""",
                    (*owner, newest+1, old["title"], old["candidate"]))
                return _workspace(db, student)

    return router

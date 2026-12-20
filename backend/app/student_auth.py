"""Account sessions and per-account, per-curriculum student scopes."""
import hashlib
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .audit_workflow import DATA
from .contracts.v3 import CurriculumKey, StudentProfile
from .db.connection import connect, ConflictError
from .db.repository import StudentRepository
from .db.transactions import transaction

COOKIE = "pathpilot_session"
TTL = 60 * 60 * 24 * 7


def database_path():
    return Path(os.getenv("PATHPILOT_DEV_DB", str(DATA.parent / "pathpilot-students.sqlite")))


def migrate_accounts(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS student_accounts (
      id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
      display_name TEXT NOT NULL, password_hash TEXT NOT NULL, salt TEXT NOT NULL,
      curriculum_id TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS student_sessions (
      digest TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES student_accounts(id),
      expires INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS account_students (
      account_id TEXT NOT NULL REFERENCES student_accounts(id), curriculum_id TEXT NOT NULL,
      student_id TEXT NOT NULL UNIQUE REFERENCES students(student_id),
      PRIMARY KEY(account_id, curriculum_id));
    CREATE TABLE IF NOT EXISTS account_rate_limits (
      bucket TEXT PRIMARY KEY, started INTEGER NOT NULL, attempts INTEGER NOT NULL);
    """)


def curricula_catalog():
    import json
    rows = json.loads((DATA / "curriculum_target.json").read_bytes())["curricula"]
    return [{"key": row["key"], "name": "数据科学与大数据技术（中外合作办学）" if "乔治梅森" in row["key"]["program_track"] else row["major_name"], "track": row.get("track_name"),
             "source": row["evidence"] | ({"page":36} if "乔治梅森" in row["key"]["program_track"] else {}), "coverage": row["coverage"]} for row in rows
            if row["key"]["cohort"] in {2024, 2025}]


def get_key(curriculum_id):
    row = next((r for r in curricula_catalog() if r["key"]["curriculum_id"] == curriculum_id), None)
    if row is None:
        raise HTTPException(422, "请选择已收录的专业与入学年份")
    return CurriculumKey.model_validate(row["key"])


def _password(value, salt):
    return hashlib.scrypt(value.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()


def rate_limit(request, label, limit=12, seconds=600):
    host = request.client.host if request.client else "unknown"
    bucket = hashlib.sha256((label + ":" + host).encode()).hexdigest()
    now = int(time.time())
    with connect(database_path()) as db, transaction(db, immediate=True):
        migrate_accounts(db)
        db.execute("DELETE FROM account_rate_limits WHERE started < ?", (now - 86400,))
        row = db.execute("SELECT * FROM account_rate_limits WHERE bucket=?", (bucket,)).fetchone()
        if row and now - row["started"] < seconds:
            if row["attempts"] >= limit:
                raise HTTPException(429, "操作过于频繁，请稍后再试", headers={"Retry-After": str(seconds)})
            db.execute("UPDATE account_rate_limits SET attempts=attempts+1 WHERE bucket=?", (bucket,))
        else:
            db.execute("INSERT OR REPLACE INTO account_rate_limits VALUES(?,?,1)", (bucket, now))


def account(request):
    token = request.cookies.get(COOKIE, "")
    if not token or len(token) > 200:
        raise HTTPException(401, "请先登录，或重新登录已过期的账号")
    digest = hashlib.sha256(token.encode()).hexdigest()
    with connect(database_path()) as db:
        migrate_accounts(db)
        row = db.execute("""SELECT a.* FROM student_accounts a JOIN student_sessions s ON a.id=s.account_id
            WHERE s.digest=? AND s.expires>?""", (digest, int(time.time()))).fetchone()
    if row is None:
        raise HTTPException(401, "登录已过期，请重新登录")
    expected = request.headers.get('x-pathpilot-account-scope')
    if expected and expected != f"{row['id']}:{row['curriculum_id']}":
        raise HTTPException(409, '其他标签页已切换账号或专业，请刷新页面后再操作')
    return dict(row)


def public_account(row):
    return {k: row[k] for k in ("id", "username", "display_name", "curriculum_id")}


def account_identity(request):
    row = account(request)
    # A browser header must never select somebody else's local development profile.
    with connect(database_path()) as db:
        binding = db.execute("SELECT student_id FROM account_students WHERE account_id=? AND curriculum_id=?",
                             (row["id"], row["curriculum_id"])).fetchone()
    if not binding:
        raise HTTPException(409, "学业档案尚未建立，请重新选择专业")
    return database_path(), binding["student_id"]


def bind_student(db, account_id, curriculum_id):
    key = get_key(curriculum_id)
    if not db.execute("SELECT 1 FROM account_students WHERE account_id=? AND curriculum_id=?",
                      (account_id, curriculum_id)).fetchone():
        student_id = "student-" + secrets.token_hex(16)
        StudentRepository(db).add(StudentProfile(student_id=student_id, cohort=key.cohort,
            major_code=key.major_code, program_track=key.program_track, curriculum=key))
        db.execute("INSERT INTO account_students VALUES(?,?,?)", (account_id, curriculum_id, student_id))


def new_session(db, response, account_id):
    token = secrets.token_urlsafe(48)
    db.execute("DELETE FROM student_sessions WHERE expires<=?", (int(time.time()),))
    db.execute("INSERT INTO student_sessions VALUES(?,?,?)",
               (hashlib.sha256(token.encode()).hexdigest(), account_id, int(time.time()) + TTL))
    response.set_cookie(COOKIE, token, max_age=TTL, httponly=True, samesite="strict",
                        secure=os.getenv("PATHPILOT_SECURE_COOKIES") == "1", path="/")
    response.headers["Cache-Control"] = "no-store"


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=8, max_length=128)


class Registration(Credentials):
    display_name: str = Field(min_length=1, max_length=40)
    curriculum_id: str = Field(max_length=160)


class AutoSignIn(BaseModel):
    username: str = Field(min_length=2, max_length=40)
    password: str = Field(min_length=4, max_length=128)
    display_name: str = Field(default="", max_length=40)
    curriculum_id: str | None = Field(default=None, max_length=160)


class CurriculumSelection(BaseModel):
    curriculum_id: str = Field(max_length=160)


router = APIRouter(prefix="/student", tags=["学生账号"])


@router.get("/curricula")
def list_curricula():
    return curricula_catalog()


@router.post("/register", status_code=201)
def register(data: Registration, request: Request, response: Response):
    rate_limit(request, "register", limit=8)
    username = data.username.strip().lower()
    if not re.fullmatch(r"[a-z0-9_.-]{3,40}", username) or not data.display_name.strip():
        raise HTTPException(422, "用户名需为3–40位字母、数字、点、横线或下划线；昵称不能为空")
    get_key(data.curriculum_id)
    salt = secrets.token_hex(16)
    encoded = _password(data.password, salt)
    account_id = secrets.token_hex(16)
    try:
        with connect(database_path()) as db, transaction(db, immediate=True):
            db.execute("INSERT INTO student_accounts VALUES(?,?,?,?,?,?)", (account_id, username,
                       data.display_name.strip(), encoded, salt, data.curriculum_id))
            bind_student(db, account_id, data.curriculum_id)
            new_session(db, response, account_id)
    except (sqlite3.IntegrityError, ConflictError):
        raise HTTPException(409, "该用户名已注册，请登录或更换用户名") from None
    return {"id": account_id, "username": username, "display_name": data.display_name.strip(),
            "curriculum_id": data.curriculum_id}


@router.post("/login")
def login(data: Credentials, request: Request, response: Response):
    rate_limit(request, "login")
    with connect(database_path()) as db:
        row = db.execute("SELECT * FROM student_accounts WHERE username=?", (data.username.strip().lower(),)).fetchone()
    encoded = _password(data.password, row["salt"] if row else "00" * 16)
    if not row or not secrets.compare_digest(encoded, row["password_hash"]):
        raise HTTPException(401, "用户名或密码不正确")
    with connect(database_path()) as db, transaction(db, immediate=True):
        old = request.cookies.get(COOKIE, "")
        if old:
            db.execute("DELETE FROM student_sessions WHERE digest=?", (hashlib.sha256(old.encode()).hexdigest(),))
        new_session(db, response, row["id"])
    return public_account(row)


@router.post("/signin")
def signin(data: AutoSignIn, request: Request, response: Response):
    """Unified student-ID login: auto-registers on first login, verifies password on subsequent logins."""
    rate_limit(request, "signin", limit=24)
    username = data.username.strip().lower()
    if not re.fullmatch(r"[a-z0-9_.\-\u4e00-\u9fff]{2,40}", username):
        raise HTTPException(422, "学号或用户名需为 2–40 位字母、数字、汉字或下划线")
    with connect(database_path()) as db:
        migrate_accounts(db)
        row = db.execute("SELECT * FROM student_accounts WHERE username=?", (username,)).fetchone()
    if row:
        encoded = _password(data.password, row["salt"])
        if not secrets.compare_digest(encoded, row["password_hash"]):
            raise HTTPException(401, "密码不正确，请核对后重试")
        with connect(database_path()) as db, transaction(db, immediate=True):
            old = request.cookies.get(COOKIE, "")
            if old:
                db.execute("DELETE FROM student_sessions WHERE digest=?", (hashlib.sha256(old.encode()).hexdigest(),))
            bind_student(db, row["id"], row["curriculum_id"])
            new_session(db, response, row["id"])
        return public_account(row) | {"is_new": False}

    # First login with this student ID -> auto-register and create isolated student_id scope.
    catalog = curricula_catalog()
    default_cid = next(
        (r["key"]["curriculum_id"] for r in catalog if r["key"]["curriculum_id"] == "uibe-2024-080910T-none"),
        catalog[0]["key"]["curriculum_id"] if catalog else "uibe-2024-080910T-none",
    )
    curriculum_id = data.curriculum_id or default_cid
    get_key(curriculum_id)
    display_name = data.display_name.strip() or data.username.strip()
    salt = secrets.token_hex(16)
    encoded = _password(data.password, salt)
    account_id = secrets.token_hex(16)
    try:
        with connect(database_path()) as db, transaction(db, immediate=True):
            migrate_accounts(db)
            db.execute("INSERT INTO student_accounts VALUES(?,?,?,?,?,?)", (
                account_id, username, display_name, encoded, salt, curriculum_id,
            ))
            bind_student(db, account_id, curriculum_id)
            new_session(db, response, account_id)
    except (sqlite3.IntegrityError, ConflictError):
        raise HTTPException(409, "该学号刚刚已被注册，请重新登录") from None
    return {
        "id": account_id,
        "username": username,
        "display_name": display_name,
        "curriculum_id": curriculum_id,
        "is_new": True,
    }


@router.get("/me")
def me(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return public_account(account(request))


@router.post("/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE, "")
    with connect(database_path()) as db, transaction(db, immediate=True):
        db.execute("DELETE FROM student_sessions WHERE digest=?", (hashlib.sha256(token.encode()).hexdigest(),))
    response.delete_cookie(COOKIE, path="/", samesite="strict")
    return {"ok": True}


@router.put("/curriculum")
def select_curriculum(data: CurriculumSelection, request: Request):
    row = account(request)
    with connect(database_path()) as db, transaction(db, immediate=True):
        bind_student(db, row["id"], data.curriculum_id)
        db.execute("UPDATE student_accounts SET curriculum_id=? WHERE id=?", (data.curriculum_id, row["id"]))
    return public_account(row | {"curriculum_id": data.curriculum_id})

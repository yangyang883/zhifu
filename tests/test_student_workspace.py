"""Student-facing account, screenshot-draft and credit-report integration."""
import io
import shutil
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app.business_http import app, initialize_dev
from backend.app.db.connection import connect
from backend.app.db.transactions import transaction
from backend.app.student_auth import COOKIE
from backend.app.student_records import ImageResult, match_draft

KEY = "uibe-2024-080910T-none"
HEADERS = {"X-PathPilot-Request": "student-app"}


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    path = tmp_path_factory.mktemp("student-template") / "db.sqlite"
    initialize_dev(path, phase2=True)
    return path


@pytest.fixture
def env(tmp_path, template, monkeypatch):
    path = tmp_path / "db.sqlite"
    shutil.copyfile(template, path)
    monkeypatch.setenv("PATHPILOT_DEV_DB", str(path))
    monkeypatch.setenv("PATHPILOT_IDENTITY_MODE", "accounts")
    return path


def signup(name="student-one", curriculum=KEY):
    client = TestClient(app, headers=HEADERS)
    response = client.post("/student/register", json={"username": name, "password": "correct-horse-123",
        "display_name": "测试同学", "curriculum_id": curriculum})
    assert response.status_code == 201, response.text
    return client


def save(client, rows, version=None):
    workspace = client.get("/personal-workspace").json()
    return client.post("/personal-workspace/records", json={"curriculum": workspace["curriculum"],
        "state_version": workspace["state_version"] if version is None else version, "records": rows})


def test_registration_login_logout_and_expiry(env):
    c = signup()
    assert c.cookies.get(COOKIE)
    assert c.get("/student/me").json()["username"] == "student-one"
    other = TestClient(app, headers=HEADERS)
    assert other.get("/student/progress").status_code == 401
    assert other.post("/student/login", json={"username":"student-one", "password":"incorrect-password"}).status_code == 401
    assert other.post("/student/login", json={"username":"STUDENT-ONE", "password":"correct-horse-123"}).status_code == 200
    assert c.post("/student/logout").status_code == 200
    assert c.get("/personal-workspace").status_code == 401
    assert other.get("/student/me").status_code == 200
    with connect(env) as db, transaction(db):
        db.execute("UPDATE student_sessions SET expires=?", (int(time.time())-1,))
    assert other.get("/student/me").status_code == 401


def test_duplicate_username_csrf_and_session_cookie(env, monkeypatch):
    monkeypatch.setenv("PATHPILOT_SECURE_COOKIES", "1")
    c = TestClient(app, base_url="https://testserver", headers=HEADERS)
    data={"username":"student-one","password":"correct-horse-123","display_name":"同学","curriculum_id":KEY}
    response=c.post("/student/register",json=data)
    assert response.status_code==201
    cookie=response.headers["set-cookie"].lower()
    assert all(flag in cookie for flag in ("httponly", "secure", "samesite=strict"))
    assert c.post("/student/register",json=data|{"username":"STUDENT-ONE"}).status_code==409
    assert TestClient(app).post("/student/register",json=data).status_code==403
    assert c.put("/student/curriculum",headers={"Sec-Fetch-Site":"cross-site"},json={"curriculum_id":KEY}).status_code==403


def test_account_and_curriculum_isolation(env):
    alice,bob=signup("alice"),signup("bob")
    assert save(alice,[{"code":"CMP330","status":"PASSED"}]).status_code==200
    assert alice.get("/student/progress").json()["earned"]==4
    assert bob.get("/student/progress",headers={"X-Local-Workspace":"workflow-demo"}).json()["earned"]==0
    session=alice.post("/sessions").json()["session_id"]
    assert bob.get("/sessions/"+session).status_code in (403,404)
    assert alice.put("/student/curriculum",json={"curriculum_id":"uibe-2025-080717T-none"}).status_code==200
    assert alice.get("/student/progress").json()["earned"]==0
    alice.put("/student/curriculum",json={"curriculum_id":KEY})
    assert alice.get("/student/progress").json()["earned"]==4


def test_credit_math_dedup_status_and_complete_records(env):
    c=signup()
    rows=[{"code":"CMP330","status":"PASSED","grade":88},
          {"code":"GED200","status":"PASSED"},{"code":"BDT209","status":"IN_PROGRESS"}]
    assert save(c,rows).status_code==200
    first=c.get("/student/progress").json()
    assert first["earned"]==5 and first["in_progress"]==4
    general=next(m for m in first["modules"] if m["name"]=="通识课程")
    core=next(m for m in first["modules"] if m["name"]=="核心通识课程")
    assert general["earned"]==core["earned"]==1
    assert first["completeness"]=="PARTIAL" and general["status"]=="estimate"
    assert save(c,rows).status_code==200
    assert c.get("/student/progress").json()["earned"]==5
    assert save(c,[{"code":"GED200","status":"FAILED"}],version=0).status_code==409
    assert save(c,[{"code":"GED200","status":"PASSED","grade":40}]).status_code==422
    assert save(c,[{"code":"GED200","status":"IN_PROGRESS","grade":80}]).status_code==422
    assert save(c,[{"code":"GED200","status":"PASSED"}]*2).status_code==422
    w=c.get("/personal-workspace").json()
    assert c.put("/personal-workspace/completeness",json={"curriculum":w["curriculum"],"state_version":w["state_version"],"status":"DECLARED_COMPLETE"}).status_code==200
    assert c.get("/student/progress").json()["completeness"]=="DECLARED_COMPLETE"
    audit=c.get("/personal-workspace").json()["diagnosis"]["audit"]
    assert any("通识课程已获 1" in i["message"] for i in audit["rule_issues"])


def test_every_curriculum_and_digital_trade_rules(env):
    c=signup()
    entries=c.get("/student/curricula").json()
    assert len(entries)==15
    for entry in entries:
        cid=entry["key"]["curriculum_id"]
        assert c.put("/student/curriculum",json={"curriculum_id":cid}).status_code==200
        progress=c.get("/student/progress")
        assert progress.status_code==200, (cid,progress.text)
        assert progress.json()["earned"]==0
        assert len(c.get("/student/courses").json())>400
    c.put("/student/curriculum",json={"curriculum_id":"uibe-2024-080910T-数字贸易实验班"})
    modules={m["name"]:m for m in c.get("/student/progress").json()["modules"]}
    assert modules["数学"]["required"]==12
    assert modules["专业课程"]["required"]==62
    assert modules["专业课程"]["evidence"]["page"]==13


def test_timetable_cannot_become_passed_and_matching_is_conservative():
    catalog={"CMP330":{"name":"程序设计基础","credits":4},"MAT108":{"name":"高等数学（一）","credits":4}}
    data=ImageResult.model_validate({"document_type":"timetable","courses":[
        {"name":"程序设计基础","code":"CMP330","status":"PASSED","grade":99},
        {"name":"高等数学(一)","code":"","status":"PASSED"},
        {"name":"不匹配的课","code":"CMP330"}]})
    rows=match_draft(data,catalog)
    assert rows[0]["status"]=="UNKNOWN" and rows[0]["grade"] is None
    assert rows[1]["code"]=="MAT108"
    assert rows[2]["code"]=="" and not rows[2]["selected"]


def test_recognition_draft_is_not_saved(env,monkeypatch):
    c=signup()
    from backend.app import student_records as module
    monkeypatch.setattr(module,"recognize_image",lambda raw,catalog:ImageResult.model_validate({"document_type":"transcript","courses":[{"name":"程序设计基础","code":"CMP330","grade":88}]}))
    response=c.post("/student/recognize",content=b"image bytes",headers={"Content-Type":"image/png"})
    assert response.status_code==200
    assert response.json()["rows"][0]["status"]=="PASSED"
    assert c.get("/student/progress").json()["earned"]==0
    assert c.get("/student/source",params={"file":"../../.env"}).status_code==404


def test_vision_request_and_invalid_images(env,monkeypatch):
    from backend.app import student_records as module
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as invalid:
        module.recognize_image(b"not an image")
    assert invalid.value.status_code==422
    monkeypatch.setenv("QWEN_VISION_API_KEY","test-fixture-key")
    sent={}
    class Client:
        def __init__(self,**kw): pass
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def post(self,url,**kw):
            sent.update(kw["json"])
            import httpx
            return httpx.Response(200,request=httpx.Request("POST",url),json={"choices":[{"finish_reason":"stop","message":{"content":'{"document_type":"timetable","courses":[{"name":"程序设计基础"}]}'}}]})
    monkeypatch.setattr(module.httpx,"Client",Client)
    buffer=io.BytesIO();Image.new("RGB",(300,200),"white").save(buffer,format="PNG")
    result=module.recognize_image(buffer.getvalue())
    assert result.document_type=="timetable"
    assert sent["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")

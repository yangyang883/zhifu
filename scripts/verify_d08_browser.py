
import httpx, json, os, secrets, subprocess, sys, tempfile, time
from pathlib import Path
from backend.app.business_http import initialize_dev
from backend.app.db.connection import connect
from backend.app.db.repository import CourseRecordRepository, SessionRepository, StagedCurriculumRepository, StudentRepository
from backend.app.contracts.v3 import StudentProfile
from backend.app.db.transactions import transaction
from scripts.verify_d07_qwen_http import TARGET
root = Path.cwd()
env_file = Path(os.environ.get("D08_QWEN_ENV", ".env"))
for line in (env_file.read_text(encoding="utf-8-sig").splitlines() if env_file.is_file() else []):
    name, _, value = line.partition("=")
    if name in {"QWEN_BASE_URL", "QWEN_MODEL", "QWEN_API_KEY"}:
        os.environ.setdefault(name, value.strip().strip("\"'"))
mode = os.environ.get("D08_MODE", "qwen")
out = root / "artifacts/system-v1/d08" / (mode + "-scenario" if os.environ.get("D08_SCENARIO_ONLY") else mode)
out.mkdir(parents=True, exist_ok=True)
(out / "trace.jsonl").unlink(missing_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    db = Path(tmp) / "d08.sqlite"
    initialize_dev(db, phase2=True, cohort=2025)
    with connect(db) as con, transaction(con, immediate=True):
        row = StagedCurriculumRepository(con).payload(TARGET)["courses"][0]
        SessionRepository(con).add("workflow-demo", "synthetic-transcript")
        StudentRepository(con).add(StudentProfile(student_id="second-synthetic-student", cohort=2025,
            major_code=TARGET.major_code, program_track=TARGET.program_track, curriculum=TARGET))
        SessionRepository(con).add("second-synthetic-student", "second-student-session")
        CourseRecordRepository(con).add("workflow-demo", "synthetic-transcript", row["code"], completion_status="PASSED", source="simulated", simulated=True)
    env = os.environ | dict(PATHPILOT_IDENTITY_MODE="isolated-dev", PATHPILOT_DEV_DB=str(db), PATHPILOT_DEV_TOKEN=secrets.token_hex(32), PATHPILOT_AI_MODE=mode, D07_TRACE_FILE=str(out/"trace.jsonl"), VITE_API_MODE="api", D08_OUTPUT=str(out), D08_GROUP=row["category"], D08_MODE=mode)
    front = {k:v for k,v in env.items() if not k.startswith("QWEN_")}
    processes = []
    try:
        with (out/"uvicorn.log").open("w") as backend_log, (out/"vite.log").open("w") as vite_log:
            processes.append(subprocess.Popen([sys.executable,"-m","scripts.verify_d07_qwen_http","--serve","8000"],env=env,stdout=backend_log,stderr=backend_log))
            processes.append(subprocess.Popen(["node","node_modules/vite/bin/vite.js","--host","127.0.0.1","--port","5186","--strictPort"],cwd="frontend",env=front,stdout=vite_log,stderr=vite_log))
            for port, route in [(8000,"health"),(5186,"")]:
                for _ in range(80):
                    if any(p.poll() is not None for p in processes):
                        raise RuntimeError("Service exited during startup")
                    try:
                        httpx.get(f"http://127.0.0.1:{port}/{route}",timeout=.5).raise_for_status()
                        break
                    except httpx.HTTPError:
                        time.sleep(.15)
                else:
                    raise RuntimeError("Service unavailable")
            with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False) as http:
                (out/"openapi.json").write_bytes(http.get("/openapi.json").content)
                (out/"scope.json").write_text(json.dumps({"missing_auth":http.get("/curricula").status_code,"unknown_session":http.get("/sessions/missing",headers={"Authorization":"Bearer "+env["PATHPILOT_DEV_TOKEN"]}).status_code}))
            result = subprocess.run(["node","scripts/verify-d08-browser.cjs"],cwd="frontend",env=front,timeout=390)
            with connect(db) as con:
                checks = {"board":"SELECT session_id,turn,state_version FROM session_board","student":"SELECT student_id,state_version FROM students","turns":"SELECT session_id,revision,state_json FROM chat_turn_state","memory":"SELECT memory_id,status,simulated,source FROM student_memory","candidates":"SELECT state_version,candidate_id,payload FROM planner_candidates"}
                (out/"sqlite.json").write_text(json.dumps({k:[dict(r) for r in con.execute(q)] for k,q in checks.items()},indent=2),encoding="utf-8")
            sys.exit(result.returncode)
    finally:
        for process in reversed(processes):
            process.terminate()
            process.wait(timeout=10)

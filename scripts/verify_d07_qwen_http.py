"""Run the D07 business workflow through local Uvicorn and real Qwen."""
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

from ai import errors
from ai.intent_parser import IntentParser
from ai.prompts.pathpilot_v1_2 import PROMPT_VERSION, PROMPT_FINGERPRINT
from ai.provider import ProviderConfig, QwenProvider
from backend.app import business_http
from backend.app.contracts.v3 import CurriculumKey
from backend.app.db.connection import connect
from backend.app.db.repository import CourseRecordRepository, SessionRepository, StagedCurriculumRepository
from backend.app.db.transactions import transaction

TARGET = CurriculumKey(cohort=2025, major_code="080910T", program_track="none",
                       curriculum_id="uibe-2025-080910T-none", curriculum_version="1")


def serve():
    import uvicorn
    from importlib import import_module

    workflow = import_module("backend.app.planning_workflow")
    provider, solve = QwenProvider.chat_json, workflow.solve
    parse = IntentParser.parse_with_execution
    secret = ProviderConfig.from_env().api_key
    evidence = Path(os.environ["D07_TRACE_FILE"])

    def save(event):
        with evidence.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=True).replace(secret, "[REDACTED]") + "\n")

    def traced_provider(self, messages, **kwargs):
        start = time.perf_counter()
        try:
            response = provider(self, messages, **kwargs)
        except errors.AIError as exc:
            save(dict(kind="model", error=exc.code, latency_ms=round((time.perf_counter()-start)*1000, 2)))
            raise
        save(dict(kind="model", request_id=response.request_id, model=response.model,
                  latency_ms=response.latency_ms, raw_output=response.content))
        return response

    def traced_solve(request, context):
        result = solve(request, context)
        save(dict(kind="planner", input=request.model_dump(mode="json"), status=result.status,
                  scope=context.curriculum.model_dump(), catalog_count=len(context.courses),
                  offerings=len(context.offerings)))
        return result

    def traced_parse(self, text, context):
        if context.pending_memory is not None:
            save(dict(kind="pending_context", value=context.pending_memory.model_dump(mode="json")))
        try:
            native, execution = parse(self, text, context)
        except errors.AIError as exc:
            save(dict(kind="parser_error", code=exc.code, request_id=context.request_id,
                      detail=exc.detail))
            raise
        save(dict(kind="native_intent", value=native.model_dump(mode="json")))
        return native, execution

    IntentParser.parse_with_execution = traced_parse
    QwenProvider.chat_json = traced_provider
    workflow.solve = traced_solve
    uvicorn.run(business_http.app, host="127.0.0.1", port=int(sys.argv[2]), access_log=False)


def main():
    config = ProviderConfig.from_env()
    config.check_real_call()
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "d07.sqlite"
        trace = Path(folder) / "trace.jsonl"
        business_http.initialize_dev(db, phase2=True, cohort=2025)
        with connect(db) as cx, transaction(cx, immediate=True):
            catalog = StagedCurriculumRepository(cx).payload(TARGET)
            course = catalog["courses"][0]
            SessionRepository(cx).add("workflow-demo", "synthetic-transcript")
            CourseRecordRepository(cx).add("workflow-demo", "synthetic-transcript", course["code"],
                                          completion_status="PASSED", source="simulated", simulated=True)
        token = secrets.token_hex(32)
        env = os.environ | dict(PATHPILOT_IDENTITY_MODE="isolated-dev", PATHPILOT_DEV_DB=str(db),
                                PATHPILOT_DEV_TOKEN=token, PATHPILOT_AI_MODE="qwen", D07_TRACE_FILE=str(trace))
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = subprocess.Popen([sys.executable, "-m", "scripts.verify_d07_qwen_http", "--serve", str(port)],
                                  env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=90,
                              headers={"Authorization": f"Bearer {token}"}, trust_env=False) as http:
                for _ in range(60):
                    try:
                        opened = http.post("/sessions")
                        opened.raise_for_status()
                        break
                    except httpx.ConnectError:
                        if server.poll() is not None:
                            raise RuntimeError("Uvicorn exited during startup")
                        time.sleep(.1)
                else:
                    raise RuntimeError("Uvicorn unavailable")
                session = opened.json()["session_id"]
                group = course["category"]
                messages = [
                    "请帮我看看目前的学分完成情况。",
                    "帮我规划下学期的课程，我希望尽量修18个学分。",
                    "把目标学分改成15，其他要求保持不变。",
                    f"我希望以后都优先选择{group}。",
                    "确认刚才的长期偏好。",
                    "按照我的长期偏好重新规划下学期课程。",
                    "下学期必须修6到8个学分。",
                    "改成必须修3个学分，其他条件保持不变。",
                    "取消刚才的学分限制。",
                    "随便看看。",
                    "请正式确认刚才那个规划。",
                ]
                turns, offset = [], 0
                lifecycle = "--memory-lifecycle" in sys.argv
                if lifecycle:
                    messages[4:4] = ["请按当前条件规划下学期课程。"]
                    messages.extend(["@new-session", "请按我的已确认偏好规划下学期课程。",
                                     "@delete", "请重新规划下学期课程。"])
                memory_id = None
                tokens = []
                while messages:
                    message = messages.pop(0)
                    if message == "@new-session":
                        session = http.post("/sessions").json()["session_id"]
                        continue
                    if message == "@delete":
                        if memory_id is None:
                            continue
                        message = "删除记忆 " + memory_id
                    version = http.get(f"/sessions/{session}").json()["state_version"]
                    start = time.perf_counter()
                    request = {"session_id": session, "message": message}
                    res = http.post("/chat/turn", headers={"X-State-Version": str(version)}, json=request)
                    elapsed = round((time.perf_counter()-start)*1000, 2)
                    events = trace.read_text(encoding="utf-8").splitlines() if trace.exists() else []
                    with connect(db) as cx:
                        state = cx.execute("SELECT revision,state_json FROM chat_turn_state WHERE session_id=?",
                                           (session,)).fetchone()
                        memories = [dict(row) for row in cx.execute(
                            "SELECT memory_id,source,status,simulated FROM student_memory WHERE student_id=?",
                            ("workflow-demo",))]
                    turns.append(dict(request=request, http_status=res.status_code, http_ms=elapsed,
                                      version_before=version,
                                      version_after=http.get(f"/sessions/{session}").json()["state_version"],
                                      response=res.json() if "application/json" in res.headers.get("content-type", "") else {"error": "non-json response"}, events=[json.loads(e) for e in events[offset:]],
                                      conversation=dict(state) if state else None, memories=memories))
                    offset = len(events)
                    response = turns[-1]["response"]
                    if response.get("memory_candidates"):
                        memory_id = response["memory_candidates"][0]["memory_id"]
                    if lifecycle and message in ("确认刚才的长期偏好。", "删除记忆 " + str(memory_id)):
                        authorization = re.search(r"确认 ([a-f0-9]{32})", response.get("message", ""))
                        if authorization:
                            tokens.append(authorization[1])
                            messages.insert(0, "确认 " + authorization[1])
                rejected = http.post("/chat/turn", headers={"X-State-Version": "0"},
                                     json={"session_id": "unowned-session", "message": "查学分"})
                output = dict(integration_sha=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                              model=config.model, prompt_version=PROMPT_VERSION, prompt_fingerprint=PROMPT_FINGERPRINT,
                              fixture={"curriculum": TARGET.model_dump(), "course": course["code"],
                                       "record_source": "SIMULATED", "category": group},
                              turns=turns, unowned_session_status=rejected.status_code)
                serialized = json.dumps(output, ensure_ascii=True, indent=2)
                for secret in (config.api_key, token, *tokens):
                    serialized = serialized.replace(secret, "[REDACTED]")
                Path(os.environ.get("D07_OUTPUT", "artifacts/system-v1/d07-real-qwen-http.json")).write_text(serialized+"\n", encoding="utf-8")
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    serve() if "--serve" in sys.argv else main()

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.app.business_http import initialize_dev


def main():
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "workflow.sqlite"
        initialize_dev(db, phase2="--phase2" in sys.argv)
        token = os.urandom(32).hex()
        env = os.environ | {"PATHPILOT_IDENTITY_MODE": "isolated-dev",
                            "PATHPILOT_DEV_DB": str(db), "PATHPILOT_DEV_TOKEN": token}
        port = 18765
        with subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.app.business_http:app",
                               "--host", "127.0.0.1", "--port", str(port), "--no-access-log"], env=env) as server:
            try:
                def call(path, data=None, *, auth=True, version=0):
                    headers = {"Content-Type": "application/json", "X-State-Version": str(version)}
                    if auth:
                        headers["Authorization"] = f"Bearer {token}"
                    request = Request(f"http://127.0.0.1:{port}{path}", headers=headers,
                                      data=json.dumps(data).encode() if data is not None else None)
                    try:
                        with urlopen(request, timeout=15) as response:
                            return response.status, json.load(response)
                    except HTTPError as exc:
                        return exc.code, json.load(exc)

                for _ in range(40):
                    if server.poll() is not None:
                        raise RuntimeError("Uvicorn exited")
                    try:
                        health = call("/health", auth=False)
                        break
                    except OSError:
                        time.sleep(0.1)
                else:
                    raise RuntimeError("Uvicorn did not start")
                denied = call("/sessions", {}, auth=False)
                created = call("/sessions", {})
                turn = {"message": "请规划下学期", "session_id": created[1]["session_id"]}
                forbidden = call("/chat/turn", turn | {"session_id": "unowned"})
                planning = call("/chat/turn", turn)
                assert (health[0], denied[0], created[0], forbidden[0], planning[0]) == (200, 401, 201, 403, 200)
                assert planning[1]["planning"]["enumerated_count"] > 0
                credit_turns = []
                if "--credit-limits" in sys.argv:
                    messages = ("尽量修18学分", "必须修6到8学分", "改成必须修3学分",
                                "不超过16学分", "取消刚才的学分上限", "最少20学分、最多10学分")
                    for version, message in enumerate(messages):
                        status, body = call("/chat/turn", turn | {"message": message}, version=version)
                        assert status == 200
                        result = body.get("planning") or {}
                        credit_turns.append(dict(message=message, state_version=version, status=body["status"],
                            delta=body["state_delta"], planning_status=result.get("planning_status"),
                            candidates=result.get("plan_candidates"), clarification=body.get("clarification")))
                    assert credit_turns[-1]["status"] == "clarify"
                    simulation = call("/chat/turn", turn | {"message": "如果下学期少修3学分"}, version=5)
                    assert simulation[0] == 200 and simulation[1]["planning"]["scenario_diff"] is not None
                    assert call("/sessions/" + turn["session_id"])[1]["state_version"] == 5
                print(json.dumps({"credit_turns": credit_turns, "simulation": simulation if credit_turns else None,"health": health, "unauthenticated": denied, "create_session": created,
                                  "unowned_session": forbidden, "request": turn, "response": planning},
                                 ensure_ascii=True, indent=2))
            finally:
                server.terminate()


if __name__ == "__main__":
    main()

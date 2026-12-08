"""D7 第 7 项：通过**实际 HTTP 接口**跑真实 Qwen 多轮业务测试。

与 `real_qwen_probe.py` 的区别是这一层起了真正的 uvicorn 进程、走 TCP，请求经
`/chat/turn` 进入 `AgentOrchestrator`，因此能同时验证三件事：

1. 真实模型产出的意图能不能过 HTTP 层的契约校验（`ChatTurnResponse`）；
2. AI 侧产出的 `credit_bounds` 在 `state_delta` 里**到底有没有落地**——
   这是组员4 点名的断点，本脚本把每一轮 `intent.constraints` 与 `state_delta` 并排列出来，
   断在哪一环一眼能看见；
3. 会话状态版本（`X-State-Version`）在真实多轮里是否按预期递增。

用法：

    python scripts/member1/http_qwen_rounds.py                 # 默认 6 轮
    python scripts/member1/http_qwen_rounds.py --keep-db       # 保留 sqlite 便于复现

前提：仓库根 `.env` 里有 `QWEN_*`，环境里已装 fastapi/uvicorn/httpx。
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import httpx  # noqa: E402

from ai.intent_schema import PROMPT_VERSION  # noqa: E402
from ai.prompts import PROMPT_FINGERPRINT  # noqa: E402

OUT_DIR = REPO_ROOT / "artifacts" / "member1-d07-credit-bounds"
DEV_TOKEN = "d7-credit-bounds-token-0123456789abcdef"

#: 多轮剧本：前四轮走学分上下限（断点核心），第五轮撤销，第六轮走非法区间澄清。
ROUNDS: list[tuple[str, str]] = [
    ("这学期尽量修 18 学分", "软目标：应落 goal.target_credits"),
    ("这学期至少得修 18 学分", "硬下限：应落 constraints.credit_bounds 的 min_credits"),
    ("最多别超过 22 学分", "局部修改：只改上限"),
    ("就把学分固定在 18 学分吧", "固定学分：min == max"),
    ("取消学分限制", "撤销：应产生 REMOVE 的 StateDelta"),
    ("这学期最少 20 最多 10 学分", "非法区间：应转澄清，不产生 delta"),
]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def init_database(path: Path) -> None:
    from backend.app.business_http import initialize_dev

    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    initialize_dev(path)


def wait_health(base: str, timeout: float = 30.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    last: Exception | None = None
    while time.time() < deadline:
        try:
            response = httpx.get(f"{base}/health", timeout=2.0)
            if response.status_code == 200:
                return response.json()
        except Exception as exc:  # 服务还没起来
            last = exc
        time.sleep(0.2)
    raise RuntimeError(f"服务未在 {timeout}s 内就绪：{last}")


def summarize_turn(body: dict[str, Any]) -> dict[str, Any]:
    """把一轮响应压成可核对的形状：意图说什么 vs 状态改了什么。"""

    intent = body.get("intent") or {}
    delta = body.get("state_delta") or []
    return {
        "status": body.get("status"),
        "intent_type": intent.get("intent_type"),
        "requires_confirmation": intent.get("requires_confirmation"),
        "clarification": (intent.get("clarification_info") or {}),
        "intent_constraints": intent.get("constraints") or [],
        "entities_goal": (intent.get("entities") or {}).get("goal"),
        "state_delta": delta,
        # D7 判据：约束到没到 state。到不了说明 gateway/规划还没接这一环，
        # 不是"AI 没解析出来"——两者必须分开看，否则会互相背锅。
        "bounds_written_to_state": any(
            item.get("target") == "constraints.credit_bounds" for item in delta
        ),
        "planning_status": (body.get("planning") or {}).get("planning_status"),
        "error": body.get("error"),
        "source": body.get("source"),
        "prompt_version": intent.get("prompt_version"),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="真实 HTTP + 真实 Qwen 多轮业务测试（D7）")
    ap.add_argument("--rounds", type=int, default=len(ROUNDS))
    ap.add_argument("--keep-db", action="store_true", help="保留 sqlite")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    db_path = OUT_DIR / "http-business.sqlite"
    init_database(db_path)

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = os.environ | {
        "PATHPILOT_IDENTITY_MODE": "isolated-dev",
        "PATHPILOT_DEV_TOKEN": DEV_TOKEN,
        "PATHPILOT_DEV_DB": str(db_path),
        "PATHPILOT_AI_MODE": "qwen",
    }
    log = (OUT_DIR / "http-server.log").open("w", encoding="utf-8")
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app.business_http:app",
         "--host", "127.0.0.1", "--port", str(port), "--log-level", "info"],
        cwd=str(REPO_ROOT), env=env, stdout=log, stderr=subprocess.STDOUT,
    )

    evidence: dict[str, Any] = {
        "prompt_version": PROMPT_VERSION,
        "prompt_fingerprint": PROMPT_FINGERPRINT,
        "ai_mode": "qwen",
        "base_url": base,
        "rounds": [],
    }
    try:
        evidence["health"] = wait_health(base)
        headers = {"Authorization": f"Bearer {DEV_TOKEN}"}
        session = httpx.post(f"{base}/sessions", headers=headers, timeout=10.0)
        evidence["session"] = [session.status_code, session.json()]
        session_id = session.json()["session_id"]
        version = session.json()["state_version"]

        for index, (text, note) in enumerate(ROUNDS[:args.rounds], start=1):
            # 每一轮都重新取版本：空 delta 的轮次（澄清、只读）不会推进 version，
            # 按"轮次 +1"猜必然 409。
            version = httpx.get(f"{base}/sessions/{session_id}", headers=headers,
                                timeout=10.0).json()["state_version"]
            turn_headers = headers | {"X-State-Version": str(version)}
            started = time.perf_counter()
            response = httpx.post(
                f"{base}/chat/turn", headers=turn_headers,
                json={"message": text, "session_id": session_id}, timeout=120.0,
            )
            latency = round((time.perf_counter() - started) * 1000, 1)
            body = response.json()
            row = {
                "turn": index, "user_text": text, "note": note,
                "http_status": response.status_code, "latency_ms": latency,
                **summarize_turn(body),
            }
            evidence["rounds"].append(row)
            print(f"  #{index} [{response.status_code}] {text[:16]:<16s} -> "
                  f"{row['intent_type']} / 约束 {len(row['intent_constraints'])} 条 / "
                  f"state_delta {len(row['state_delta'])} 条 / "
                  f"bounds 落地={'是' if row['bounds_written_to_state'] else '否'}")
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
        log.close()

    (OUT_DIR / "http-qwen-rounds.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    if not args.keep_db:
        db_path.unlink(missing_ok=True)

    written = sum(1 for row in evidence["rounds"] if row["bounds_written_to_state"])
    parsed = sum(1 for row in evidence["rounds"] if row["intent_constraints"]
                 or (row["entities_goal"] or {}).get("target_credits"))
    # 澄清轮会带 INTENT_CLARIFICATION_REQUIRED，那是预期业务码，不算失败
    failed = [row for row in evidence["rounds"]
              if row["error"] and not row["clarification"]]
    print(f"\n解析出学分意图：{parsed}/{len(evidence['rounds'])}")
    print(f"写入 constraints.credit_bounds 的轮次：{written}/{len(evidence['rounds'])}")
    if failed:
        print(f"HTTP/契约错误轮次：{len(failed)}（详见 http-qwen-rounds.json）")
    print(f"证据：{OUT_DIR / 'http-qwen-rounds.json'}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())

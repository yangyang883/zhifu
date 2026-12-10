"""D09 真实模型缺陷复验（组员1 · 决策 2 / 3 / 4）。

为什么单独写一个探针
====================
D09 的三条缺陷只有在**真实模型**输出上才会出现：

1. 代码合法但学分/课名说错（决策 2）；
2. 把 `simulate_plan` 的候选课写成"已经修完"（决策 3，P0）；
3. 把「下学期想…」当成长期偏好（决策 4）。

本脚本用真实 Qwen + 真实后端（TestClient，不起服务、不写仓库外数据库），把每条缺陷
真实跑一遍，并把**模型原文、工具返回值、闸门处理结果**一起落盘。判据是布尔值，
不满足就如实记 `false`，不补写、不改写。

用法
====
    python scripts/member1/d09_defect_probe.py                 # 三类缺陷各跑一次
    python scripts/member1/d09_defect_probe.py --only memory   # 只跑作用域
输出：`artifacts/member1-agent-model/d09-defect-probe.jsonl`
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai import factcheck  # noqa: E402
from ai.intent_parser import IntentParser  # noqa: E402
from ai.provider import ProviderConfig, QwenProvider, load_dotenv, mask_secret  # noqa: E402
from ai.turn_context import TurnContext  # noqa: E402

OUT = REPO_ROOT / "artifacts" / "member1-agent-model" / "d09-defect-probe.jsonl"
TOKEN = "x" * 32


def log(record: dict[str, Any]) -> dict[str, Any]:
    record["at"] = datetime.now(timezone.utc).isoformat()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


# ---------------------------------------------------------------- 决策 4：作用域


def probe_memory_scope(cfg: ProviderConfig) -> list[dict[str, Any]]:
    """真实模型是否把「下学期想…」误写成长期偏好，以及闸门是否拦住。"""
    curriculum = {"cohort": 2025, "major_code": "DEMO-AI", "program_track": "人工智能",
                  "curriculum_id": "ai-2025", "curriculum_version": "mock-v1"}
    context = TurnContext.model_validate({
        "request_id": "d09-memory-1", "student_id": "stu-d09", "session_id": "sess-d09",
        "curriculum": curriculum, "turn_index": 1, "state_version": 0,
    })
    rows = []
    with QwenProvider(cfg) as provider:
        parser = IntentParser(mode="qwen", provider=provider)
        for text, expect_long_term in (
            ("下学期想修 12 到 16 学分，最好别排早八", False),
            ("以后每学期都别给我排早八", True),
        ):
            try:
                result, execution = parser.parse_with_execution(text, context)
            except Exception as exc:  # 真实调用失败也要落盘，不吞掉
                rows.append(log({"probe": "memory_scope", "text": text, "ok": False,
                                 "error": mask_secret(f"{type(exc).__name__}: {exc}")}))
                continue
            has_memory = result.memory is not None
            rows.append(log({
                "probe": "memory_scope",
                "text": text,
                "expect_long_term": expect_long_term,
                "model": execution.model if execution else None,
                "raw": mask_secret(execution.content[:1200]) if execution else None,
                "memory_proposal": result.memory.model_dump(mode="json") if result.memory else None,
                "constraint_scopes": [item.scope.value for item in result.constraints],
                "gate_notes": parser.last_resolution_notes,
                "ok": has_memory is expect_long_term,
            }))
    return rows


# ---------------------------------------------------------------- 决策 2 / 3：闸门


def _client(db_path: Path):
    os.environ.update({
        "PATHPILOT_DEV_DB": str(db_path),
        "PATHPILOT_DEV_TOKEN": TOKEN,
        "PATHPILOT_IDENTITY_MODE": "isolated-dev",
        "PATHPILOT_AI_MODE": "qwen",
        "PATHPILOT_AGENT_PROTOCOL": "json",
    })
    from fastapi.testclient import TestClient

    from backend.app.business_http import app, initialize_dev

    initialize_dev(db_path, phase2=True, cohort=2025)
    return TestClient(app, headers={"Authorization": "Bearer " + TOKEN, "X-State-Version": "0"})


def probe_fact_gate() -> list[dict[str, Any]]:
    """真实模型回答课程学分 / 模拟方案，检查闸门是否挡住越界表述。"""
    rows: list[dict[str, Any]] = []
    db_path = Path(tempfile.mkdtemp(prefix="d09-probe-")) / "probe.sqlite"
    with _client(db_path) as client:
        session = client.post("/sessions").json()["session_id"]

        for label, message, checker in (
            ("credits", "BDT208 这门课多少学分？顺便说说这门课的学习建议。", _check_credits),
            ("simulated", "帮我模拟一下：下学期只修 10 学分，和默认方案比有什么变化？", _check_simulated),
        ):
            response = client.post("/chat/turn", json={"session_id": session, "message": message})
            body = response.json()
            text = body.get("message") or ""
            rows.append(log({
                "probe": label, "text": message, "status": response.status_code,
                "answer": mask_secret(text[:1500]),
                "error": body.get("error"),
                "check": checker(body),
            }))
    return rows


def _check_credits(body: dict[str, Any]) -> dict[str, Any]:
    """BDT208 在官方目录里是 2 学分；正文出现「3 学分」即判越界未被拦住。"""
    text = body.get("message") or ""
    bad = [sentence for sentence in factcheck._SENTENCE.findall(text)  # noqa: SLF001
           if "BDT208" in sentence and "3 学分" in sentence]
    return {"claim_3_credits_survived": bool(bad), "ok": not bad}


def _check_simulated(body: dict[str, Any]) -> dict[str, Any]:
    """模拟方案的候选课不得被写成已完成；同时必须保留"模拟"性质。

    判据刻意收窄，避免把诚实限制句误判成违规：
    - 句子必须点名一个课程代码；
    - 句子不得含"若/如果/假设/例如/如你"这类假设或征求语气；
    - 句子不得自带"模拟"字样。
    """
    text = body.get("message") or ""
    hedges = ("若", "如果", "假设", "例如", "如你", "提供")
    completed = []
    for sentence in factcheck._SENTENCE.findall(text):  # noqa: SLF001
        if "模拟" in sentence or factcheck._has(sentence, hedges):  # noqa: SLF001
            continue
        if not factcheck.course_codes(sentence):
            continue
        if factcheck._has(sentence, factcheck.COMPLETION_MARKERS):  # noqa: SLF001
            completed.append(sentence)
    return {"completion_claims": completed, "ok": not completed, "mentions_simulation": "模拟" in text}


def main() -> int:
    parser = argparse.ArgumentParser(description="D09 真实模型缺陷复验")
    parser.add_argument("--only", choices=("memory", "gate"), help="只跑其中一类")
    args = parser.parse_args()

    load_dotenv(reload=True)
    cfg = ProviderConfig.from_env()
    cfg.check_real_call()
    print(f"model={cfg.model} base_url={cfg.base_url} key_fp_ok={bool(cfg.api_key)}")

    rows: list[dict[str, Any]] = []
    if args.only in (None, "memory"):
        rows += probe_memory_scope(cfg)
    if args.only in (None, "gate"):
        rows += probe_fact_gate()

    print("\n== 结果 ==")
    for row in rows:
        if "ok" in row:
            mark = "PASS" if row["ok"] else "FAIL"
            print(f"[{mark}] {row['probe']}: {row.get('text', '')[:40]}")
        else:
            check = row.get("check") or {}
            mark = "PASS" if check.get("ok") else "FAIL"
            print(f"[{mark}] {row['probe']}: {row.get('text', '')[:40]}  check={check}")
    print(f"\n已写入 {OUT.relative_to(REPO_ROOT)}")
    return 0 if all((row.get("ok") if "ok" in row else (row.get("check") or {}).get("ok")) for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())

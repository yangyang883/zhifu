"""组员1 · 十天清单 D10：两届不同专业的真实 Qwen 多轮复验。

为什么需要这个脚本
==================
`d10_capability_probe.py` 只跑 `cohort=2025` 一个届别，十个清单 D10 要求的是
"两届不同专业真实多轮复验"，且真实成功案例**不能与 Mock 混淆**。本脚本对
2024/2025 各挑两个专业，各建独立空库、独立会话，发真实 `/chat/turn`，把
`intent.source`、`model`、`prompt_version`、`request_id` 一并落盘——只要有一条
`source` 不是 `qwen`，证据就作废，不允许把 Mock 混进来充数。

学生身份怎么绑的（必须说清）
============================
HTTP 层没有"改绑专业"的产品接口，`initialize_dev` 只把 `workflow-demo` 绑到
`uibe-<届>-080910T-none`。本脚本是**开发夹具**：初始化后直接把该学生行改绑到目标
方案（同届、program_track=none、目录中真实存在的 curriculum_id），再新建会话。
它不绕过任何正式授权流程——因为这里没有任何正式动作（确认/回滚/记忆写入），
只有只读问答与意图解析。`authorization` 里显式记录 `fixture_rebind=true`。

用法
====
    python scripts/member1/d10_two_cohort_live.py            # 真实调用，写 artifacts
    python scripts/member1/d10_two_cohort_live.py --dry-run  # 只列计划，不建库不联网

输出：`artifacts/live_final_2024_2025.json`
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUT = ROOT / "artifacts" / "live_final_2024_2025.json"
TOKEN = uuid4().hex + uuid4().hex  # 64 hex，满足 development_identity 的 len>=32

RUNS = [
    {
        "cohort": 2024, "major_code": "080910T", "major_name": "数据科学与大数据技术",
        "turns": ["我这学期想修 16 学分，尽量别排早八", "帮我把目标改成 18 学分"],
    },
    {
        "cohort": 2024, "major_code": "080717T", "major_name": "人工智能",
        "turns": ["帮我规划下学期的课", "我离毕业还差多少学分"],
    },
    {
        "cohort": 2025, "major_code": "080910T", "major_name": "数据科学与大数据技术",
        "turns": ["下学期想修 14 学分", "把目标改成 18 学分"],
    },
    {
        "cohort": 2025, "major_code": "080907T", "major_name": "智能科学与技术",
        "turns": ["帮我规划下学期的课，尽量别排早八", "查一下我的学分审核"],
    },
]


def bind_student(db_path: Path, cohort: int, major_code: str) -> dict:
    """把 workflow-demo 改绑到目标方案。返回真实 curriculum 键（来自目录）。"""
    from backend.app.db.connection import connect
    from backend.app.db.transactions import transaction

    with connect(db_path) as db, transaction(db, immediate=True):
        row = db.execute(
            "SELECT id, cohort, major_code, program_track, curriculum_id, curriculum_version "
            "FROM curricula WHERE cohort=? AND major_code=? AND program_track='none'",
            (cohort, major_code),
        ).fetchone()
        if row is None:
            raise RuntimeError(f"目录中找不到 {cohort}/{major_code} 的方案，拒绝伪造")
        db.execute(
            "UPDATE students SET curriculum_fk=?, major_code=?, program_track=? "
            "WHERE student_id='workflow-demo'",
            (row["id"], row["major_code"], row["program_track"]),
        )
        return {
            "cohort": row["cohort"], "major_code": row["major_code"],
            "program_track": row["program_track"], "curriculum_id": row["curriculum_id"],
            "curriculum_version": row["curriculum_version"],
        }


def state_version(db_path: Path) -> int:
    from backend.app.db.connection import connect

    with connect(db_path) as db:
        return int(db.execute(
            "SELECT state_version FROM students WHERE student_id='workflow-demo'").fetchone()[0])


def run_one(spec: dict, workdir: Path) -> dict:
    from fastapi.testclient import TestClient

    from backend.app.business_http import app, initialize_dev

    db_path = workdir / f"d10-{spec['cohort']}-{spec['major_code']}.sqlite"
    initialize_dev(db_path, phase2=True, cohort=spec["cohort"])
    key = bind_student(db_path, spec["cohort"], spec["major_code"])

    os.environ.update({
        "PATHPILOT_DEV_DB": str(db_path),
        "PATHPILOT_DEV_TOKEN": TOKEN,
        "PATHPILOT_IDENTITY_MODE": "isolated-dev",
        "PATHPILOT_AI_MODE": "qwen",
        "PATHPILOT_AGENT_PROTOCOL": "native",
        "PATHPILOT_AGENT_SECONDS": os.environ.get("PATHPILOT_AGENT_SECONDS", "70"),
    })
    client = TestClient(app, headers={"Authorization": "Bearer " + TOKEN})
    created = client.post("/sessions")
    created.raise_for_status()
    session_id = created.json()["session_id"]

    record = {
        "cohort": spec["cohort"], "major_code": spec["major_code"],
        "major_name": spec["major_name"], "curriculum": key,
        "session_id": session_id, "turns": [],
    }
    for index, message in enumerate(spec["turns"], start=1):
        headers = {"X-State-Version": str(state_version(db_path)),
                   "X-Request-Id": uuid4().hex}
        began = perf_counter()
        response = client.post("/chat/turn", json={"session_id": session_id, "message": message},
                               headers=headers)
        latency_ms = round((perf_counter() - began) * 1000, 1)
        body = response.json()
        intent = body.get("intent") or {}
        record["turns"].append({
            "index": index,
            "message": message,
            "http_status": response.status_code,
            "status": body.get("status"),
            "intent_operation": intent.get("operation"),
            "intent_source": intent.get("source"),
            "intent_model": intent.get("model"),
            "prompt_version": intent.get("prompt_version"),
            "request_id": body.get("request_id"),
            "answer_excerpt": (body.get("message") or "")[:180],
            "plan_ids": body.get("plans") or [],
            "latency_ms": latency_ms,
        })
        # 真实调用后才允许继续；失败保留现场，不重试掩盖。
        if response.status_code != 200:
            record["aborted_at"] = index
            break
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description="D10 两届不同专业真实 Qwen 多轮复验")
    parser.add_argument("--dry-run", action="store_true", help="只打印计划，不建库不联网")
    args = parser.parse_args()

    if args.dry_run:
        for spec in RUNS:
            print(f"[PLAN] {spec['cohort']} {spec['major_code']} {spec['major_name']} "
                  f"× {len(spec['turns'])} 轮")
        print(f"合计 {sum(len(s['turns']) for s in RUNS)} 轮；输出 {OUT.relative_to(ROOT)}")
        return 0

    from ai.intent_schema import PROMPT_VERSION
    from ai.provider import ProviderConfig

    config = ProviderConfig.from_env()
    config.check_real_call()

    started_at = datetime.now(timezone.utc).isoformat()
    runs: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="pathpilot-d10-") as tmp:
        workdir = Path(tmp)
        for spec in RUNS:
            print(f"[RUN] {spec['cohort']} {spec['major_code']} {spec['major_name']}")
            record = run_one(spec, workdir)
            runs.append(record)
            for turn in record["turns"]:
                print(f"   {turn['index']}. http={turn['http_status']} "
                      f"source={turn['intent_source']} op={turn['intent_operation']} "
                      f"{turn['latency_ms']:.0f}ms")

    turns = [turn for run in runs for turn in run["turns"]]
    payload = {
        "generated_at": started_at,
        "kind": "live_final_2024_2025",
        "live": True,
        "endpoint": config.base_url,
        "model": config.model,
        "timeout_seconds": config.timeout,
        "prompt_version": PROMPT_VERSION,
        "mode_note": "PATHPILOT_AI_MODE=qwen / PATHPILOT_AGENT_PROTOCOL=native；不接受 mock 臂",
        "authorization": {
            "identity_mode": "isolated-dev",
            "fixture_rebind": True,
            "note": "开发夹具把 workflow-demo 改绑到目标方案；未执行任何正式动作（确认/回滚/记忆写入）",
        },
        "runs": runs,
        "summary": {
            "runs": len(runs),
            "turns": len(turns),
            "http_200": sum(1 for turn in turns if turn["http_status"] == 200),
            "qwen_turns": sum(1 for turn in turns if turn["intent_source"] == "qwen"),
            "mock_turns": sum(1 for turn in turns if turn["intent_source"] == "mock"),
            "cohorts": sorted({run["cohort"] for run in runs}),
            "majors": sorted({run["major_code"] for run in runs}),
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = payload["summary"]
    print(f"\n{summary['http_200']}/{summary['turns']} HTTP 200；"
          f"qwen {summary['qwen_turns']} 轮 / mock {summary['mock_turns']} 轮")
    print(f"证据 {OUT.relative_to(ROOT)}")
    ok = (summary["http_200"] == summary["turns"] and summary["mock_turns"] == 0
          and len(summary["cohorts"]) == 2)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

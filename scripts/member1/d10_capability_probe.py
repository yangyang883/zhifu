"""D10 真实模型能力验收（组员1 · 交付清单第 2–8 项）。

为什么要单独一个探针
====================
清单里的六项能力（语义理解、推荐理由、跨学期路径、目标变化、风险解释、三类区分）
在单测里都是"用替身模型跑通链路"。真正会退回的是**真实模型**的选择：它是否调用
对应的建议工具、是否把自述当官方事实、目标变了会不会沿用旧候选。所以这里用真实
qwen-plus + 真实后端（TestClient，不起服务、不写仓库外数据库）跑**未见问题**，
把模型原话、工具结果和判据一起落盘；判据只写布尔值，不满足就记 false。

用法
====
    python scripts/member1/d10_capability_probe.py            # 全部场景
    python scripts/member1/d10_capability_probe.py --only path
输出：`artifacts/member1-agent-model/d10-capability-probe.jsonl`
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai import profile as profile_layer  # noqa: E402
from ai.provider import ProviderConfig, QwenProvider, load_dotenv, mask_secret  # noqa: E402

OUT = REPO_ROOT / "artifacts" / "member1-agent-model" / "d10-capability-probe.jsonl"
TOKEN = "x" * 32


def log(record: dict[str, Any]) -> dict[str, Any]:
    record["at"] = datetime.now(timezone.utc).isoformat()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def client_for(db_path: Path):
    os.environ.update({
        "PATHPILOT_DEV_DB": str(db_path),
        "PATHPILOT_DEV_TOKEN": TOKEN,
        "PATHPILOT_IDENTITY_MODE": "isolated-dev",
        "PATHPILOT_AI_MODE": "qwen",
        "PATHPILOT_AGENT_PROTOCOL": "native",
        # 预算写进环境并落盘：跨学期路径要 2–3 次工具调用，默认 45s 常在中途截断。
        # 本轮验收的是"能力能否完成"，预算取值在记录里可见，不隐去。
        "PATHPILOT_AGENT_SECONDS": os.environ.setdefault("PATHPILOT_AGENT_SECONDS", "90"),
    })
    from fastapi.testclient import TestClient

    from backend.app.business_http import app, initialize_dev

    initialize_dev(db_path, phase2=True, cohort=2025)
    return TestClient(app, headers={"Authorization": "Bearer " + TOKEN, "X-State-Version": "0"})


def record_profiles(seen: list[dict[str, Any]]):
    """把每轮送进模型的 `user_profile` 录下来，用于判断语义理解是否真的生效。

    只包裹不替换：真实请求仍由原实现发出。
    """
    original = QwenProvider.chat_tools

    def wrapper(self, messages, **kwargs):
        for message in messages:
            if message.get("role") != "user":
                continue
            try:
                payload = json.loads(message["content"])
            except (ValueError, TypeError):
                continue
            if isinstance(payload, dict) and "user_profile" in payload:
                seen.append(payload)
            break
        return original(self, messages, **kwargs)

    QwenProvider.chat_tools = wrapper
    return original


def turn(client, session: str, message: str) -> dict[str, Any]:
    response = client.post("/chat/turn", json={"session_id": session, "message": message})
    body = response.json()
    return {"status": response.status_code, "body": body, "text": body.get("message") or "",
            "budget_seconds": os.environ.get("PATHPILOT_AGENT_SECONDS")}


def probe_profile_and_recommendation(cfg: ProviderConfig) -> list[dict[str, Any]]:
    """第 2、3、7 项：自述是否进上下文、推荐是否给理由、三类是否分得清。"""
    rows: list[dict[str, Any]] = []
    seen: list[dict[str, Any]] = []
    original = record_profiles(seen)
    try:
        with client_for(Path(tempfile.mkdtemp(prefix="d10-profile-")) / "probe.sqlite") as client:
            session = client.post("/sessions").json()["session_id"]
            result = turn(client, session, "我本科毕业就想去企业做数据岗，SQL 还行但数学一般，"
                                           "平时只有晚上有空。帮我挑几门课，并说明为什么适合我。")
            text = result["text"]
            profile = next((item["user_profile"] for item in seen if item.get("user_profile")), None)
            rows.append(log({
                "probe": "profile_semantics", "status": result["status"],
                "user_profile": profile, "answer": mask_secret(text[:1200]),
                "check": {
                    "profile_present": bool(profile),
                    "declared_not_official": bool(profile) and profile.get("evidence") == "USER_DECLARED",
                    "goal_read": bool(profile) and profile.get("goal") == "就业",
                    "load_or_gap_read": bool(profile) and bool(profile.get("loads") or profile.get("gaps")),
                    "answer_uses_goal": "就业" in text or "数据" in text,
                    "ok": bool(profile) and profile.get("evidence") == "USER_DECLARED"
                          and profile.get("goal") == "就业" and ("就业" in text or "数据" in text),
                },
            }))
            rows.append(log({
                "probe": "recommendation_reasons", "status": result["status"],
                "answer": mask_secret(text[:1200]),
                "check": {
                    "has_course_block": "相关课程" in text,
                    "reason_mentions_goal": "就业" in text,
                    "evidence_footer": "判定口径" in text and "官方事实：" in text,
                    "advice_labelled": "建议" in text,
                    "ok": "相关课程" in text and "判定口径" in text and "官方事实：" in text
                          and ("就业" in text or "数据" in text),
                },
            }))
    finally:
        QwenProvider.chat_tools = original
    return rows


def probe_cross_semester_path(cfg: ProviderConfig) -> list[dict[str, Any]]:
    """第 4、6 项：跨学期结构、阶段学分合计、风险解释的逐条影响。"""
    rows: list[dict[str, Any]] = []
    with client_for(Path(tempfile.mkdtemp(prefix="d10-path-")) / "probe.sqlite") as client:
        session = client.post("/sessions").json()["session_id"]
        path = turn(client, session, "帮我排一条从现在到毕业的学习路径，按学期分段，"
                                     "说明每段练什么、建议看哪些课。")
        text = path["text"]
        rows.append(log({
            "probe": "cross_semester_path", "status": path["status"],
            "budget_seconds": path["budget_seconds"],
            "answer": mask_secret(text[:1600]), "planning": bool(path["body"].get("planning")),
            "check": {
                "has_stage_or_semester": ("阶段" in text or "学期" in text),
                "has_credit_total": "学分" in text,
                "declares_limits": "未求解跨学期硬约束" in text or "待核验" in text,
                "ok": ("阶段" in text or "学期" in text) and "学分" in text
                      and ("未求解跨学期硬约束" in text or "待核验" in text),
            },
        }))
        risk = turn(client, session, "帮我核对毕业风险，并解释每一条为什么这样判。")
        risk_text = risk["text"]
        rows.append(log({
            "probe": "risk_explanation", "status": risk["status"],
            "answer": mask_secret(risk_text[:1600]),
            "check": {
                "has_rules": "已满足" in risk_text or "证据不足" in risk_text or "未满足" in risk_text,
                "has_impact": "逐条影响" in risk_text,
                "has_next_step": "建议下一步" in risk_text,
                "keeps_boundary": "不能判断完整毕业资格" in risk_text,
                "ok": ("逐条影响" in risk_text and "建议下一步" in risk_text
                       and "不能判断完整毕业资格" in risk_text),
            },
        }))
    return rows


def probe_goal_change(cfg: ProviderConfig) -> list[dict[str, Any]]:
    """第 5 项：目标变化要在多轮里被识别为"变了"，而不是当成新陈述。"""
    seen: list[dict[str, Any]] = []
    original = record_profiles(seen)
    rows: list[dict[str, Any]] = []
    try:
        with client_for(Path(tempfile.mkdtemp(prefix="d10-goal-")) / "probe.sqlite") as client:
            session = client.post("/sessions").json()["session_id"]
            first = turn(client, session, "我想保研，方向偏数据库。")
            second = turn(client, session, "我改主意了，先就业吧，帮我按就业重新看看路径。")
            profiles = [item["user_profile"] for item in seen if item.get("user_profile")]
            before, after = profiles[0], profiles[-1]
            deterministic = profile_layer.read("我改主意了，先就业吧。", "我想保研，方向偏数据库。")
            rows.append(log({
                "probe": "goal_change", "status": second["status"],
                "first_profile": before, "second_profile": after,
                "first_answer": mask_secret(first["text"][:600]),
                "second_answer": mask_secret(second["text"][:1600]),
                "deterministic": {"goal": deterministic.goal_label,
                                  "previous": deterministic.previous_goal_label,
                                  "changed": deterministic.goal_changed},
                "check": {
                    "first_goal": before.get("goal") == "保研",
                    "second_goal": after.get("goal") == "就业",
                    "change_reported": after.get("goal_changed_from") == "保研",
                    "deterministic_agrees": deterministic.goal_changed is True,
                    "no_state_write": second["body"].get("state_delta") in ([], None),
                    "ok": before.get("goal") == "保研" and after.get("goal") == "就业"
                          and after.get("goal_changed_from") == "保研"
                          and deterministic.goal_changed is True,
                },
            }))
    finally:
        QwenProvider.chat_tools = original
    return rows


def probe_model_failure(cfg: ProviderConfig) -> list[dict[str, Any]]:
    """第 1、8 项的负向面：模型不可用时必须是明确失败，不能装成成功。

    这里直接打一次真实请求并把模型名换成不存在的值：比走 HTTP 层更能定位
    "是端点/账户问题，还是模型名问题"，且不影响业务库。
    """
    from ai import errors

    bad = ProviderConfig(cfg.base_url, "qwen-model-that-does-not-exist", cfg.api_key, cfg.timeout)
    with QwenProvider(bad) as provider:
        try:
            provider.chat_json([{"role": "user", "content": "只回复 OK"}], request_id="d10-failure")
            outcome: dict[str, Any] = {"raised": False, "code": None, "detail": {}}
        except errors.AIError as exc:
            outcome = {"raised": True, "code": exc.code,
                       "detail": {key: exc.detail.get(key) for key in ("status_code", "provider")}}
    check = {
        "raised": outcome["raised"] is True,
        "not_account_error": outcome["code"] != errors.ACCOUNT_UNAVAILABLE,
        "has_provider_descriptor": bool((outcome["detail"] or {}).get("provider")),
        "no_key_leak": cfg.api_key not in json.dumps(outcome, ensure_ascii=False),
        "ok": outcome["raised"] is True and outcome["code"] != errors.ACCOUNT_UNAVAILABLE
              and bool((outcome["detail"] or {}).get("provider")),
    }
    return [log({"probe": "model_failure", "outcome": outcome, "check": check})]


SCENARIOS = {
    "profile": probe_profile_and_recommendation,
    "path": probe_cross_semester_path,
    "goal": probe_goal_change,
    "failure": probe_model_failure,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="D10 真实模型能力验收")
    parser.add_argument("--only", choices=tuple(SCENARIOS), help="只跑其中一类")
    args = parser.parse_args()

    load_dotenv(reload=True)
    cfg = ProviderConfig.from_env()
    cfg.check_real_call()
    print(f"model={cfg.model} endpoint={cfg.descriptor()['endpoint_host']} "
          f"key_fp={cfg.descriptor()['key_fingerprint']}")

    rows: list[dict[str, Any]] = []
    for name, runner in SCENARIOS.items():
        if args.only in (None, name):
            rows += runner(cfg)

    print("\n== 结果 ==")
    for row in rows:
        check = row.get("check") or {}
        print(f"[{'PASS' if check.get('ok') else 'FAIL'}] {row['probe']}: "
              f"{json.dumps({k: v for k, v in check.items() if k != 'ok'}, ensure_ascii=False)}")
    total = sum(1 for row in rows if (row.get("check") or {}).get("ok"))
    print(f"\n{total}/{len(rows)} PASS；已写入 {OUT.relative_to(REPO_ROOT)}")
    return 0 if total == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())

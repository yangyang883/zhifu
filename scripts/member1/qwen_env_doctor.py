"""Qwen 测试账户与运行配置自检（组员1 · D09 决策 7）。

存在理由
========
组员3 的集成环境报 `Arrearage`，而组员1 本机真实调用可用。这类差异有三类成因：
账户/资源包、区域端点、以及"响应被网关改写"。三者从代码侧看不到，只能靠**同一份
自检输出**对齐。因此本脚本只做一件事：把"我这边到底连的是谁、报什么错"变成可比较
的结构化记录，**并且不打印任何密钥**。

安全约定
========
- 只从环境变量 / 仓库根 `.env` 读 `QWEN_*`（`.gitignore` 已忽略 `.env`）。
- 落盘与终端输出只含**指纹**：`sha256(api_key)[:12]` + 长度 + 是否是 `sk-` 前缀。
  指纹足以判断"两人是不是同一把 Key"，但不可反推。
- 不写请求头、不写完整响应体；错误只用分类标签 + 脱敏后的关键片段。

用法
====
    python scripts/member1/qwen_env_doctor.py                 # 只做离线配置检查
    python scripts/member1/qwen_env_doctor.py --live          # 打一次最小真实请求并分类错误
    python scripts/member1/qwen_env_doctor.py --live --json   # 输出结构化结果（可贴给组员3）
    python scripts/member1/qwen_env_doctor.py --peer other.json  # 与对方自检结果比对

输出：`artifacts/member1-agent-model/d09-env-doctor.json`（`--json` 时同时打印）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai.provider import (  # noqa: E402
    ENV_API_KEY,
    ENV_BASE_URL,
    ENV_MODEL,
    ENV_TEMPERATURE,
    ENV_TIMEOUT,
    ProviderConfig,
    mask_secret,
)

OUT = REPO_ROOT / "artifacts" / "member1-agent-model" / "d09-env-doctor.json"

#: 常见 Ahthropic/OpenAI 兼容网关在欠费时的特征串。命中即判"账户侧问题，不是代码问题"。
ARREARAGE_MARKERS = ("arrearage", "insufficient_quota", "quota_exceeded", "欠费", "余额不足",
                     "资源包", "allocation quota", "account is in good standing")

#: 端点区域。DashScope 的兼容模式必须带 `/compatible-mode/v1` 且不带尾斜杠。
EXPECTED_ENDPOINT_SUFFIX = "/compatible-mode/v1"


def fingerprint(api_key: str | None) -> dict[str, Any]:
    """密钥指纹：足以比对"是否同一把 Key"，不可反推。"""
    if not api_key:
        return {"present": False}
    digest = hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:12]
    return {
        "present": True,
        "sha256_12": digest,
        "length": len(api_key),
        "looks_like_dashscope_key": api_key.startswith("sk-"),
    }


def describe_config(cfg: ProviderConfig) -> dict[str, Any]:
    endpoint_ok = cfg.base_url.endswith(EXPECTED_ENDPOINT_SUFFIX)
    return {
        "base_url": cfg.base_url or "(missing)",
        "endpoint_shape_ok": endpoint_ok,
        "model": cfg.model or "(missing)",
        "temperature": cfg.temperature,
        "timeout": cfg.timeout,
        "api_key": fingerprint(cfg.api_key),
        "env_present": {
            name: bool(os.environ.get(name))
            for name in (ENV_BASE_URL, ENV_MODEL, ENV_API_KEY, ENV_TIMEOUT, ENV_TEMPERATURE)
        },
        "pathpilot_env_present": {
            name: bool(os.environ.get(name))
            for name in ("PATHPILOT_DEV_DB", "PATHPILOT_DEV_TOKEN",
                         "PATHPILOT_IDENTITY_MODE", "PATHPILOT_AI_MODE",
                         "PATHPILOT_AGENT_PROTOCOL")
        },
    }


def offline_problems(described: dict[str, Any]) -> list[str]:
    problems = []
    key = described["api_key"]
    for field, name in (("base_url", ENV_BASE_URL), ("model", ENV_MODEL)):
        if described[field] == "(missing)":
            problems.append(f"{name} 未设置")
    if not key.get("present"):
        problems.append(f"{ENV_API_KEY} 未设置")
    elif key.get("looks_like_dashscope_key") is False:
        problems.append(f"{ENV_API_KEY} 不是 sk- 开头的 DashScope 密钥形态")
    if described["base_url"] != "(missing)" and not described["endpoint_shape_ok"]:
        problems.append("base_url 缺少 /compatible-mode/v1（DashScope 兼容模式必需）")
    return problems


def classify(status: int | None, body: str, exc_name: str | None) -> tuple[str, str]:
    """把一次真实调用的失败归到一个可行动的类别上。"""
    lowered = (body or "").lower()
    if exc_name:
        return ("NETWORK", f"连接层异常 {exc_name}：检查代理、证书与出网策略")
    if status is None:
        return ("UNKNOWN", "未拿到 HTTP 响应")
    if status == 200:
        return ("OK", "真实调用可用")
    if any(marker in lowered for marker in ARREARAGE_MARKERS):
        return ("ARREARAGE", "账户欠费/资源包用尽：换有额度的测试账户或充值，与代码无关")
    if status == 401:
        return ("BAD_KEY", "密钥无效或已删除：核对指纹是否与本机可用环境一致")
    if status == 403:
        return ("FORBIDDEN", "密钥无该模型/workspace 权限：检查子账号授权与业务空间")
    if status == 404:
        return ("BAD_MODEL_OR_ENDPOINT", "模型名或端点区域不对：核对 QWEN_MODEL 与 base_url")
    if status == 429:
        return ("RATE_LIMIT", "触发限流：降并发或稍后重试")
    if 500 <= status < 600:
        return ("UPSTREAM", "上游 5xx：稍后重试，必要时换模型版本")
    if status == 400 and '"json"' in lowered:
        return ("JSON_MODE", "该模型不支持 response_format=json_object，换 qwen-plus 或去掉该参数")
    return ("HTTP_OTHER", f"未归类的 HTTP {status}")


def live_probe(cfg: ProviderConfig, timeout: float = 20.0) -> dict[str, Any]:
    """打一次最小真实请求。只回传状态码与脱敏片段，不回传请求头。"""
    import httpx

    body = {
        "model": cfg.model,
        "messages": [{"role": "user", "content": "只回复 OK"}],
        "temperature": 0,
        "max_tokens": 8,
    }
    started = datetime.now(timezone.utc).isoformat()
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout)) as client:
            resp = client.post(cfg.base_url + "/chat/completions", json=body,
                               headers={"Authorization": "Bearer " + str(cfg.api_key)})
        snippet = mask_secret(resp.text or "")[:400]
        kind, advice = classify(resp.status_code, snippet, None)
        if cfg.api_key:
            snippet = snippet.replace(cfg.api_key, "***MASKED***")
        return {"started_at": started, "status_code": resp.status_code, "class": kind,
                "advice": advice, "body_snippet": snippet, "exception": None}
    except httpx.RequestError as exc:
        kind, advice = classify(None, "", type(exc).__name__)
        return {"started_at": started, "status_code": None, "class": kind, "advice": advice,
                "body_snippet": "", "exception": type(exc).__name__}


def compare(described: dict[str, Any], peer: dict[str, Any]) -> list[str]:
    """与对方自检结果比对，直接指出差异点（不含任何密钥材料）。"""
    mine_key = described["api_key"].get("sha256_12")
    peer_key = (peer.get("config") or {}).get("api_key", {}).get("sha256_12")
    notes = []
    notes.append("密钥指纹一致：两人用的是同一把 Key"
                 if mine_key and mine_key == peer_key else
                 "密钥指纹不同：不是同一把 Key（各自本地 .env 配置即可，无需互传）")
    peer_cfg = peer.get("config") or {}
    for field in ("base_url", "model"):
        if peer_cfg.get(field) and peer_cfg[field] != described[field]:
            notes.append(f"{field} 不一致：本机 {described[field]} / 对方 {peer_cfg[field]}")
    peer_probe = peer.get("live") or {}
    if peer_probe.get("class"):
        notes.append(f"对方真实调用分类：{peer_probe['class']}（{peer_probe.get('advice', '')}）")
    return notes


def main() -> int:
    parser = argparse.ArgumentParser(description="Qwen 测试账户与运行配置自检")
    parser.add_argument("--live", action="store_true", help="打一次最小真实请求")
    parser.add_argument("--json", action="store_true", help="打印结构化结果")
    parser.add_argument("--peer", type=Path, help="对方 --json 产出的 JSON，用于比对")
    args = parser.parse_args()

    cfg = ProviderConfig.from_env()
    described = describe_config(cfg)
    report: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "config": described,
        "problems": offline_problems(described),
        "live": live_probe(cfg) if args.live else None,
    }
    if args.peer and args.peer.is_file():
        report["peer_compare"] = compare(described, json.loads(args.peer.read_text("utf-8")))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    print("== 配置 ==")
    print(f"base_url      : {described['base_url']}  (compatible-mode: {described['endpoint_shape_ok']})")
    print(f"model         : {described['model']}")
    print(f"api_key 指纹  : {described['api_key'].get('sha256_12', '(missing)')}  "
          f"长度 {described['api_key'].get('length', 0)}")
    print(f"temperature   : {described['temperature']}   timeout: {described['timeout']}s")
    missing = [name for name, present in described["pathpilot_env_present"].items() if not present]
    if missing:
        print(f"PATHPILOT_* 未设置: {', '.join(missing)}（只影响业务侧联调，不影响模型连通性）")
    if report["problems"]:
        print("\n== 离线问题 ==")
        for item in report["problems"]:
            print(f"  - {item}")
    if report["live"]:
        live = report["live"]
        print("\n== 真实调用 ==")
        print(f"status={live['status_code']} class={live['class']}")
        print(f"建议: {live['advice']}")
        if live.get("body_snippet"):
            print(f"片段: {live['body_snippet'][:200]}")
    if report.get("peer_compare"):
        print("\n== 与对方比对 ==")
        for item in report["peer_compare"]:
            print(f"  - {item}")
    print(f"\n已写入 {OUT.relative_to(REPO_ROOT)}（不含密钥，可直接转给组员3）")
    return 0 if not report["problems"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

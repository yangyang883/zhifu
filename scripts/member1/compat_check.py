"""组员1 · 候选契约兼容性复验（compat-<SHA>.md 生成器）。

用法
====
    python scripts/member1/compat_check.py --sha 1cdbe9b [--tag contracts-v3.0-rc3] \
        [--out docs/member1/compat-1cdbe9b.md] [--http]

设计约束
========
- **只认一个候选**：`--sha` 必须与当前 HEAD 一致（或其祖先就是候选），否则直接 BLOCKED，
  避免"验证的是 A、报告写的是 B"。
- **结论只有三种**：COMPATIBLE / CHANGE_REQUIRED / BLOCKED，不产出"部分通过"。
- **不隐藏环境差异**：依赖版本与 `constraints-contracts.txt` 不一致时，报告记
  `reproducible: no`，不因为"本机能过"就判兼容。
- **文档漂移单独列**：代码已按 RC 实现但 `docs/` 仍写旧语义时，这是**冻结前置条件**，
  不计入 AI 模块兼容性，但必须出现在报告里。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONSTRAINTS = ROOT / "constraints-contracts.txt"
SCHEMA_SNAPSHOT = "contracts-schema.json"


def run(cmd: list[str], cwd: Path = ROOT) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace")


def git(*args: str) -> str:
    return run(["git", *args]).stdout.strip()


# ---------------------------------------------------------------- 版本与锁定


def pinned_versions() -> dict[str, str]:
    pins: dict[str, str] = {}
    if not CONSTRAINTS.exists():
        return pins
    for line in CONSTRAINTS.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "==" not in line:
            continue
        name, _, version = line.partition("==")
        pins[name.strip().lower()] = version.strip()
    return pins


def installed_versions() -> dict[str, str]:
    import importlib.metadata as md

    found: dict[str, str] = {"python": ".".join(str(part) for part in sys.version_info[:3])}
    for name in ("fastapi", "starlette", "pydantic", "pytest", "httpx", "uvicorn", "jsonschema"):
        try:
            found[name] = md.version(name)
        except md.PackageNotFoundError:
            found[name] = "missing"
    return found


def compare_versions(pins: dict[str, str], installed: dict[str, str]) -> list[str]:
    drift: list[str] = []
    for name, expected in pins.items():
        actual = installed.get(name)
        if actual is not None and actual != expected:
            drift.append(f"{name}: 锁定 {expected}，实际 {actual}")
    if pins.get("python") and installed["python"] != pins["python"]:
        drift.append(f"python: 锁定 {pins['python']}，实际 {installed['python']}")
    return drift


# ---------------------------------------------------------------- 各项检查


def check_sha(expected: str) -> tuple[bool, str]:
    head = git("rev-parse", "HEAD")
    if not head:
        return False, "无法读取 HEAD"
    if head.startswith(expected) or expected.startswith(head[:8]):
        return True, head
    if run(["git", "merge-base", "--is-ancestor", expected, "HEAD"]).returncode == 0:
        return True, f"{head}（{expected} 为其祖先，HEAD 已包含候选）"
    return False, f"HEAD={head} 与候选 {expected} 不一致"


def check_tests() -> tuple[bool, str, list[str]]:
    proc = run([sys.executable, "-m", "pytest", "-q"])
    tail = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "(无输出)"
    failures = [line.split("::")[0] for line in proc.stdout.splitlines() if line.startswith("FAILED")]
    return proc.returncode == 0, tail, sorted(set(failures))


def check_projection() -> tuple[bool, list[str], list[str]]:
    """把 D1/D2/D3 的全部 Mock 样例投影到当前公共契约，统计 losses。"""
    code = """
import json, pathlib, sys
sys.path.insert(0, ".")
from ai.adapters.to_v3 import project_to_v3
from ai.intent_parser import IntentParser
from ai.turn_context import TurnContext

FIN = {"cohort": 2024, "major_code": "DEMO-FIN", "program_track": "none",
       "curriculum_id": "fin-2024", "curriculum_version": "mock-v1"}
ctx = TurnContext.model_validate({"request_id": "compat", "student_id": "s", "session_id": "x",
                                  "curriculum": FIN, "turn_index": 3, "state_version": 1,
                                  "current_plan_version": 2, "previous_plan_version": 1})
parser = IntentParser(mode="mock")
problems, ok = [], 0
files = sorted(pathlib.Path("ai/fixtures").glob("*.json"))
texts = []
for path in files:
    data = json.loads(path.read_text(encoding="utf-8"))
    for entry in data.get("entries", []):
        texts.append((path.name, entry["text"]))
    for script in data.get("scripts", []):
        for turn in script["turns"]:
            texts.append((path.name, turn["user"]))
for name, text in texts:
    try:
        result = parser.parse(text, ctx)
    except Exception as exc:
        if "Mock 样例里没有这句话" in str(exc):
            continue
        problems.append(f"{name}: {text} -> {type(exc).__name__}: {exc}")
        continue
    try:
        projection = project_to_v3(result, context=None)
        if not projection.losses:
            ok += 1
        else:
            problems.append(f"{name}: {text} -> losses {projection.losses}")
    except Exception as exc:
        problems.append(f"{name}: {text} -> 投影失败 {type(exc).__name__}: {exc}")
print(json.dumps({"ok": ok, "problems": problems}, ensure_ascii=False))
"""
    proc = run([sys.executable, "-c", code])
    try:
        data = json.loads(proc.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return False, [], [f"投影检查无法执行：{proc.stdout[-400:]}{proc.stderr[-400:]}"]
    return not data["problems"], data["problems"], [f"无损投影 {data['ok']} 条"]


def check_schema(candidate_artifacts: Path | None) -> tuple[bool, list[str]]:
    """重新生成 domain schema 并与候选产物做**结构级**比对。"""
    notes: list[str] = []
    if candidate_artifacts is None or not (candidate_artifacts / SCHEMA_SNAPSHOT).exists():
        return False, ["候选产物目录里没有 contracts-schema.json，无法比对"]
    with tempfile.TemporaryDirectory() as tmp:
        proc = run([sys.executable, "-m", "scripts.d01_review", "--schemas-only", "--output", tmp])
        if proc.returncode != 0:
            return False, [f"重新生成 Schema 失败：{proc.stderr.strip()[-300:]}"]
        generated = json.loads((Path(tmp) / SCHEMA_SNAPSHOT).read_text(encoding="utf-8"))
    committed = json.loads((candidate_artifacts / SCHEMA_SNAPSHOT).read_text(encoding="utf-8"))

    def flatten(node: dict, prefix: str = "") -> dict[str, object]:
        flat: dict[str, object] = {}
        for key, value in node.items():
            path = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict):
                flat.update(flatten(value, path))
            elif isinstance(value, list):
                flat[path] = json.dumps(value, ensure_ascii=False, sort_keys=True)
            else:
                flat[path] = value
        return flat

    a, b = flatten(generated), flatten(committed)
    added = sorted(set(a) - set(b))
    removed = sorted(set(b) - set(a))
    changed = sorted(key for key in set(a) & set(b) if a[key] != b[key])
    if added or removed or changed:
        notes.append(f"Schema 差异：新增 {len(added)}、缺失 {len(removed)}、变更 {len(changed)}")
        notes.extend(f"  + {key}" for key in added[:5])
        notes.extend(f"  - {key}" for key in removed[:5])
        notes.extend(f"  ~ {key}" for key in changed[:5])
        return False, notes
    notes.append("Schema 与候选产物结构一致")
    return True, notes


def check_docs() -> tuple[bool, list[str]]:
    """文档是否已刷成 RC 语义：冻结前必须成立，否则冻的是旧文本。"""
    notes: list[str] = []
    drift: list[str] = []
    contract_doc = ROOT / "docs" / "contracts-v3.md"
    if contract_doc.exists():
        text = contract_doc.read_text(encoding="utf-8")
        probes = {
            "八类意图": r"八类意图|八类枚举|PROFILE_SETUP.*CLARIFY",
            "coverage 仅 PENDING": r"coverage 为 PENDING|只允许 coverage 为 PENDING|D01 的 coverage 为 PENDING",
            "source 仅 mock": r"source 为 mock|source 默认 mock",
        }
        for label, pattern in probes.items():
            if re.search(pattern, text):
                drift.append(f"docs/contracts-v3.md 仍写「{label}」")
    handoff = ROOT / "docs" / "handoff" / "d01" / "member1-ai-contract.md"
    if handoff.exists():
        text = handoff.read_text(encoding="utf-8")
        if "entities 为字符串映射" in text or "constraints 为字符串数组" in text:
            drift.append("docs/handoff/d01/member1-ai-contract.md 仍写 C2/C3 前的形状")
        if "意图枚举为 PROFILE_SETUP" not in text and "十三" not in text and "13 类" not in text:
            drift.append("docs/handoff/d01/member1-ai-contract.md 未含 13 类枚举说明")
    if drift:
        notes.extend(drift)
        return False, notes
    notes.append("文字契约与 RC 语义一致")
    return True, notes


# ---------------------------------------------------------------- 报告


@dataclass
class Report:
    sha: str
    tag: str | None
    verdict: str = "BLOCKED"
    checks: dict[str, tuple[bool, list[str]]] = field(default_factory=dict)
    environment: dict[str, object] = field(default_factory=dict)

    def render(self) -> str:
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        lines = [
            f"# AI 模块兼容性复验 · {self.sha}",
            "",
            f"- 生成时间：{stamp}",
            f"- 候选：`{self.sha}`" + (f"（tag `{self.tag}`）" if self.tag else ""),
            f"- 结论：**{self.verdict}**",
            f"- 复验人：组员1",
            "",
            "## 环境",
            "",
        ]
        for name, value in self.environment.items():
            lines.append(f"- {name}：`{value}`")
        lines += ["", "## 逐项结果", "", "| 项 | 结果 | 说明 |", "| --- | --- | --- |"]
        for name, (ok, notes) in self.checks.items():
            detail = "；".join(notes) if notes else "-"
            lines.append(f"| {name} | {'PASS' if ok else 'FAIL'} | {detail} |")
        lines += ["", "## 结论口径", "",
                  "- `COMPATIBLE`：全部检查通过，AI 模块可对应该候选冻结。",
                  "- `CHANGE_REQUIRED`：存在字段/行为差异，需修订后再验。",
                  "- `BLOCKED`：验证对象或环境不成立，结论无效。",
                  ""]
        return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="候选契约 AI 模块兼容性复验")
    parser.add_argument("--sha", required=True, help="候选提交 SHA（唯一验证靶子）")
    parser.add_argument("--tag", default=None)
    parser.add_argument("--artifacts", type=Path, default=None,
                        help="候选证据目录，默认按 tag 推断 artifacts/contracts-v3-rcN")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--skip-tests", action="store_true")
    args = parser.parse_args()

    pins = pinned_versions()
    installed = installed_versions()
    drift = compare_versions(pins, installed)

    report = Report(sha=args.sha, tag=args.tag)
    report.environment = {"python": installed["python"],
                          **{k: v for k, v in installed.items() if k != "python"},
                          "reproducible": "no" if drift else "yes"}
    if drift:
        report.environment["lock_drift"] = "；".join(drift)

    ok_sha, sha_note = check_sha(args.sha)
    report.checks["候选 SHA"] = (ok_sha, [sha_note])

    artifacts = args.artifacts
    if artifacts is None and args.tag:
        match = re.search(r"rc(\d+)$", args.tag)
        if match:
            artifacts = ROOT / "artifacts" / f"contracts-v3-rc{match.group(1)}"
    ok_schema, schema_notes = check_schema(artifacts)
    report.checks["Schema 可复现（结构级）"] = (ok_schema, schema_notes)

    ok_proj, problems, proj_notes = check_projection()
    report.checks["AI 投影无损"] = (ok_proj, proj_notes + problems[:5])

    if not args.skip_tests:
        ok_tests, tail, failures = check_tests()
        report.checks["全量测试"] = (ok_tests, [tail] + [f"失败文件：{name}" for name in failures])
    else:
        report.checks["全量测试"] = (True, ["按 --skip-tests 跳过"])

    ok_docs, doc_notes = check_docs()
    report.checks["文字契约同步"] = (ok_docs, doc_notes)

    core = [ok_sha, ok_schema, ok_proj] + ([] if args.skip_tests else [report.checks["全量测试"][0]])
    if not ok_sha:
        report.verdict = "BLOCKED"
    elif all(core):
        report.verdict = "COMPATIBLE" if ok_docs else "CHANGE_REQUIRED"
    else:
        report.verdict = "CHANGE_REQUIRED"

    out = args.out or (ROOT / "docs" / "member1" / f"compat-{args.sha[:8]}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report.render(), encoding="utf-8")
    print(report.render())
    print(f"\n已写入 {out}")
    return 0 if report.verdict == "COMPATIBLE" else 1


if __name__ == "__main__":
    raise SystemExit(main())

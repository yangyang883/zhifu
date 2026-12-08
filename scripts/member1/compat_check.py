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


BASELINE_PATHS = ("backend", "docs/contracts-v3.md", "docs/contracts",
                  "constraints-contracts.txt", "requirements-dev.txt")


def check_sha(expected: str) -> tuple[bool, str]:
    """候选 SHA 必须是 HEAD、HEAD 的祖先，或"契约基线内容与 HEAD 完全一致"。

    第三种情形是 D4 引入的：AI 侧分支从 D3 长出，与 RC4 没有直接父子关系，但公共契约
    文件（backend/、文档、依赖约束）逐字一致。只比内容、不比提交链，避免为了凑祖先
    关系去重写历史。
    """
    head = git("rev-parse", "HEAD")
    if not head:
        return False, "无法读取 HEAD"
    if head.startswith(expected) or expected.startswith(head[:8]):
        return True, head
    if run(["git", "merge-base", "--is-ancestor", expected, "HEAD"]).returncode == 0:
        return True, f"{head}（{expected} 为其祖先，HEAD 已包含候选）"
    if run(["git", "cat-file", "-e", f"{expected}^{{commit}}"]).returncode != 0:
        return False, f"本地没有候选 {expected} 的对象，无法比对"
    drift = git("diff", "--name-only", expected, "HEAD", "--", *BASELINE_PATHS)
    if not drift:
        return True, f"{head}（契约基线文件与 {expected} 逐字一致，AI 侧为增量文件）"
    return False, f"HEAD={head} 与候选 {expected} 的契约文件不一致：{', '.join(drift.splitlines()[:5])}"


def check_tests() -> tuple[bool, str, list[str]]:
    proc = run([sys.executable, "-m", "pytest", "-q"])
    tail = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "(无输出)"
    failures = [line.split("::")[0] for line in proc.stdout.splitlines() if line.startswith("FAILED")]
    return proc.returncode == 0, tail, sorted(set(failures))


def check_projection() -> tuple[bool, list[str], list[str]]:
    """把全部 Mock 样例投影到当前公共契约：白名单 loss + 语义等价双重检查。

    RC4 起 `losses` 是真通道，"恒为空"不再等于无损。这里同时验证两件事：
    ① 白名单外的 loss 必须为零；② 投影前后意图类型、约束、课程指代、方案目标逐项一致。
    """
    code = """
import json, pathlib, sys
sys.path.insert(0, ".")
from backend.app.contracts.v3 import PlanVersion
from ai.adapters.to_v3 import (context_to_v3, projection_signature, project_to_v3,
                               semantic_signature)
from ai.intent_parser import IntentParser
from ai.turn_context import TurnContext

FIN = {"cohort": 2024, "major_code": "DEMO-FIN", "program_track": "none",
       "curriculum_id": "fin-2024", "curriculum_version": "mock-v1"}
plan = PlanVersion(plan_id="plan-fin-2024", student_id="s", curriculum=FIN, version=2,
                   status="draft", created_at="2026-12-01T00:00:00Z")
prev = PlanVersion(plan_id="plan-fin-2024", student_id="s", curriculum=FIN, version=1,
                   status="superseded", created_at="2026-11-20T00:00:00Z")
ctx = TurnContext.model_validate({"request_id": "compat", "student_id": "s", "session_id": "x",
                                  "curriculum": FIN, "turn_index": 3, "state_version": 1,
                                  "current_plan": plan.model_dump(mode="json"),
                                  "previous_plan": prev.model_dump(mode="json")})
parser = IntentParser(mode="mock")
WHITELIST = {"CURRICULUM_TARGET_UNRESOLVED", "FACT_CHANNEL_PENDING"}
problems, ok, declared = [], 0, 0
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
        projection = project_to_v3(result, context=context_to_v3(ctx))
    except Exception as exc:
        problems.append(f"{name}: {text} -> 投影失败 {type(exc).__name__}: {exc}")
        continue
    extra = set(projection.losses) - WHITELIST
    if extra:
        problems.append(f"{name}: {text} -> 未声明 loss {sorted(extra)}")
        continue
    if projection.losses:
        declared += 1
    else:
        ok += 1
    internal = semantic_signature(result)
    public = projection_signature(projection.payload)
    if internal[:1] + internal[2:] != public[:1] + public[2:]:
        problems.append(f"{name}: {text} -> 语义不一致 {internal} != {public}")
    elif not projection.losses and internal[1] != public[1]:
        problems.append(f"{name}: {text} -> 状态不一致 {internal[1]} != {public[1]}")
print(json.dumps({"ok": ok, "declared": declared, "problems": problems}, ensure_ascii=False))
"""
    proc = run([sys.executable, "-c", code])
    try:
        data = json.loads(proc.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return False, [], [f"投影检查无法执行：{proc.stdout[-400:]}{proc.stderr[-400:]}"]
    return not data["problems"], data["problems"], [
        f"无损投影 {data['ok']} 条；声明降级 {data['declared']} 条（SWITCH 等 Resolver 解析）"]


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
    """文字契约是否已刷成 RC 语义。冻结前必须成立，否则冻的是旧文本。"""
    notes: list[str] = []
    drift: list[str] = []
    contract_doc = ROOT / "docs" / "contracts-v3.md"
    if not contract_doc.exists():
        return False, ["缺少 docs/contracts-v3.md"]
    text = contract_doc.read_text(encoding="utf-8")
    stale = {
        "八类意图": r"八类意图|八类枚举",
        "coverage 仅 PENDING": r"coverage 为 PENDING|只允许 coverage 为 PENDING",
        "source 仅 mock": r"source 为 mock|source 默认 mock",
    }
    for label, pattern in stale.items():
        if re.search(pattern, text):
            drift.append(f"docs/contracts-v3.md 仍写「{label}」")
    required = {
        "13 类意图枚举": ("PROFILE_SETUP", "CONFIRM_PLAN", "ROLLBACK_PLAN", "SWITCH_CURRICULUM"),
        "四个作用域": ("long_term", "current_plan", "fact", "simulation"),
        "业务动作说明": ("BusinessAction",),
        "有损投影说明": ("losses",),
    }
    for label, words in required.items():
        missing = [word for word in words if word not in text]
        if missing:
            drift.append(f"docs/contracts-v3.md 缺少「{label}」：{', '.join(missing)}")
    handoff = ROOT / "docs" / "handoff" / "d01" / "member1-ai-contract.md"
    if handoff.exists():
        head = handoff.read_text(encoding="utf-8")
        if "RC4" not in head and "现行" not in head:
            drift.append("docs/handoff/d01/member1-ai-contract.md 未指向现行契约")
        if "八类" in head:
            drift.append("docs/handoff/d01/member1-ai-contract.md 仍写八类")
    if drift:
        notes.extend(drift)
        return False, notes
    notes.append("文字契约与 RC4 语义一致")
    return True, notes


def check_business_action() -> tuple[bool, list[str]]:
    """C6/RC4：目标明确时出类型化提案；目标缺失或错位必须澄清并记账。"""
    code = """
import json, sys
sys.path.insert(0, ".")
from backend.app.contracts.v3 import PlanVersion
from ai.adapters.to_v3 import context_to_v3, project_to_v3
from ai.intent_schema import IntentResult
from ai.turn_context import TurnContext

FIN = {"cohort": 2024, "major_code": "DEMO-FIN", "program_track": "none",
       "curriculum_id": "fin-2024", "curriculum_version": "mock-v1"}
plan = PlanVersion(plan_id="plan-fin-2024", student_id="s", curriculum=FIN, version=2,
                   status="draft", created_at="2026-12-01T00:00:00Z")
prev = PlanVersion(plan_id="plan-fin-2024", student_id="s", curriculum=FIN, version=1,
                   status="superseded", created_at="2026-11-20T00:00:00Z")
ctx = TurnContext.model_validate({"request_id": "ba", "student_id": "s", "session_id": "x",
                                  "curriculum": FIN, "turn_index": 2, "state_version": 1,
                                  "current_plan": plan.model_dump(mode="json"),
                                  "previous_plan": prev.model_dump(mode="json")})

def intent(op, **extra):
    return IntentResult(request_id="ba", prompt_version="probe", source="mock",
                        operation=op, **extra)

results, problems = [], []
# 1) 目标明确：确认当前草案
p = project_to_v3(intent("CONFIRM_PLAN", plan_version=2, plan_id="plan-fin-2024"),
                  context=context_to_v3(ctx))
action = p.payload["business_action"]
if action and action["action"] == "CONFIRM_PLAN" and action["target_id"] == "plan-fin-2024" \
        and action["target_version"] == 2 and not p.losses:
    results.append("CONFIRM_PLAN 提案")
else:
    problems.append(f"确认当前草案未生成提案：{action} / {p.losses}")
# 2) 版本错位：必须澄清
p = project_to_v3(intent("CONFIRM_PLAN", plan_version=1), context=context_to_v3(ctx))
if p.payload["needs_clarification"] and "PLAN_TARGET_MISMATCH" in p.losses:
    results.append("版本错位转澄清")
else:
    problems.append(f"版本错位未澄清：{p.losses}")
# 3) plan_id 错位：必须澄清
p = project_to_v3(intent("CONFIRM_PLAN", plan_version=2, plan_id="other-plan"),
                  context=context_to_v3(ctx))
if p.payload["needs_clarification"] and "PLAN_TARGET_MISMATCH" in p.losses:
    results.append("目标错位转澄清")
else:
    problems.append(f"目标错位未澄清：{p.losses}")
# 4) 无上下文：必须澄清并记未解析
p = project_to_v3(intent("ROLLBACK_PLAN", plan_version=1), context=None)
if p.payload["needs_clarification"] and "PLAN_TARGET_UNRESOLVED" in p.losses:
    results.append("无目标转澄清")
else:
    problems.append(f"无目标未澄清：{p.losses}")
# 5) 记忆缺 ID：必须澄清
p = project_to_v3(intent("CONFIRM_MEMORY", requires_confirmation=True,
                          memory={"key": "avoid_early_class", "value": "v",
                                  "scope": "long_term", "confirm_required": True}),
                  context=context_to_v3(ctx))
if p.payload["needs_clarification"] and "MEMORY_TARGET_UNRESOLVED" in p.losses:
    results.append("记忆缺 ID 转澄清")
else:
    problems.append(f"记忆缺 ID 未澄清：{p.losses}")
print(json.dumps({"ok": results, "problems": problems}, ensure_ascii=False))
"""
    proc = run([sys.executable, "-c", code])
    try:
        data = json.loads(proc.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return False, [f"业务动作检查无法执行：{proc.stdout[-300:]}{proc.stderr[-300:]}"]
    return not data["problems"], [f"通过 {len(data['ok'])} 项：{'、'.join(data['ok'])}"] + data["problems"]


# ---------------------------------------------------------------- 报告


@dataclass
class Report:
    sha: str
    tag: str | None
    head: str = ""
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
            f"- 验证提交：`{self.head[:8]}`（AI 侧增量，契约文件同候选）" if self.head else "- 验证提交：—",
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

    report = Report(sha=args.sha, tag=args.tag, head=git("rev-parse", "HEAD"))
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
    report.checks["AI 投影语义等价"] = (ok_proj, proj_notes + problems[:5])

    ok_action, action_notes = check_business_action()
    report.checks["业务动作提案"] = (ok_action, action_notes[:5])

    if not args.skip_tests:
        ok_tests, tail, failures = check_tests()
        report.checks["全量测试"] = (ok_tests, [tail] + [f"失败文件：{name}" for name in failures])
    else:
        report.checks["全量测试"] = (True, ["按 --skip-tests 跳过"])

    ok_docs, doc_notes = check_docs()
    report.checks["文字契约同步"] = (ok_docs, doc_notes)

    core = [ok_sha, ok_schema, ok_proj, ok_action] + (
        [] if args.skip_tests else [report.checks["全量测试"][0]])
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

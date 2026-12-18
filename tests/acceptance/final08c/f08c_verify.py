"""FINAL-08C: mechanical verification of the real-run result (no model calls)."""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SUFFIX = os.environ.get("F08C_SUFFIX", "")
RESULT = os.path.join(HERE, f"f08c_result{SUFFIX}.json")
d = json.load(open(RESULT, encoding="utf-8"))

_INTERNAL = re.compile(r"unknown_codes|gaps|receipt|deliverable|target_scope|targetScope|matching|evidence_ids|unknown_count|goalSource|decisionBasis|active_constraints|session_bounds|match_basis|contributions")

rows = []
issues = []
for r in d["results"]:
    answer = r.get("answer") or ""
    sources = r.get("sources") or []
    src_ids = {s["id"] for s in sources}
    cited = {int(n) for n in re.findall(r"\[(\d+)\]", answer)}
    dangling = cited - src_ids
    leaked = sorted(set(_INTERNAL.findall(answer)))
    tools = r.get("tools") or []
    rows.append((r["id"], r.get("http"), r.get("model_calls"), r.get("tokens"),
                 r.get("elapsed"), len(src_ids), sorted(cited), sorted(dangling), leaked,
                 ",".join(tools)))
    if dangling:
        issues.append(f"{r['id']}: dangling citations {sorted(dangling)} not in sources {sorted(src_ids)}")
    if leaked:
        issues.append(f"{r['id']}: internal fields leaked {leaked}")
    if r.get("http") != 200:
        issues.append(f"{r['id']}: HTTP {r.get('http')}")
    if any("failure" in str(f) for f in (r.get("failures") or [])):
        issues.append(f"{r['id']}: failure event")

print("id  http calls tokens elapsed sources cited dangling leaked tools")
for row in rows:
    print(row)
print("\ntotal_tokens", sum(r["tokens"] for r in d["results"]),
      "total_calls", sum(r["model_calls"] for r in d["results"]))
print("\nISSUES:")
for i in issues:
    print(" -", i)
if not issues:
    print(" (none)")

# R2 single-course fact lookup must not run a rule search.
r2 = next((r for r in d["results"] if r["id"] == "R2"), None)
if r2:
    tools = " ".join(r2.get("tools") or [])
    print("\nR2 tools:", tools, "| calls:", r2.get("model_calls"), "| tokens:", r2.get("tokens"))
    if "search_rules" in tools:
        print("R2 ISSUE: single-course lookup ran search_rules")

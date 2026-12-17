"""FINAL-07C offline evidence verification of the real qwen-plus runs.

Checks course codes/credits/categories, rule values, source pages, applicable
scope, unsupported assertions and honest UNKNOWN wording against the frozen
official staged data. No model calls, read-only.
"""
import json
import os
import re
import sqlite3
import sys

sys.path.insert(0, "/workspace/zhifu-catalog-base")
from backend.app import official_evidence as oe

DB = "/tmp/pp_final07c.sqlite"
HERE = os.path.dirname(os.path.abspath(__file__))


def evidence(name):
    """Prefer the committed copy next to this script, fall back to /tmp."""
    local = os.path.join(HERE, name)
    return local if os.path.exists(local) else "/tmp/" + name


PLAN = json.load(open(evidence("pp_final07c_plan.json"), encoding="utf-8"))
FIRST = json.load(open(evidence("pp_final07c_result.json"), encoding="utf-8"))
RECHECK = json.load(open(evidence("pp_final07c_recheck.json"), encoding="utf-8"))
RECHECK2 = json.load(open(evidence("pp_final07c_recheck2.json"), encoding="utf-8"))
LOG = open("/tmp/pp_final07c_service.log", encoding="utf-8").read().splitlines()
OUT = "/tmp/pp_final07c_verify.json"

db = sqlite3.connect(DB)
db.row_factory = sqlite3.Row
OFFICIAL = {}
for row in db.execute("SELECT curriculum_key, payload FROM curriculum_import_stage"):
    key = json.loads(row["curriculum_key"])["curriculum_id"]
    payload = json.loads(row["payload"])
    cur = payload["curriculum"]
    OFFICIAL[key] = dict(courses={c["code"]: c for c in cur["courses"]},
                         rules=cur.get("rules", []), major_name=cur.get("major_name"),
                         coverage=cur.get("coverage"))
POLICY = [json.loads(r[0]) for r in db.execute("SELECT metadata FROM official_reference_sources")]
db.close()


def tool_receipts(request_id):
    return [(m.group(1), m.group(2), m.group(3)) for line in LOG
            if (m := re.search(r"agent_tool request=(\S+) call=\d+ name=(\S+) status=(\S+)", line))
            and m.group(1) == request_id]


def evidenced(turn):
    tools = turn.get("tools") or []
    out = set()
    if any(t.startswith(("search_courses: ok", "course_details: ok")) for t in tools):
        out.add(oe.COURSE)
    if any(t.startswith("search_rules: ok") for t in tools):
        out.add(oe.RULE)
    if any(t.startswith("search_policies: ok") for t in tools) and (
            "已核阅网页摘要" in (turn.get("answer") or "")):
        out.add(oe.POLICY)
    if any(t.startswith(("student_records: ok", "credit_audit: ok")) for t in tools):
        out.add(oe.RECORD)
    if any(t.startswith("course_details: ok") for t in tools) and any(
            "先修课程：" in (turn.get("answer") or "") for _ in (0,)):
        out.add(oe.PREREQUISITE)
    return out


def verify(turn, tag):
    cid = turn.get("curriculum") or PLAN["workspaces"][turn["workspace"]]
    official = OFFICIAL[cid]
    answer = turn.get("answer") or ""
    ev = evidenced(turn)
    sentences = [s.strip() for s in re.split(r"(?<=[。！？；\n])", answer) if s.strip()]
    # Lines rendered directly from a receipt (verified rule excerpts, source
    # lists, policy-source blocks) are added after grounding; they are evidence,
    # not model claims. Exclude them from the unsupported-assertion count.
    rendered = re.compile(r"^\s*-\s.*\[\d+\]\s*$|对应文件名、页码与适用版本|^###\s"
                          r"|^\[?\d+\]?\s.*\.pdf|^\s*-\s*\[.*\]\(http|^\s*适用范围：")
    policy_block = answer.find("### 政策资料与适用性")
    unproved = []
    for s in sentences:
        if rendered.search(s) and ev:
            continue
        if policy_block >= 0 and answer.find(s) > policy_block:
            continue  # policy excerpt/source block rendered from the receipt
        domain = oe.unproved_domain(s, ev)
        if domain:
            unproved.append((domain, s[:160]))
    # Course codes mentioned in the answer must match this curriculum's catalog.
    mentioned = set(re.findall(r"(?<![A-Za-z0-9_])([A-Z]{2,4}\d{3})(?![0-9A-Za-z])", answer))
    course_check = {code: (official["courses"].get(code, {}).get("name"),
                           official["courses"].get(code, {}).get("credits"),
                           official["courses"].get(code, {}).get("category")) for code in mentioned}
    # Published rule numbers must exist in the staged rules of this curriculum.
    rule_values = {float(m.group(1)) for rule in official["rules"]
                   for m in [re.search(r"(\d+(?:\.\d+)?)\s*学分", rule["description"])] if m}
    answer_values = {float(v) for v in re.findall(r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?)\s*学分", answer)}
    course_credits = {float(c["credits"]) for c in official["courses"].values()}
    numbers = dict(answer_values= sorted(answer_values), rule_values=sorted(rule_values),
                   unsupported_numbers=sorted(answer_values - rule_values - course_credits))
    sources = [s for s in (turn.get("sources") or [])]
    source_check = [dict(file=s.get("file"), page=s.get("page"),
                         in_rules=any(r["evidence"]["file"] == s.get("file")
                                      and r["evidence"]["page"] == s.get("page")
                                      for r in official["rules"]),
                         in_courses=any((c.get("evidence") or {}).get("file") == s.get("file")
                                        and (c.get("evidence") or {}).get("page") == s.get("page")
                                        for c in official["courses"].values())) for s in sources]
    unknown = [s[:160] for s in sentences if re.search(
        r"无法核实|未核实|无法确认|不能解释为没有先修要求|待核验|未检索到|没有取得|无记载|不等于|以.{0,8}为准|尚未|未明确", s)]
    negative_conclusion = [s[:160] for s in sentences if re.search(
        r"没有强制前置课|也没有建议前置课|即无硬性前置要求|不设先修|无需任何先修|即查不到$", s)]
    # The specific no-source policy generalisations from S3-T2.
    s3t2 = [s[:160] for s in sentences if re.search(
        r"通常占总学分|毕业论文.{0,10}通常单独计|需通过校内分级考试|占总学分\s*1/3", s)]
    return dict(tag=tag, id=turn["id"], curriculum=cid, coverage=official["coverage"],
                major_name=official["major_name"], evidenced=sorted(ev),
                tools=turn.get("tools"), receipts=[r[1:] for r in tool_receipts(turn.get("request_id") or "")],
                sentences=len(sentences), unproved_count=len(unproved), unproved=unproved,
                mentioned_codes=sorted(mentioned), course_check=course_check,
                numbers=numbers, sources=source_check,
                unknown_sentences=unknown, negative_conclusions=negative_conclusion,
                s3t2_generalisations=s3t2, http=turn.get("http"), tokens=turn.get("tokens"))


rows = []
for t in FIRST["results"]:
    rows.append(verify(t, "first"))
for t in RECHECK["results"]:
    t = dict(t, curriculum=PLAN["workspaces"][next(x for x in PLAN["turns"] if x["id"] == t["id"])["workspace"]])
    rows.append(verify(t, "recheck"))
t2 = dict(RECHECK2, curriculum=PLAN["workspaces"][next(
    x for x in PLAN["turns"] if x["id"] == RECHECK2["id"])["workspace"]])
rows.append(verify(t2, "recheck2"))

summary = dict(
    turns=len(FIRST["results"]), rechecks=len(RECHECK["results"]) + 1,
    cohorts=sorted({PLAN["workspaces"][w][:9] for w in PLAN["workspaces"]}),
    curricula=sorted(PLAN["workspaces"].values()),
    first_tokens=sum(t["tokens"] for t in FIRST["results"]),
    recheck_tokens=sum(t["tokens"] for t in RECHECK["results"]) + RECHECK2["tokens"],
    total_tokens=sum(t["tokens"] for t in FIRST["results"]) + sum(t["tokens"] for t in RECHECK["results"]) + RECHECK2["tokens"],
    total_calls=sum(t["model_calls"] for t in FIRST["results"]) + sum(
        t["model_calls"] for t in RECHECK["results"]) + RECHECK2["model_calls"],
    http_errors=[(r["id"], r["http"]) for r in rows if r["http"] != 200],
    negative_conclusions=sum(len(r["negative_conclusions"]) for r in rows),
    s3t2_generalisations=sum(len(r["s3t2_generalisations"]) for r in rows),
    unproved_after_domain_gate=sum(r["unproved_count"] for r in rows),
    unsupported_numbers=sum(len(r["numbers"]["unsupported_numbers"]) for r in rows),
    unknown_sentences=sum(len(r["unknown_sentences"]) for r in rows),
    sources_valid=all(any((s["in_rules"], s["in_courses"])) for r in rows for s in r["sources"]),
    plan_sha256=FIRST["plan_sha256"],
)
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(dict(summary=summary, rows=rows), f, ensure_ascii=False, indent=1)
print(json.dumps(summary, ensure_ascii=False, indent=1))
for r in rows:
    print(r["tag"], r["id"], "unproved", r["unproved_count"], "codes", r["mentioned_codes"],
          "unknown", len(r["unknown_sentences"]), "sources", len(r["sources"]),
          "numbers", r["numbers"]["answer_values"])

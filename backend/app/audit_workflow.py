"""Apply the member 2 auditor to the current student's scoped records."""
from pathlib import Path
import hashlib
import json

from pydantic import BaseModel, ConfigDict, JsonValue, StringConstraints
from typing import Annotated, Literal

from .audit import audit_credit
from .audit.credit_audit import _rule_kind, _rule_credits
from .contracts.v3 import CreditAuditResult, CurriculumKey, RuleIssue
from .db.repository import CourseRecordRepository, StagedCurriculumRepository

DATA = Path(__file__).resolve().parents[2] / "data"


class AuditEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: CurriculumKey
    audit: dict[str, JsonValue]


class AuditSupplement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1]
    kind: Literal["official-supplement"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    curricula: list[AuditEntry]


def load_supplement(path=DATA / "curriculum_target.audit.json"):
    supplement = AuditSupplement.model_validate_json(path.read_bytes())
    entries = {tuple(item.key.model_dump().values()): item.audit for item in supplement.curricula}
    if len(entries) != len(supplement.curricula):
        raise ValueError("Duplicate audit supplement key")
    return entries


def source_matches(file, digest):
    root = (DATA / "curriculum-source").resolve()
    pdf = (root / file).resolve()
    return pdf.is_relative_to(root) and pdf.is_file() and hashlib.sha256(pdf.read_bytes()).hexdigest() == digest


def prerequisite_scan(key, staged):
    if staged.get("prerequisites") or key.program_track != "none":
        return None
    path = DATA / "curriculum_prereq_policy.json"
    if not path.is_file():
        return None
    rows = [row for row in json.loads(path.read_bytes())["curricula"]
            if row.get("curriculum") == key.model_dump(mode="json")]
    if len(rows) != 1:
        return None
    row = rows[0]
    method = row.get("method", {})
    anchor = row.get("evidence", {})
    source = staged.get("evidence") or {}
    if (row.get("status") == "NOT_SPECIFIED" and method.get("block_located") is True
            and method.get("block_lines", 0) > 0 and method.get("hits") == 0 and method.get("keywords")
            and anchor.get("file") == source.get("file") and anchor.get("page") == source.get("page")
            and anchor.get("verification") == "verified" and source.get("file")
            and source_matches(source["file"], row.get("sha256"))):
        return f"已检索《{source['file']}》第 {anchor['page']} 页起的本专业段落，未找到明确先修条款。具体课程的先修要求仍需核实。"
    return None


def additional_rules(key, staged):
    rows = []
    for item in json.loads((DATA / "foundation_rules.json").read_bytes()):
        if item["key"] != key.model_dump(mode="json"):
            continue
        file = (staged.get("evidence") or {}).get("file")
        if file and source_matches(file, item["sha256"]):
            rows.extend(rule for rule in item["rules"] if rule["evidence"]["file"] == file)
    notes = json.loads((DATA / "curriculum_notes.json").read_bytes())
    if key.cohort == notes["cohort"] and source_matches(notes["source"]["file"], notes["source"]["sha256"]):
        for doc in notes["documents"]:
            for fact in doc.get("facts", doc.get("rules", [])):
                ev = fact["evidence"]
                if ev["file"] == notes["source"]["file"] and ev["verification"] == "verified":
                    if "band" in fact:
                        detail = fact["band"] + "须修" + "、".join(fact["required"])
                        if fact["forbidden"]:
                            detail += "，不得修读" + "、".join(fact["forbidden"])
                        if fact.get("note"):
                            detail += "。" + fact["note"]
                    elif "label" in fact:
                        detail = fact["label"] + "：" + ev["excerpt"]
                    else:
                        detail = fact["value"]
                    rows.append({"description": f"限{key.cohort}级 · {doc['title']} · {detail}",
                                 "evidence": ev})
    return rows


def record_signature(records):
    snapshot = sorted((r.course_code, r.source_type, r.completion_status) for r in records)
    return hashlib.sha256(repr(snapshot).encode()).hexdigest()


def record_status(db, student, key, records):
    fallback = "PARTIAL" if records else "MISSING"
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='record_declarations'").fetchone():
        return fallback
    row = db.execute("""SELECT d.status,d.signature FROM record_declarations d JOIN curricula c
        ON c.id=d.curriculum_fk WHERE student=? AND c.cohort=? AND c.major_code=? AND c.program_track=?
        AND c.curriculum_id=? AND c.curriculum_version=?""",
        (student,key.cohort,key.major_code,key.program_track,key.curriculum_id,key.curriculum_version)).fetchone()
    if not row or row["signature"] != record_signature(records):
        return fallback
    if row["status"] == "VERIFIED_COMPLETE" and any(r.source_type != "VERIFIED" for r in records):
        return fallback
    return row["status"]


EMPTY_NOTICE = "尚未提供修读记录，实际已获学分未知，暂时无法计算实际学分缺口。"


def audit_workflow(db, context, intent, *, personal_review=False):
    key = context.curriculum
    staged = StagedCurriculumRepository(db).payload(key)
    supplement = load_supplement().get(tuple(key.model_dump().values())) if staged else None
    if supplement is None:
        return None
    targets = {kind: supplement.get(field) for kind, field in (
        ("course", "course_credits"), ("total", "min_total_credits"), ("practice", "practice_credits"),
    )}
    targets.update({f"category:{row['name']}": row["credits"] for row in supplement["categories"]})
    conflicts = [rule["rule_id"] for rule in staged["rules"]
                 if (kind := _rule_kind(rule)) in targets and targets[kind] != _rule_credits(rule)]
    if conflicts:
        staged = staged | {"rules": [rule for rule in staged["rules"] if rule["rule_id"] not in conflicts]}
    general = json.loads((DATA / "general_requirements.json").read_bytes())
    common = next(row for row in general["cohorts"] if row["cohort"] == key.cohort)
    source = common["source"]
    pdf = DATA / "curriculum-source" / source["file"]
    common_verified = hashlib.sha256(pdf.read_bytes()).hexdigest() == source["sha256"]
    records = CourseRecordRepository(db).review_records(context.student_id, key, personal=personal_review)
    completed = {r.course_code for r in records if r.completion_status == "PASSED"}
    audit_staged = staged
    if personal_review:
        from .personal_workspace import record_catalog
        from .student_catalog import program_metadata
        catalog = record_catalog(key, staged)
        metadata = program_metadata(key)
        amended_rules = []
        for rule in staged.get("rules", []):
            category = _rule_kind(rule).removeprefix("category:")
            replacement = metadata.get("categories", {}).get(category)
            if replacement:
                rule = dict(
                    rule,
                    description=f"{category}学分要求：{replacement['required']:g} 学分",
                    evidence=(rule.get("evidence") or {}) | replacement["evidence"],
                )
            amended_rules.append(rule)
        audit_staged = staged | {"courses": list(catalog.values()), "rules": amended_rules}
    result = audit_credit(audit_staged, sorted(completed), simulated=intent.source == "mock" or
                          intent.intent_type == "SCENARIO_SIMULATION")
    missing = {f"supplement-{rule_id}": "审核补充件与培养方案证据数值不一致。"
               for rule_id in conflicts}
    if not common_verified or any(not row.get("group") for row in common["courses"]):
        missing["general-mapping"] = "本届通识通修目录的来源或分类映射尚未核实。"
    if not staged.get("prerequisites"):
        missing["prerequisites"] = prerequisite_scan(key, staged) or "先修规则未提及或未核验。"
    if not any(rule["rule_id"].startswith("grad-min_total_credits") for rule in staged["rules"]):
        missing["minimum-total"] = "缺少可核验的毕业最低总学分规则。"
    if personal_review:
        completeness = record_status(db, context.student_id, key, records)
        if completeness in {"MISSING", "PARTIAL"}:
            for issue in result.rule_issues:
                if issue.status != "FAIL":
                    continue
                issue.status = "UNKNOWN"
                issue.verified_at = None
                issue.unknown_reason = "INCOMPLETE_RECORDS"
                issue.message = EMPTY_NOTICE if not records else (
                    "仅按已录入记录估算，实际缺口可能更小或为零。" + issue.message.replace("尚差", "缺口上限为"))
    personal_notice = "这是个人自查；学生自报修读记录未经教务核验。" if personal_review else None
    if missing or personal_notice:
        issues = [RuleIssue(rule_id=f"audit-gap-{name}", status="UNKNOWN", message=reason,
                            unknown_reason=reason, curriculum=key, evidence_level="UNKNOWN")
                  for name, reason in missing.items()]
        result = CreditAuditResult.model_validate(result.model_dump() | {
            "coverage": "PARTIAL", "rule_issues": [*result.rule_issues, *issues],
            "unknown_reason": result.unknown_reason or next(iter(missing.values()), personal_notice),
        })
    if intent.source == "mock":
        # RC4 requires PENDING response coverage for Mock turns.
        result = CreditAuditResult.model_validate(result.model_dump() | {"coverage": "PENDING"})
    return result

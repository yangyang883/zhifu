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
    records = CourseRecordRepository(db).completed(context.student_id, key)
    completed = {row.course_code for row in records
                 if row.completion_status == "PASSED" and row.confirmed and row.source_type == "VERIFIED"}
    if personal_review:
        verified = {row.course_code for row in records if row.source_type == "VERIFIED"}
        completed.update(row.course_code for row in records if row.source_type == "USER_DECLARED"
                         and row.completion_status == "PASSED" and row.course_code not in verified)
    result = audit_credit(staged, sorted(completed), simulated=intent.source == "mock" or
                          intent.intent_type == "SCENARIO_SIMULATION")
    missing = {f"supplement-{rule_id}": "审核补充件与培养方案证据数值不一致。"
               for rule_id in conflicts}
    if not common_verified or any(not row.get("group") for row in common["courses"]):
        missing["general-mapping"] = "本届通识通修目录的来源或分类映射尚未核实。"
    if not staged.get("prerequisites"):
        missing["prerequisites"] = "先修规则未提及或未核验。"
    if not any(rule["rule_id"].startswith("grad-min_total_credits") for rule in staged["rules"]):
        missing["minimum-total"] = "缺少可核验的毕业最低总学分规则。"
    if personal_review:
        missing["personal-review"] = "这是个人自查；学生自报修读记录未经教务核验。"
    if missing:
        issues = [RuleIssue(rule_id=f"audit-gap-{name}", status="UNKNOWN", message=reason,
                            unknown_reason=reason, curriculum=key, evidence_level="UNKNOWN")
                  for name, reason in missing.items()]
        result = CreditAuditResult.model_validate(result.model_dump() | {
            "coverage": "PARTIAL", "rule_issues": [*result.rule_issues, *issues],
            "unknown_reason": result.unknown_reason or next(iter(missing.values())),
        })
    if intent.source == "mock":
        # RC4 requires PENDING response coverage for Mock turns.
        result = CreditAuditResult.model_validate(result.model_dump() | {"coverage": "PENDING"})
    return result

"""Apply the member 2 auditor to the current student's scoped records."""
from pathlib import Path

from pydantic import BaseModel, ConfigDict, JsonValue, StringConstraints
from typing import Annotated, Literal

from .audit import audit_credit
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


def audit_workflow(db, context, intent):
    key = context.curriculum
    staged = StagedCurriculumRepository(db).payload(key)
    if not staged or tuple(key.model_dump().values()) not in load_supplement():
        return None
    records = CourseRecordRepository(db).completed(context.student_id, key)
    completed = {row.course_code for row in records
                 if row.completion_status == "PASSED" and row.confirmed and row.source_type == "VERIFIED"}
    result = audit_credit(staged, sorted(completed), simulated=intent.source == "mock" or
                          intent.intent_type == "SCENARIO_SIMULATION")
    missing = {}
    if not staged.get("prerequisites"):
        missing["prerequisites"] = "先修规则未提及或未核验。"
    if not any(rule["rule_id"].startswith("grad-min_total_credits") for rule in staged["rules"]):
        missing["minimum-total"] = "缺少可核验的毕业最低总学分规则。"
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

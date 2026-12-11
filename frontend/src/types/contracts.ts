// Generated from contracts-v3-rc4/contracts-schema.json. Do not hand-edit.
export type BusinessAction = {
  "action": "CONFIRM_PLAN" | "ROLLBACK_PLAN" | "CONFIRM_MEMORY" | "DELETE_MEMORY" | "SWITCH_CURRICULUM";
  "target_id"?: string | null;
  "target_version"?: number | null;
  "curriculum"?: CurriculumKey | null;
  "requires_confirmation"?: true;
}

export type ChatContext = {
  "request_id": string;
  "student_id"?: string | null;
  "current_plan"?: PlanVersion | null;
  "previous_plan"?: PlanVersion | null;
  "session_id"?: string | null;
  "profile"?: StudentProfile | null;
  "curriculum"?: CurriculumKey | null;
  "recent_turns"?: Array<RecentTurn>;
  "pending_clarification"?: PendingClarification | null;
  "turn_index"?: number | null;
  "effective_state"?: Array<IntentConstraint>;
  "state_version"?: number | null;
}

export type ChatTurnRequest = {
  "message": string;
  "curriculum"?: CurriculumKey | CurriculumSelector | null;
  "session_id"?: string | null;
}

export type ChatTurnResponse = {
  "request_id": string;
  "session_id"?: string | null;
  "student_id"?: string | null;
  "status": "mock" | "ok" | "clarify" | "error";
  "curriculum": CurriculumKey | null;
  "coverage": "VERIFIED" | "PARTIAL" | "PENDING";
  "message": string;
  "plans"?: Array<string>;
  "issues"?: Array<RuleIssue>;
  "intent"?: IntentResult | null;
  "state_delta"?: Array<StateDelta>;
  "profile"?: StudentProfile | null;
  "memory_candidates"?: Array<Memory>;
  "plan"?: PlanVersion | null;
  "clarification"?: string | null;
  "error"?: ErrorDetail | null;
  "source"?: "mock" | "qwen" | "system";
  "audit"?: CreditAuditResult | null;
  "planning"?: PlanningResultPayload | null;
}

export type CompletedCourseRecord = {
  "student_id": string;
  "curriculum": CurriculumKey;
  "course_code": string;
  "completion_status": "PASSED" | "FAILED" | "IN_PROGRESS";
  "source_type": "VERIFIED" | "USER_DECLARED" | "SIMULATED";
  "confirmed"?: boolean;
  "source_ref"?: string | null;
}

export type CreditAuditResult = {
  "curriculum": CurriculumKey;
  "rule_issues"?: Array<RuleIssue>;
  "coverage": "VERIFIED" | "PARTIAL" | "PENDING";
  "unknown_reason"?: string | null;
  "evidence_refs"?: Array<string>;
  "audited_at"?: string | null;
  "simulated"?: boolean;
}

export type CurriculumKey = {
  "cohort": 2024 | 2025;
  "major_code": string;
  "program_track": string;
  "curriculum_id": string;
  "curriculum_version": string;
}

export type CurriculumSelector = {
  "cohort"?: 2024 | 2025 | null;
  "major_code"?: string | null;
  "program_track"?: string | null;
  "curriculum_id"?: string | null;
  "curriculum_version"?: string | null;
}

export type ErrorDetail = {
  "code": "INVALID_REQUEST" | "CURRICULUM_REQUIRED" | "CURRICULUM_AMBIGUOUS" | "CURRICULUM_NOT_FOUND" | "CURRICULUM_MISMATCH" | "PROGRAM_TRACK_REQUIRED" | "SERVICE_UNAVAILABLE" | "GATEWAY_TIMEOUT" | "UPSTREAM_ERROR" | "UPSTREAM_SCHEMA_INVALID" | "CONTEXT_CONFLICT" | "FORBIDDEN" | "STATE_VERSION_CONFLICT" | "INTENT_CLARIFICATION_REQUIRED";
  "message": string;
}

export type InfeasibilityPayload = {
  "status": "UNSAT" | "UNKNOWN";
  "truncated"?: boolean;
  "enumerated_count"?: number;
  "summary": string;
  "failed_check_counts"?: Record<string, number>;
  "top_conflict_pairs"?: Array<string>;
  "most_involved_courses"?: Array<string>;
  "is_simulated"?: boolean;
}

export type IntentClarification = {
  "reason": string;
  "question": string;
  "missing_fields"?: Array<string>;
  "conflicts"?: Array<string>;
}

export type IntentConstraint = {
  "key": string;
  "action": "add" | "remove" | "update";
  "params"?: Record<string, JsonValue>;
  "scope": "long_term" | "current_plan" | "fact" | "simulation";
  "source_text"?: string | null;
  "original_scope"?: "long_term" | "current_plan" | "fact" | null;
}

export type IntentResult = {
  "intent_type": "PROFILE_SETUP" | "COURSE_QUERY" | "CREDIT_AUDIT" | "PLAN_CREATE" | "PLAN_UPDATE" | "PREFERENCE_UPDATE" | "SCENARIO_SIMULATION" | "CLARIFY" | "CONFIRM_PLAN" | "ROLLBACK_PLAN" | "CONFIRM_MEMORY" | "DELETE_MEMORY" | "SWITCH_CURRICULUM";
  "entities"?: Record<string, JsonValue>;
  "constraints"?: Array<IntentConstraint>;
  "state_delta"?: Array<StateDelta>;
  "business_action"?: BusinessAction | null;
  "needs_clarification"?: boolean;
  "clarification_question"?: string | null;
  "clarification_info"?: IntentClarification | null;
  "source": "mock" | "qwen";
  "prompt_version": string;
  "request_id"?: string | null;
  "model"?: string | null;
  "confidence"?: number | null;
  "read_only"?: boolean;
  "requires_confirmation"?: boolean;
  "error_code"?: string | null;
}

export type JsonValue = unknown

export type Memory = {
  "memory_id": string;
  "student_id": string;
  "category": "long_term" | "current_plan" | "fact" | "simulation";
  "content": string;
  "status"?: "pending" | "confirmed" | "deleted";
  "source": "mock" | "qwen" | "user" | "system";
  "curriculum"?: CurriculumKey | null;
  "created_at": string;
}

export type PendingClarification = {
  "student_id": string;
  "session_id": string;
  "curriculum"?: CurriculumKey | null;
  "turn_index": number;
  "field": string;
  "question": string;
}

export type PlanCandidatePayload = {
  "candidate_id": string;
  "course_codes": Array<string>;
  "total_credits": number;
  "valid": boolean;
  "has_unknown": boolean;
  "unknown_count"?: number;
  "hard_issues"?: Array<RuleIssue>;
  "soft_score"?: Record<string, number> | null;
  "soft_score_detail"?: SoftScoreSummary | null;
  "selected_offerings"?: Record<string, string>;
  "diff_summary"?: string | null;
  "unmet_preferences"?: Array<string>;
  "evidence_refs"?: Array<string>;
  "label"?: string;
  "is_simulated"?: boolean;
}

export type PlanVersion = {
  "plan_id": string;
  "student_id": string;
  "curriculum": CurriculumKey;
  "version": number;
  "status": "draft" | "confirmed" | "superseded" | "simulation";
  "created_at": string;
}

export type PlanningResultPayload = {
  "request_id": string;
  "student_id": string;
  "curriculum": CurriculumKey;
  "plan_version"?: PlanVersion | null;
  "is_simulated": boolean;
  "plan_candidates"?: Array<PlanCandidatePayload>;
  "planning_status": "OK" | "INSUFFICIENT_CANDIDATES" | "UNSAT" | "UNKNOWN" | "INVALID";
  "truncated"?: boolean;
  "enumerated_count"?: number;
  "infeasibility"?: InfeasibilityPayload | null;
  "relaxations"?: Array<RelaxationSuggestionPayload>;
  "scenario_diff"?: ScenarioDiffPayload | null;
  "errors"?: Array<RuleIssue>;
  "warnings"?: Array<string>;
}

export type RecentTurn = {
  "student_id": string;
  "session_id": string;
  "curriculum"?: CurriculumKey | null;
  "turn_index": number;
  "role": "user" | "assistant";
  "text": string;
}

export type RelaxationSuggestionPayload = {
  "suggestion_id": string;
  "step_count"?: 1 | 2;
  "action_type": "REMOVE_CANDIDATE_COURSE" | "RELAX_CREDIT_MIN" | "RELAX_CREDIT_MAX" | "REMOVE_REQUIRED_COURSE" | "REMOVE_TWO_CANDIDATE_COURSES" | "RELAX_CREDIT_AND_REMOVE_COURSE";
  "description": string;
  "removed_courses_count"?: number;
  "relaxation_magnitude"?: number;
  "verified_valid_candidate_count": number;
  "target_courses"?: Array<string>;
  "new_min_credits"?: number | null;
  "new_max_credits"?: number | null;
}

export type RuleIssue = {
  "rule_id": string;
  "status": "PASS" | "FAIL" | "UNKNOWN";
  "message": string;
  "code"?: string | null;
  "course_codes"?: Array<string>;
  "evidence_level"?: "COMPUTED" | "SOURCE_BACKED" | "USER_DECLARED" | "UNKNOWN" | null;
  "source_ref"?: string | null;
  "curriculum"?: CurriculumKey | null;
  "verified_at"?: string | null;
  "unknown_reason"?: string | null;
}

export type ScenarioDiffPayload = {
  "added_courses"?: Array<string>;
  "removed_courses"?: Array<string>;
  "credit_delta"?: number;
  "hard_constraint_changes"?: Array<string>;
  "score_delta"?: number | null;
  "summary": string;
}

export type SoftScoreSummary = {
  "total_score": number;
  "item_scores"?: Record<string, number>;
  "neutral_scored_items"?: Record<string, number>;
  "weights"?: Record<string, number>;
  "unknown_items"?: Array<string>;
  "unmet_preferences"?: Array<string>;
  "summary": string;
  "based_on_simulated_schedule"?: boolean;
}

export type StateDelta = {
  "operation": "ADD" | "REMOVE" | "UPDATE" | "CLARIFY";
  "target"?: string | null;
  "value"?: JsonValue | null;
  "expected_version"?: number | null;
}

export type StudentProfile = {
  "student_id": string;
  "cohort": 2024 | 2025;
  "major_code"?: string | null;
  "program_track"?: string | null;
  "curriculum"?: CurriculumKey | null;
}

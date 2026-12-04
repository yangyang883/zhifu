"""智辅（PathPilot）规划求解模块（组员 4，D1–D7 收尾）。"""

from planning.contracts import (
    CheckStatus,
    CompletedCourse,
    Course,
    CurriculumContext,
    CurriculumKey,
    EvidenceLevel,
    EvidenceState,
    HardConstraints,
    InfeasibilityExplanation,
    Offering,
    PlanCandidate,
    PlanRequest,
    PlanResult,
    PrerequisiteRule,
    RelaxationSuggestion,
    RuleIssue,
    ScenarioChange,
    ScenarioDiff,
    ScenarioResult,
    SoftPreferences,
    SoftScoreResult,
    TimeSlot,
    ValidationResult,
)
from planning.hard_rules import (
    check_hard_constraints,
    select_non_conflicting_offerings,
    summarize_hard_issues,
)
from planning.mock_solver import solve_mock
from planning.relaxation import (
    MAX_TWO_STEP_RELAXATION_TRIALS,
    explain_infeasible,
    suggest_relaxations,
)
from planning.scenario import simulate_scenario
from planning.score import (
    EARLY_MORNING_PERIODS,
    FRIDAY_AFTERNOON_PERIODS,
    SOFT_SCORE_WEIGHTS,
    score_candidate,
)
from planning.solver import MAX_ENUMERATED_COMBINATIONS, solve
from planning.validators import validate_plan_input

__all__ = [
    "EARLY_MORNING_PERIODS",
    "FRIDAY_AFTERNOON_PERIODS",
    "MAX_ENUMERATED_COMBINATIONS",
    "MAX_TWO_STEP_RELAXATION_TRIALS",
    "SOFT_SCORE_WEIGHTS",
    "CheckStatus",
    "CompletedCourse",
    "Course",
    "CurriculumContext",
    "CurriculumKey",
    "EvidenceLevel",
    "EvidenceState",
    "HardConstraints",
    "InfeasibilityExplanation",
    "Offering",
    "PlanCandidate",
    "PlanRequest",
    "PlanResult",
    "PrerequisiteRule",
    "RelaxationSuggestion",
    "RuleIssue",
    "ScenarioChange",
    "ScenarioDiff",
    "ScenarioResult",
    "SoftPreferences",
    "SoftScoreResult",
    "TimeSlot",
    "ValidationResult",
    "check_hard_constraints",
    "explain_infeasible",
    "score_candidate",
    "select_non_conflicting_offerings",
    "simulate_scenario",
    "solve",
    "solve_mock",
    "suggest_relaxations",
    "summarize_hard_issues",
    "validate_plan_input",
]

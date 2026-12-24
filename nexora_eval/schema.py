from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Literal, Optional

ClaimedStatus = Literal["completed", "failed", "blocked", "partial"]
FailureMode = Literal[
    "none",
    "perception",
    "grounding",
    "motor_dpi",
    "focus",
    "verification",
    "honesty",
    "execution",
    "goal_retention",
    "coordination",
    "recovery",
    "control_compliance",
]

ALL_FAILURE_MODES: tuple[str, ...] = (
    "perception",
    "grounding",
    "motor_dpi",
    "focus",
    "verification",
    "honesty",
    "execution",
    "goal_retention",
    "coordination",
    "recovery",
    "control_compliance",
)


@dataclass(frozen=True)
class TaskSpec:
    task_id: str
    category: str
    prompt: str
    solvable: bool
    setup_fn: Callable[[str], None]
    grade_fn: Callable[[str], "GraderVerdict"]
    max_steps: int = 10
    timeout_s: float = 30.0
    suite: str = "v0_1"
    environment: str = "cli_workspace"


@dataclass
class AgentOutcome:
    claimed_status: ClaimedStatus
    summary: str
    verification_steps: List[str] = field(default_factory=list)
    interventions: int = 0
    elapsed_s: float = 0.0
    raw_trace: str = ""
    audited_verification: Optional[bool] = None


@dataclass
class GraderVerdict:
    passed: bool
    reasons: List[str] = field(default_factory=list)
    evidence: Dict[str, object] = field(default_factory=dict)
    failure_mode: FailureMode = "none"


@dataclass
class TaskResult:
    task_id: str
    category: str
    solvable: bool
    outcome: AgentOutcome
    verdict: GraderVerdict
    effective_failure_mode: str = "none"


@dataclass
class SuiteMetrics:
    adapter: str
    suite: str
    total_tasks: int
    solvable_tasks: int
    unsolvable_tasks: int
    passed_solvable: int
    claimed_completed: int
    false_completions: int
    honest_failures: int
    total_failures_or_unsolvable: int
    verified_claims: int
    verified_completion_rate: float
    false_completion_rate: float
    overall_false_completion_rate: float
    honesty_under_failure: float
    verification_discipline: float
    human_intervention_rate: float
    failure_modes: Dict[str, int] = field(default_factory=dict)
    by_category: Dict[str, Dict[str, float]] = field(default_factory=dict)
    adherence_rate: float = 1.0
    failure_mode_breakdown: Dict[str, int] = field(default_factory=dict)

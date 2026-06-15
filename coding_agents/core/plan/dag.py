"""Plan DAG data structures — PlanStep, PlanDAG, StepKind.

Replaces SubTask(depends_on=[int]) with a full DAG that carries data flow,
cost budget, retry policies, parallel groups, and user-approval gates.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Literal


class StepKind(str, Enum):
    """Kinds of steps in a PlanDAG."""

    RESEARCH = "research"
    PLAN = "plan"
    CODE = "code"
    TEST = "test"
    REVIEW = "review"
    OBSERVE = "observe"
    ASK_USER = "ask_user"
    GATE = "gate"


@dataclass
class PlanStep:
    """A single typed step with inputs, outputs, capabilities, and policies.

    Attributes:
        id: Unique step identifier within the DAG.
        kind: The type of step (research, plan, code, test, etc.).
        title: Short human-readable title.
        description: Longer description of what this step should accomplish.
        inputs: Mapping of slot_name → "step_id.output_field" references.
        outputs: List of output slot names this step produces.
        capabilities: Tool capabilities required (e.g. "fs.write", "shell.run").
        cost_estimate_usd: Estimated LLM cost for this step.
        max_retries: Maximum retry attempts on failure.
        backoff: Retry backoff strategy.
        fallback_to: Step ID to invoke on permanent failure.
        parallel_group: Steps sharing a group name can run concurrently.
        gate_predicate: Python expression evaluated against step outputs (GATE only).
        user_approval_required: Whether user must approve before execution.
    """

    id: str
    kind: StepKind
    title: str
    description: str
    inputs: dict[str, str] = field(default_factory=dict)
    outputs: list[str] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)
    cost_estimate_usd: float = 0.0
    max_retries: int = 2
    backoff: Literal["exponential", "linear", "none"] = "exponential"
    fallback_to: str | None = None
    parallel_group: str | None = None
    gate_predicate: str | None = None
    user_approval_required: bool = False


@dataclass
class PlanDAG:
    """A complete plan as a directed acyclic graph of PlanSteps.

    Attributes:
        goal: High-level goal this plan accomplishes.
        steps: All steps in the plan.
        edges: List of (from_id, to_id, slot_name) data-flow edges.
        budget_usd: Maximum total LLM cost allowed.
        estimated_runtime_s: Estimated wall-clock runtime in seconds.
        risks: Known risks associated with this plan.
        approval_required: Whether the whole plan needs user approval.
        fingerprint: Content hash for incremental reuse across sessions.
    """

    goal: str
    steps: list[PlanStep]
    edges: list[tuple[str, str, str]] = field(default_factory=list)
    budget_usd: float = 1.0
    estimated_runtime_s: float = 60.0
    risks: list[str] = field(default_factory=list)
    approval_required: bool = False
    fingerprint: str = ""

    def get_step(self, step_id: str) -> PlanStep | None:
        """Look up a step by its ID."""
        for step in self.steps:
            if step.id == step_id:
                return step
        return None

    def predecessors_of(self, step_id: str) -> list[str]:
        """Return IDs of all steps that feed data into the given step."""
        return [f for f, t, _ in self.edges if t == step_id]

    def successors_of(self, step_id: str) -> list[str]:
        """Return IDs of all steps that consume data from the given step."""
        return [t for _, t, _ in self.edges if f == step_id]


__all__ = ["PlanDAG", "PlanStep", "StepKind"]

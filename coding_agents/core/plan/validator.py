"""Plan DAG validator — cycle detection, input satisfaction, budget checks."""

from __future__ import annotations

from collections import defaultdict, deque

from coding_agents.core.plan.dag import PlanDAG


class PlanValidationError(Exception):
    """Raised when a PlanDAG fails validation."""


def validate_no_cycles(dag: PlanDAG) -> None:
    """Check that the DAG contains no directed cycles.

    Uses Kahn's algorithm (topological sort). Raises PlanValidationError
    if a cycle is detected.

    Args:
        dag: The PlanDAG to validate.

    Raises:
        PlanValidationError: If a cycle is found.
    """
    in_degree: dict[str, int] = {s.id: 0 for s in dag.steps}
    adj: dict[str, list[str]] = {s.id: [] for s in dag.steps}

    for from_id, to_id, _slot in dag.edges:
        adj[from_id].append(to_id)
        in_degree[to_id] = in_degree.get(to_id, 0) + 1

    queue: deque[str] = deque(sid for sid, deg in in_degree.items() if deg == 0)
    visited_count = 0

    while queue:
        node = queue.popleft()
        visited_count += 1
        for neighbor in adj.get(node, []):
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    if visited_count != len(dag.steps):
        unvisited = [s.id for s in dag.steps if in_degree.get(s.id, 0) > 0]
        raise PlanValidationError(
            f"Cycle detected in PlanDAG. Unvisited steps: {unvisited}"
        )


def validate_inputs_satisfied(dag: PlanDAG) -> None:
    """Check that every step's input slots are satisfied by upstream edges.

    Args:
        dag: The PlanDAG to validate.

    Raises:
        PlanValidationError: If any step requires an input that has no edge.
    """
    # Build map of step_id → set of (from_id, slot) incoming edges
    incoming: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for from_id, to_id, slot in dag.edges:
        incoming[to_id].add((from_id, slot))

    for step in dag.steps:
        for slot_name, ref in step.inputs.items():
            found = any(slot == slot_name for _, slot in incoming.get(step.id, set()))
            if not found:
                raise PlanValidationError(
                    f"Step '{step.id}' requires input slot '{slot_name}' "
                    f"(ref: {ref}) but no edge provides it."
                )


def validate_within_budget(dag: PlanDAG) -> None:
    """Check that the sum of step cost estimates does not exceed the DAG budget.

    Args:
        dag: The PlanDAG to validate.

    Raises:
        PlanValidationError: If the estimated total cost exceeds budget_usd.
    """
    total = sum(s.cost_estimate_usd for s in dag.steps)
    if total > dag.budget_usd:
        raise PlanValidationError(
            f"Estimated cost (${total:.4f}) exceeds budget (${dag.budget_usd:.4f})"
        )


def validate(dag: PlanDAG) -> list[str]:
    """Run all validations and return a list of warnings.

    Args:
        dag: The PlanDAG to validate.

    Returns:
        A list of warning strings (empty if all checks pass).
    """
    warnings: list[str] = []

    try:
        validate_no_cycles(dag)
    except PlanValidationError as exc:
        raise

    try:
        validate_inputs_satisfied(dag)
    except PlanValidationError as exc:
        raise

    try:
        validate_within_budget(dag)
    except PlanValidationError:
        warnings.append(
            f"Plan cost exceeds budget of ${dag.budget_usd:.2f}. "
            "Consider reducing step count or increasing budget."
        )

    # Warn on steps with no outputs and no successors
    for step in dag.steps:
        if step.kind.value == "gate":
            continue
        has_successors = any(f == step.id for f, _t, _s in dag.edges)
        if not has_successors and not step.outputs:
            warnings.append(
                f"Step '{step.id}' has no successors and no declared outputs."
            )

    return warnings


__all__ = [
    "PlanValidationError",
    "validate",
    "validate_inputs_satisfied",
    "validate_no_cycles",
    "validate_within_budget",
]

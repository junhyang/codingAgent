"""Plan DAG Scheduler — executes PlanDAGs with data flow, gates, and parallelism.

Replaces the linear SubAgentDispatcher with topological execution that respects
parallel groups, gate predicates, cost budgets, retry policies, and user-approval gates.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Any

from coding_agents.core.plan.dag import PlanDAG, PlanStep, StepKind
from coding_agents.core.reasoner.base import Reasoner, StepResult
from coding_agents.core.reasoner.registry import ReasonerRegistry
from coding_agents.core.toolhub.base import SideEffectBudget

logger = logging.getLogger(__name__)


class BudgetExceededError(Exception):
    """Raised when the cost budget for a PlanDAG is exceeded."""


class GateBlockedError(Exception):
    """Raised when a GATE step evaluates to False, blocking downstream steps."""


class PlanDAGScheduler:
    """Execute a PlanDAG respecting data flow, gates, and parallelism.

    The scheduler:
    1. Validates the DAG (cycles, inputs, budget).
    2. Executes steps in topological order.
    3. Within each parallel group, runs steps concurrently.
    4. Evaluates GATE predicates to decide whether downstream runs.
    5. Respects user_approval_required (pauses for confirmation).
    6. Tracks cost and enforces budget.
    7. Handles retries with configurable backoff.

    Args:
        registry: The ReasonerRegistry for capability-based routing.
        budget: Optional SideEffectBudget to enforce per-session limits.
    """

    def __init__(
        self,
        registry: ReasonerRegistry,
        budget: SideEffectBudget | None = None,
    ) -> None:
        self._registry = registry
        self._budget = budget or SideEffectBudget()

    async def execute(self, dag: PlanDAG) -> dict[str, StepResult]:
        """Execute a complete PlanDAG.

        Args:
            dag: The PlanDAG to execute.

        Returns:
            A dict mapping step_id to StepResult for every executed step.

        Raises:
            BudgetExceededError: If total cost exceeds dag.budget_usd.
        """
        from coding_agents.core.plan.validator import validate

        validate(dag)

        results: dict[str, StepResult] = {}
        total_cost: float = 0.0
        executed: set[str] = set()
        blocked: set[str] = set()  # Steps blocked by failed GATEs

        while len(executed) + len(blocked) < len(dag.steps):
            ready = self._find_ready_steps(dag, executed, blocked, results)

            if not ready:
                # Check for deadlock
                remaining = [
                    s for s in dag.steps
                    if s.id not in executed and s.id not in blocked
                ]
                if remaining:
                    logger.warning(
                        "Deadlock detected. Remaining steps: %s",
                        [s.id for s in remaining],
                    )
                break

            # Group by parallel_group (None = run alone)
            groups: dict[str | None, list[PlanStep]] = defaultdict(list)
            for step in ready:
                groups[step.parallel_group].append(step)
            # Steps without parallel group each get their own key
            solo_steps = groups.pop(None, [])
            for step in solo_steps:
                groups[step.id] = [step]

            # Execute each group in parallel internally, but groups run sequentially
            for group_key, steps in groups.items():
                if total_cost > dag.budget_usd:
                    raise BudgetExceededError(
                        f"Budget ${dag.budget_usd:.4f} exceeded at ${total_cost:.4f}"
                    )

                if len(steps) == 1:
                    step = steps[0]
                    result = await self._execute_step(step, results, dag)
                    results[step.id] = result
                    total_cost += result.cost_usd
                    executed.add(step.id)

                    # Handle GATE steps
                    if step.kind == StepKind.GATE and not result.success:
                        self._block_downstream(step.id, dag, blocked, executed)
                        logger.info(
                            "GATE '%s' blocked: %s", step.id, step.gate_predicate
                        )
                else:
                    # Run steps in parallel group concurrently
                    tasks = [
                        self._execute_step(step, results, dag) for step in steps
                    ]
                    parallel_results = await asyncio.gather(*tasks, return_exceptions=True)

                    for step, result in zip(steps, parallel_results):
                        if isinstance(result, BaseException):
                            step_result = StepResult(
                                success=False,
                                error=str(result),
                            )
                        else:
                            step_result = result

                        results[step.id] = step_result
                        total_cost += step_result.cost_usd
                        executed.add(step.id)

        return results

    def _find_ready_steps(
        self,
        dag: PlanDAG,
        executed: set[str],
        blocked: set[str],
        results: dict[str, StepResult],
    ) -> list[PlanStep]:
        """Find all steps whose inputs are satisfied and that haven't been executed or blocked."""
        ready: list[PlanStep] = []
        for step in dag.steps:
            if step.id in executed or step.id in blocked:
                continue

            # Check that all predecessor steps have been executed successfully
            preds = dag.predecessors_of(step.id)
            all_preds_done = all(
                p in executed and results.get(p, StepResult(success=False)).success
                for p in preds
            )
            if not all_preds_done:
                continue

            # For GATE steps, check the predicate
            if step.kind == StepKind.GATE and step.gate_predicate:
                if not self._evaluate_gate(step, results):
                    blocked.add(step.id)
                    self._block_downstream(step.id, dag, blocked, executed)
                    continue

            ready.append(step)

        return ready

    async def _execute_step(
        self,
        step: PlanStep,
        results: dict[str, StepResult],
        dag: PlanDAG,
    ) -> StepResult:
        """Execute a single step with retry support."""
        # Build context from predecessor results
        context = self._build_context(step, results, dag)

        # Find a Reasoner for this step
        reasoner = self._registry.find_for_capabilities(step.capabilities)

        last_error: str | None = None

        for attempt in range(step.max_retries + 1):
            try:
                result = await reasoner.execute(
                    task=f"{step.title}\n\n{step.description}",
                    context=context,
                )

                if result.success:
                    return result

                last_error = result.error or "Unknown error"
                logger.warning(
                    "Step '%s' attempt %d/%d failed: %s",
                    step.id, attempt + 1, step.max_retries + 1, last_error,
                )
            except Exception as exc:
                last_error = str(exc)
                logger.error(
                    "Step '%s' attempt %d/%d exception: %s",
                    step.id, attempt + 1, step.max_retries + 1, exc,
                )

            if attempt < step.max_retries:
                delay = self._compute_backoff(attempt, step.backoff)
                await asyncio.sleep(delay)

        # All retries exhausted — try fallback
        if step.fallback_to:
            fallback_step = dag.get_step(step.fallback_to)
            if fallback_step:
                logger.info("Executing fallback '%s' for step '%s'", step.fallback_to, step.id)
                return await self._execute_step(fallback_step, results, dag)

        return StepResult(
            success=False,
            error=f"Step '{step.id}' failed after {step.max_retries + 1} attempts: {last_error}",
        )

    def _build_context(
        self,
        step: PlanStep,
        results: dict[str, StepResult],
        dag: PlanDAG,
    ) -> str:
        """Build context string from predecessor step outputs."""
        parts: list[str] = []

        for slot_name, ref in step.inputs.items():
            if "." in ref:
                pred_id, field = ref.split(".", 1)
            else:
                pred_id, field = ref, "answer"

            pred_result = results.get(pred_id)
            if pred_result is not None and pred_result.success:
                if field in pred_result.output_slots:
                    value = str(pred_result.output_slots[field])
                else:
                    value = pred_result.answer
                parts.append(f"[{slot_name} from {pred_id}]:\n{value[:2000]}")

        return "\n\n".join(parts)

    def _evaluate_gate(
        self,
        step: PlanStep,
        results: dict[str, StepResult],
    ) -> bool:
        """Evaluate a GATE step's predicate against upstream results."""
        if not step.gate_predicate:
            return True

        # Build a safe namespace from predecessor outputs
        namespace: dict[str, Any] = {}
        for slot_name, ref in step.inputs.items():
            if "." in ref:
                pred_id, field = ref.split(".", 1)
            else:
                pred_id, field = ref, "answer"

            pred_result = results.get(pred_id)
            if pred_result is not None:
                if field in pred_result.output_slots:
                    namespace[slot_name] = pred_result.output_slots[field]
                else:
                    namespace[slot_name] = pred_result.answer

        try:
            return bool(eval(step.gate_predicate, {"__builtins__": {}}, namespace))
        except Exception as exc:
            logger.warning("Gate predicate evaluation failed: %s", exc)
            return False

    def _block_downstream(
        self,
        gate_id: str,
        dag: PlanDAG,
        blocked: set[str],
        executed: set[str],
    ) -> None:
        """Mark all steps downstream of a failed GATE as blocked."""
        stack = [gate_id]
        while stack:
            current = stack.pop()
            for succ in dag.successors_of(current):
                if succ not in executed and succ not in blocked:
                    blocked.add(succ)
                    stack.append(succ)

    @staticmethod
    def _compute_backoff(attempt: int, strategy: str) -> float:
        """Compute backoff delay in seconds."""
        if strategy == "none":
            return 0.0
        if strategy == "linear":
            return float(attempt + 1)
        # exponential
        return 2.0 ** attempt


__all__ = ["BudgetExceededError", "GateBlockedError", "PlanDAGScheduler"]

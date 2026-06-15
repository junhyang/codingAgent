"""Reasoner Registry — capability-based routing for PlanStep execution.

Replaces the hard-coded AGENT_MAP from v1 with dynamic capability matching.
"""

from __future__ import annotations

import logging

from coding_agents.core.reasoner.base import Reasoner, ReasonerSpec, StepResult

logger = logging.getLogger(__name__)


class NoReasonerError(Exception):
    """Raised when no Reasoner can satisfy a step's capabilities."""


class ReasonerRegistry:
    """Registry that routes PlanSteps to Reasoners by capability matching.

    A Reasoner can execute a step when every capability required by the
    step is present in the Reasoner's capability set.
    """

    def __init__(self) -> None:
        self._reasoners: dict[str, Reasoner] = {}

    def register(self, reasoner: Reasoner) -> None:
        """Register a Reasoner by its spec name.

        Args:
            reasoner: The Reasoner instance to register.
        """
        name = reasoner.spec.name
        self._reasoners[name] = reasoner
        logger.debug("Registered Reasoner '%s'", name)

    def get(self, name: str) -> Reasoner | None:
        """Look up a Reasoner by name."""
        return self._reasoners.get(name)

    def find_for_capabilities(self, required: list[str]) -> Reasoner:
        """Find a Reasoner whose capabilities cover all required capabilities.

        Args:
            required: List of capability strings needed.

        Returns:
            The best-matching Reasoner.

        Raises:
            NoReasonerError: If no Reasoner satisfies all required capabilities.
        """
        required_set = set(required)
        best: tuple[Reasoner, int] | None = None

        for reasoner in self._reasoners.values():
            reasoner_caps = set(reasoner.spec.capabilities.to_capability_list())
            if required_set.issubset(reasoner_caps):
                match_count = len(required_set & reasoner_caps)
                if best is None or match_count < best[1]:
                    best = (reasoner, match_count)

        if best is None:
            raise NoReasonerError(
                f"No Reasoner satisfies required capabilities: {required}"
            )

        return best[0]

    def list_all(self) -> list[ReasonerSpec]:
        """Return specs for all registered Reasoners."""
        return [r.spec for r in self._reasoners.values()]


__all__ = ["NoReasonerError", "ReasonerRegistry"]

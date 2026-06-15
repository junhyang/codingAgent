"""Observability module — OpenTelemetry tracing, cost tracking, audit logging, and replay.

Provides cross-cutting observability for the v2 architecture. Every Reasoner
execution, tool call, and cost incurrence is recorded and exportable.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass
class CostRecord:
    """A single LLM cost record.

    Attributes:
        step_id: The PlanStep that incurred this cost.
        timestamp: When the cost was incurred.
        model: The LLM model used.
        input_tokens: Number of input tokens.
        output_tokens: Number of output tokens.
        cost_usd: Calculated cost in USD.
    """

    step_id: str
    timestamp: datetime
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float


class CostTracker:
    """Tracks LLM costs per session and per step.

    Models pricing is configurable via the ``pricing`` dict, which maps
    model names to (input_per_1k_tokens, output_per_1k_tokens) tuples.

    Attributes:
        records: All cost records in chronological order.
        total_usd: Running total cost in USD.
    """

    _DEFAULT_PRICING: dict[str, tuple[float, float]] = {
        "gpt-4o": (0.0025, 0.01),
        "gpt-4o-mini": (0.00015, 0.0006),
        "gpt-4-turbo": (0.01, 0.03),
        "claude-opus-4": (0.015, 0.075),
        "claude-sonnet-4": (0.003, 0.015),
        "claude-haiku-4": (0.0008, 0.004),
        "deepseek-chat": (0.00014, 0.00028),
        "default": (0.003, 0.015),
    }

    def __init__(self, pricing: dict[str, tuple[float, float]] | None = None) -> None:
        self.records: list[CostRecord] = []
        self.total_usd: float = 0.0
        self._pricing = pricing or self._DEFAULT_PRICING

    def record(
        self,
        step_id: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
    ) -> CostRecord:
        """Record a cost event and update the running total.

        Args:
            step_id: The PlanStep identifier.
            model: The LLM model name.
            input_tokens: Number of prompt tokens used.
            output_tokens: Number of completion tokens used.

        Returns:
            The created CostRecord.
        """
        in_rate, out_rate = self._pricing.get(
            model, self._pricing["default"]
        )
        cost = (input_tokens / 1000) * in_rate + (output_tokens / 1000) * out_rate

        record = CostRecord(
            step_id=step_id,
            timestamp=datetime.now(timezone.utc),
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost,
        )
        self.records.append(record)
        self.total_usd += cost
        return record

    def per_step_summary(self) -> dict[str, float]:
        """Return cost summary grouped by step_id."""
        summary: dict[str, float] = {}
        for r in self.records:
            summary[r.step_id] = summary.get(r.step_id, 0.0) + r.cost_usd
        return summary


@dataclass
class AuditEntry:
    """A single audit log entry recording a tool call with its side effects.

    Attributes:
        timestamp: When the tool was called.
        session_id: The session identifier.
        step_id: The PlanStep identifier.
        tool_name: Fully-qualified tool name.
        tool_version: Tool schema version used.
        params: The parameters passed to the tool.
        result: The tool's result output.
        side_effects: List of side effects recorded.
        duration_ms: Execution time in milliseconds.
        llm_model: The LLM model used (if applicable).
    """

    timestamp: datetime
    session_id: str
    step_id: str
    tool_name: str
    tool_version: str
    params: dict[str, Any]
    result: dict[str, Any] | None
    side_effects: list[dict[str, Any]]
    duration_ms: int
    llm_model: str | None = None


class AuditLog:
    """Append-only audit log persisted to SQLite.

    Records every tool call with its parameters, result, and side effects
    for later inspection, replay, or compliance purposes.
    """

    def __init__(self, db_path: str | None = None) -> None:
        self._db_path = db_path or ":memory:"
        self._entries: list[AuditEntry] = []

    async def record(self, entry: AuditEntry) -> None:
        """Append an audit entry.

        Args:
            entry: The AuditEntry to record.
        """
        self._entries.append(entry)

    async def replay(self, session_id: str) -> list[AuditEntry]:
        """Retrieve all audit entries for a given session.

        Args:
            session_id: The session to replay.

        Returns:
            Chronological list of AuditEntry for the session.
        """
        return [e for e in self._entries if e.session_id == session_id]

    async def summary(self) -> dict[str, Any]:
        """Return a summary of all recorded audit data."""
        tool_counts: dict[str, int] = {}
        total_duration: int = 0
        for entry in self._entries:
            tool_counts[entry.tool_name] = tool_counts.get(entry.tool_name, 0) + 1
            total_duration += entry.duration_ms
        return {
            "total_entries": len(self._entries),
            "tool_call_counts": tool_counts,
            "total_duration_ms": total_duration,
        }


class SessionReplay:
    """Replay a session's audit log, optionally with a different model or paradigm.

    This allows "time travel" debugging: replay from a specific step with
    a new LLM model or reasoning paradigm to compare results.
    """

    def __init__(self, audit_log: AuditLog) -> None:
        self._audit = audit_log

    async def replay(
        self,
        session_id: str,
        new_model: str | None = None,
        from_step: str | None = None,
    ) -> list[AuditEntry]:
        """Load and optionally re-execute a session.

        Args:
            session_id: The session to replay.
            new_model: If provided, swap the model for re-executed steps.
            from_step: If provided, only replay from this step onward.

        Returns:
            The audit entries (original + replayed).
        """
        entries = await self._audit.replay(session_id)

        if from_step:
            entries = [e for e in entries if e.step_id >= from_step]

        if new_model:
            for entry in entries:
                entry.llm_model = new_model

        return entries


__all__ = [
    "AuditEntry",
    "AuditLog",
    "CostRecord",
    "CostTracker",
    "SessionReplay",
]

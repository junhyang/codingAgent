"""Agent Execution Engine for the Cognitive Coding Agent.

This module implements the central :class:`AgentEngine` that orchestrates
the reasoning loop by coordinating interactions between the LLM client,
reasoning paradigms, tool actions, context builder, and memory systems.

When an Orchestrator is provided, the engine delegates to it for task
decomposition and SubAgent routing. Otherwise, it uses the direct
paradigm-based execution path for backward compatibility.

In v2, the engine also supports PlanDAG-based execution via the
PlanDAGScheduler when a PlanDAG is provided.

Public API:
    - ``AgentResponse``: Structured result from agent execution.
    - ``AgentEngine``: Core execution engine class.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from coding_agents.context.builder import ContextBuilder
from coding_agents.core.actions.registry import ActionRegistry
from coding_agents.core.paradigms import ParadigmFactory
from coding_agents.llm.client import LLMClient
from coding_agents.memory.manager import MemoryManager

if TYPE_CHECKING:
    from coding_agents.core.agents.orchestrator import Orchestrator
    from coding_agents.core.plan.dag import PlanDAG
    from coding_agents.core.plan.scheduler import PlanDAGScheduler
    from coding_agents.observability import AuditLog, CostTracker

logger = logging.getLogger(__name__)


@dataclass
class AgentResponse:
    """Structured result returned after agent execution completes.

    Attributes:
        answer: The final answer text produced by the agent.
        reasoning_trace: Complete list of reasoning steps (thoughts,
            actions, observations, reflections).
        memory_updates: List of memory item IDs created or updated
            during execution.
        cost_usd: Total LLM cost incurred (v2).
        trace_id: OpenTelemetry trace identifier (v2).
        session_id: Session identifier for audit/replay (v2).
    """

    answer: str
    reasoning_trace: list[dict[str, Any]] = field(default_factory=list)
    memory_updates: list[str] = field(default_factory=list)
    cost_usd: float = 0.0
    trace_id: str = ""
    session_id: str = ""


class AgentEngine:
    """Central execution engine orchestrating LLM, paradigms, actions, and memory.

    The engine coordinates the full reasoning loop:
    1. Builds optimal context via the ContextBuilder.
    2. Creates and executes the selected reasoning paradigm.
    3. Stores reasoning artifacts in episodic memory.
    4. Returns a structured AgentResponse.

    When an Orchestrator is provided, the engine delegates to it for
    SubAgent-based task decomposition and routing. Otherwise, it uses
    the direct paradigm-based execution path.

    Args:
        llm_client: The LLM client for chat completions.
        memory_manager: The memory manager for cross-memory operations.
        context_builder: The GSSC context builder.
        action_registry: Registry of available tool actions.
        max_steps: Maximum reasoning steps before forced termination.
        orchestrator: Optional Orchestrator for SubAgent-based execution.
    """

    def __init__(
        self,
        llm_client: LLMClient,
        memory_manager: MemoryManager,
        context_builder: ContextBuilder,
        action_registry: ActionRegistry,
        max_steps: int = 20,
        orchestrator: Orchestrator | None = None,
        cost_tracker: CostTracker | None = None,
        audit_log: AuditLog | None = None,
        plan_scheduler: PlanDAGScheduler | None = None,
    ) -> None:
        """Initialize the AgentEngine with its dependencies.

        Args:
            llm_client: The LLM client for chat completions.
            memory_manager: The memory manager for cross-memory operations.
            context_builder: The GSSC context builder.
            action_registry: Registry of available tool actions.
            max_steps: Maximum reasoning steps before forced termination.
            orchestrator: Optional Orchestrator for SubAgent-based execution.
                If provided, run() delegates to the Orchestrator instead of
                direct paradigm execution.
            cost_tracker: Optional v2 CostTracker for LLM cost accounting.
            audit_log: Optional v2 AuditLog for tool call recording.
            plan_scheduler: Optional v2 PlanDAGScheduler for DAG-based execution.
        """
        self._llm_client = llm_client
        self._memory_manager = memory_manager
        self._context_builder = context_builder
        self._action_registry = action_registry
        self._max_steps = max_steps
        self._orchestrator = orchestrator
        self._cost_tracker = cost_tracker
        self._audit_log = audit_log
        self._plan_scheduler = plan_scheduler
        self._initialized = False

    @property
    def is_initialized(self) -> bool:
        """Whether the engine has been initialized."""
        return self._initialized

    @property
    def max_steps(self) -> int:
        """The configured maximum number of reasoning steps."""
        return self._max_steps

    async def initialize(self) -> None:
        """Initialize all dependent components.

        Calls MemoryManager.initialize() to start all memory subsystems
        and verify connectivity.

        Raises:
            RuntimeError: If initialization fails critically.
        """
        try:
            await self._memory_manager.initialize()
            self._initialized = True
            logger.info("AgentEngine initialized successfully.")
        except Exception as exc:
            logger.error("AgentEngine initialization failed: %s", exc, exc_info=True)
            raise RuntimeError(
                f"AgentEngine initialization failed: {exc}"
            ) from exc

    async def shutdown(self) -> None:
        """Gracefully shut down, persisting memory state.

        Calls MemoryManager.shutdown() to persist episodic and semantic
        memory and close connections.
        """
        try:
            await self._memory_manager.shutdown()
            logger.info("AgentEngine shut down successfully.")
        except Exception as exc:
            logger.error("AgentEngine shutdown error: %s", exc, exc_info=True)
        finally:
            self._initialized = False

    async def run(
        self,
        user_message: str,
        paradigm: str = "reflection",
        conversation_history: list[dict[str, str]] | None = None,
    ) -> AgentResponse:
        """Execute the agent reasoning loop for the given user message.

        If an Orchestrator is configured, delegates to it for SubAgent-based
        task decomposition and routing. Otherwise, uses the direct paradigm
        execution path.

        Steps (direct paradigm path):
            1. Build context via ContextBuilder (query = user_message).
            2. Prepend conversation history to context if provided.
            3. Create the selected paradigm via ParadigmFactory.
            4. Execute the paradigm with task=user_message and built context.
            5. Store a reasoning summary in EpisodicMemory (importance=0.7).
            6. Return AgentResponse with answer, trace, and memory update IDs.

        If the paradigm execution fails, returns a partial response with
        the error information.

        Args:
            user_message: The user's input message or task.
            paradigm: The reasoning paradigm to use. One of "react",
                "plan_and_solve", or "reflection". Defaults to "reflection".
            conversation_history: Optional list of previous conversation
                messages as dicts with "role" and "content" keys. If
                provided, prepended to the context for continuity.

        Returns:
            An AgentResponse containing the final answer, reasoning trace,
            and list of memory item IDs created during execution.
        """
        # Delegate to Orchestrator if available
        if self._orchestrator is not None:
            return await self._orchestrator.run(user_message)

        memory_updates: list[str] = []

        # Step 1: Build context via ContextBuilder
        try:
            context_result = await self._context_builder.build(
                query=user_message, max_tokens=4096
            )
            context_str = context_result.content
        except Exception as exc:
            logger.warning(
                "ContextBuilder failed, using empty context: %s", exc
            )
            context_str = ""

        # Step 2: Prepend conversation history to context
        if conversation_history:
            history_lines: list[str] = ["Previous conversation:"]
            for msg in conversation_history:
                role = msg.get("role", "unknown").capitalize()
                content = msg.get("content", "")
                history_lines.append(f"{role}: {content}")
            history_str = "\n".join(history_lines)
            if context_str:
                context_str = history_str + "\n\n" + context_str
            else:
                context_str = history_str

        # Step 3: Create paradigm via ParadigmFactory
        try:
            paradigm_instance = ParadigmFactory.create(
                name=paradigm,
                llm_client=self._llm_client,
                action_registry=self._action_registry,
            )
        except ValueError as exc:
            logger.error("Invalid paradigm '%s': %s", paradigm, exc)
            return AgentResponse(
                answer=f"Error: Invalid paradigm '{paradigm}'.",
                reasoning_trace=[{"type": "error", "content": str(exc)}],
                memory_updates=[],
            )

        # Step 4: Execute paradigm
        try:
            result = await paradigm_instance.run(
                task=user_message, context=context_str
            )
        except Exception as exc:
            logger.error("Paradigm execution failed: %s", exc, exc_info=True)
            return AgentResponse(
                answer="I encountered an error while processing your request.",
                reasoning_trace=[
                    {"type": "error", "content": f"Paradigm execution failed: {exc}"}
                ],
                memory_updates=[],
            )

        # Step 5: Store reasoning summary in EpisodicMemory
        try:
            summary = (
                f"Task: {user_message[:200]}\n"
                f"Paradigm: {paradigm}\n"
                f"Answer: {result.answer[:500]}\n"
                f"Steps: {result.iterations}"
            )
            item = await self._memory_manager.store(
                content=summary,
                memory_type="episodic",
                metadata={
                    "source": "agent_engine",
                    "paradigm": paradigm,
                    "iterations": result.iterations,
                    "task_preview": user_message[:100],
                },
                importance=0.7,
            )
            memory_updates.append(item.id)
        except Exception as exc:
            logger.warning(
                "Failed to store reasoning summary in memory: %s", exc
            )

        # Step 6: Return AgentResponse
        return AgentResponse(
            answer=result.answer,
            reasoning_trace=result.reasoning_trace,
            memory_updates=memory_updates,
        )

    async def run_plan(self, dag: PlanDAG, session_id: str = "") -> AgentResponse:
        """Execute a PlanDAG via the PlanDAGScheduler.

        This is the v2 execution path. Each step is routed to a Reasoner
        via capability matching, with data flow, gates, and parallelism.

        Args:
            dag: The PlanDAG to execute.
            session_id: Optional session identifier for audit/replay.

        Returns:
            An AgentResponse with the synthesized final answer.

        Raises:
            RuntimeError: If no PlanDAGScheduler is configured.
        """
        if self._plan_scheduler is None:
            raise RuntimeError(
                "PlanDAGScheduler not configured. "
                "Provide a scheduler to AgentEngine to use run_plan()."
            )

        sid = session_id or uuid.uuid4().hex[:12]
        trace_id = uuid.uuid4().hex

        # Record session start in audit log
        if self._audit_log:
            from coding_agents.observability import AuditEntry
            from datetime import datetime, timezone

            await self._audit_log.record(
                AuditEntry(
                    timestamp=datetime.now(timezone.utc),
                    session_id=sid,
                    step_id="__plan_start__",
                    tool_name="plan.execute",
                    tool_version="2.0",
                    params={"goal": dag.goal, "step_count": len(dag.steps)},
                    result=None,
                    side_effects=[],
                    duration_ms=0,
                )
            )

        # Execute the DAG
        step_results = await self._plan_scheduler.execute(dag)

        # Synthesize final answer
        successful = [sr for sr in step_results.values() if sr.success]
        if not successful:
            errors = [sr.error for sr in step_results.values() if sr.error]
            answer = f"Plan execution failed: {'; '.join(errors)}"
        else:
            parts = [sr.answer for sr in successful if sr.answer]
            answer = "\n\n".join(parts) if parts else "Plan completed successfully."

        # Calculate cost
        total_cost = sum(sr.cost_usd for sr in step_results.values())

        # Build reasoning trace
        reasoning_trace: list[dict[str, Any]] = [
            {
                "type": "plan",
                "content": f"Executed PlanDAG '{dag.goal}' with {len(dag.steps)} steps.",
            }
        ]
        for step_id, result in step_results.items():
            reasoning_trace.append({
                "type": "observation",
                "content": (
                    f"[{step_id}] "
                    f"{'✓' if result.success else '✗'}: "
                    f"{result.answer[:200] if result.answer else result.error or ''}"
                ),
            })

        # Store in episodic memory
        memory_updates: list[str] = []
        try:
            summary = (
                f"Plan: {dag.goal[:200]}\n"
                f"Steps: {len(dag.steps)}\n"
                f"Successful: {len(successful)}\n"
                f"Cost: ${total_cost:.4f}"
            )
            item = await self._memory_manager.store(
                content=summary,
                memory_type="episodic",
                metadata={
                    "source": "plan_dag_scheduler",
                    "step_count": len(dag.steps),
                    "goal": dag.goal[:100],
                },
                importance=0.7,
            )
            memory_updates.append(item.id)
        except Exception as exc:
            logger.warning("Failed to store plan result in memory: %s", exc)

        return AgentResponse(
            answer=answer,
            reasoning_trace=reasoning_trace,
            memory_updates=memory_updates,
            cost_usd=total_cost,
            trace_id=trace_id,
            session_id=sid,
        )


__all__ = ["AgentEngine", "AgentResponse"]

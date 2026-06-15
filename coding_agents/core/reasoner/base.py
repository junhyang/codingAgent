"""Reasoner — capability-based agent that replaces the 8 hard-coded SubAgents.

Each Reasoner is defined by a set of capabilities (fs.read, fs.write, shell.run, etc.)
and executes PlanSteps with an isolated context. The ReasonerRegistry routes steps
to Reasoners based on capability matching.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from coding_agents.core.toolhub.base import ToolHub


@dataclass
class ReasonerCapabilities:
    """Declares what a Reasoner can do.

    Attributes:
        can_read_files: Whether the Reasoner can read files.
        can_write_files: Whether the Reasoner can write files.
        can_execute_commands: Whether the Reasoner can run shell commands.
        can_search_code: Whether the Reasoner can search code.
        can_use_network: Whether the Reasoner can make network calls.
        can_modify_git: Whether the Reasoner can modify git state.
        max_context_tokens: Maximum context window in tokens.
        allowed_paths: Glob patterns for accessible paths.
        denied_paths: Glob patterns for blocked paths.
    """

    can_read_files: bool = False
    can_write_files: bool = False
    can_execute_commands: bool = False
    can_search_code: bool = False
    can_use_network: bool = False
    can_modify_git: bool = False
    max_context_tokens: int = 8000
    allowed_paths: list[str] = field(default_factory=list)
    denied_paths: list[str] = field(default_factory=list)

    def to_capability_list(self) -> list[str]:
        """Convert to a list of capability strings for ToolHub routing."""
        caps: list[str] = []
        if self.can_read_files:
            caps.append("fs.read")
        if self.can_write_files:
            caps.append("fs.write")
        if self.can_execute_commands:
            caps.append("shell.run")
        if self.can_search_code:
            caps.append("search.grep")
        if self.can_use_network:
            caps.append("web.fetch")
        if self.can_modify_git:
            caps.append("git.write")
        return caps


@dataclass
class ReasonerSpec:
    """Specification for a Reasoner type.

    Attributes:
        name: Unique name (e.g. "code-writer", "researcher").
        capabilities: The capabilities this Reasoner possesses.
        system_prompt_template: Template string for the system prompt.
        default_paradigm: Default reasoning paradigm ("react", "tot", etc.).
    """

    name: str
    capabilities: ReasonerCapabilities
    system_prompt_template: str
    default_paradigm: str = "react"


@dataclass
class StepResult:
    """Result from executing a single PlanStep.

    Attributes:
        success: Whether the step completed successfully.
        answer: The main output content.
        output_slots: Mapping of slot_name → value for data flow to downstream steps.
        files_modified: List of file paths modified during execution.
        cost_usd: Actual LLM cost incurred.
        trace: List of reasoning trace entries.
        error: Error description if failed.
    """

    success: bool
    answer: str = ""
    output_slots: dict[str, object] = field(default_factory=dict)
    files_modified: list[str] = field(default_factory=list)
    cost_usd: float = 0.0
    trace: list[dict[str, object]] = field(default_factory=list)
    error: str | None = None


class Reasoner(ABC):
    """Capability-based agent that executes a single PlanStep.

    Unlike the v1 SubAgents (8 hard-coded classes), a Reasoner is defined
    by its capabilities and can execute any step whose required capabilities
    are a subset of its own.

    Args:
        spec: The Reasoner's specification.
        tool_hub: The ToolHub for tool discovery and execution.
    """

    def __init__(self, spec: ReasonerSpec, tool_hub: ToolHub) -> None:
        self._spec = spec
        self._tool_hub = tool_hub

    @property
    def spec(self) -> ReasonerSpec:
        """The Reasoner's specification."""
        return self._spec

    @property
    def tool_hub(self) -> ToolHub:
        """The ToolHub this Reasoner uses."""
        return self._tool_hub

    @abstractmethod
    async def execute(self, task: str, context: str = "") -> StepResult:
        """Execute a task and return a StepResult.

        Args:
            task: The task description to accomplish.
            context: Additional context for the task.

        Returns:
            A StepResult with the outcome.
        """


__all__ = [
    "Reasoner",
    "ReasonerCapabilities",
    "ReasonerSpec",
    "StepResult",
]
